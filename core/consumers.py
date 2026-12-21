import asyncio
import json
import logging
import os
import traceback

from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.db import models, transaction
from django.utils import timezone

from accounts.oidc import oidc_session_expired
from core import languages as transcription_languages

logger = logging.getLogger(__name__)

# While an engine runs, the policy is checked again this often (seconds).
RECHECK_SECONDS = 10

# Longest wait for a policy stop in progress before it is cancelled (seconds).
POLICY_STOP_WAIT_SECONDS = 10

# Longest wait for the denial check on stop / disconnect; a timeout is a denial.
DENIAL_CHECK_SECONDS = 10

HEARTBEAT_SECONDS = 30  # well below LiveSession.STALE_AFTER
LIMIT_REACHED = 4004
USER_HAS_SESSION = 4005

LOCAL_STRATEGY = 'local_secure'
CLOUD_STRATEGY = 'cloud_fast'

# One fixed English sentence per refusal code. Never exception text.
DENIAL_MESSAGES = {
    'unknown_strategy': 'Unknown processing strategy',
    'unknown_model': 'Model is not enabled for live transcription',
    'model_not_allowed': 'Model is not enabled for live transcription',
    'model_missing': 'The selected model is not available on this server',
    'language_unsupported': 'Unsupported language',
    'secure_mode': 'Cloud processing is disabled in secure mode',
    'live_disabled': 'Live transcription is disabled',
    'no_profile': 'Live transcription is not available for this account',
    'check_failed': 'Live transcription could not be checked',
}

# Fixed sentences for other errors; exception text never goes to the browser.
ENGINE_START_FAILED = 'Live transcription could not be started'
AUDIO_FAILED = 'Audio could not be processed'
INTERNAL_ERROR = 'Live transcription stopped after an internal error'


def _where(exc):
    """file:function:line of the innermost frame, for logs (never the message)."""
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return 'unknown'
    frame = frames[-1]
    return '%s:%s:%d' % (os.path.basename(frame.filename), frame.name, frame.lineno or 0)


async def _cancel_and_join(task):
    """Cancel a task and wait until it has ended (no task outlives the consumer)."""
    if task is None or task.done() or task is asyncio.current_task():
        return
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass


def _known_or_unknown(value, known):
    """A known value as is, anything a client made up as 'unknown' (for audit rows)."""
    return value if isinstance(value, str) and value in known else 'unknown'


def _known_model_or_unknown(model):
    from core.models import Transcription
    return _known_or_unknown(model, Transcription.WhisperModel.values)


def _loaded_model(strategy, model):
    """The model a live session really runs (local keys may map to another model)."""
    if strategy != LOCAL_STRATEGY or not isinstance(model, str):
        return model
    from core.streaming.live_models import loaded_model_name
    return loaded_model_name(model)


class LiveTranscriptionConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for live transcription sessions."""

    # Defaults, also for a connection refused before accept().
    engine = None
    session = None
    _policy_stopped = None  # refusal code once the policy ended the session
    _stopped = False  # set once the session was stopped (normally or after an error)
    _recheck_task = None
    _policy_stop_task = None  # the timer task while it ends the session
    heartbeat = None

    async def __call__(self, scope, receive, send):
        try:
            return await super().__call__(scope, receive, send)
        finally:
            # Also runs when the server cancels a consumer that is still busy
            # after the connection was lost; disconnect() is not called then.
            await self._release_session()

    async def connect(self):
        self.user = self.scope.get('user')

        if not self.user or self.user.is_anonymous:
            await self.close(code=4001)
            return

        # The HTTP middleware never sees the socket: apply the SSO hard deadline
        # here by refusing a new socket. The session is left alone; the next plain
        # page load goes through a silent refresh at the provider, which either
        # renews the session or ends it.
        if await database_sync_to_async(oidc_session_expired)(self.scope.get('session')):
            await self.close(code=4001)
            return

        settings = await self._get_site_settings()
        if not settings.live_streaming_enabled:
            await self.close(code=4003)
            return

        # Early answer only; the binding check is in _create_session.
        refusal = await self._check_limits(settings)
        if refusal:
            await self.close(code=refusal)
            return

        await self.accept()
        logger.info(f'[InkScriptio] WS connected: user={self.user.username}')

    async def disconnect(self, code):
        try:
            # Waits (bounded) for a policy stop in progress.
            await self._cancel_recheck()
            # Free the slot before the engine is stopped: the browser reconnects
            # within a second and transcribing the rest of the audio can take
            # much longer. The live text is still saved below, as long as no
            # upload has claimed the session.
            await self._release_session()
            if self.engine:
                # A session the policy no longer allows is aborted and its live text
                # dropped, also when the timer has not seen the change yet.
                reason = None
                if self.session and not self._policy_stopped:
                    reason = await self._bounded_denial()
                if reason:
                    await self._policy_stop(reason, report=False)
                else:
                    engine, self.engine = self.engine, None
                    try:
                        segments = await engine.stop()
                        if self.session and not self._policy_stopped:
                            await self._update_session_segments(segments)
                    except Exception as e:
                        logger.error('[InkScriptio] Engine cleanup error: %s at %s',
                                     type(e).__name__, _where(e))
        finally:
            # Cancelled or failed half-way (e.g. during the check): never leave the
            # engine running; abort it (bounded, results are not wanted).
            if self.engine:
                engine, self.engine = self.engine, None
                try:
                    await asyncio.wait_for(engine.abort(), timeout=POLICY_STOP_WAIT_SECONDS)
                except Exception as e:
                    logger.error('[InkScriptio] Engine abort failed: %s at %s',
                                 type(e).__name__, _where(e))
            # No task outlives the consumer, also when it is cancelled.
            await _cancel_and_join(self._recheck_task)
            await _cancel_and_join(self._policy_stop_task)
        logger.info(f'[InkScriptio] WS disconnected: code={code}')

    async def receive(self, text_data=None, bytes_data=None):
        try:
            await self._receive(text_data, bytes_data)
        except Exception as e:
            # Never leave an engine, a timer or an active session behind.
            # The log names the place, never the exception message.
            logger.error('[InkScriptio] Live message handling failed: %s at %s',
                         type(e).__name__, _where(e))
            await self._fail_session()

    async def _receive(self, text_data=None, bytes_data=None):
        if text_data:
            # A policy stop the timer is running finishes (and reports) first.
            await self._wait_policy_stop()
            try:
                msg = json.loads(text_data)
            except json.JSONDecodeError:
                await self._send_error('Invalid JSON')
                return
            if not isinstance(msg, dict):
                await self._send_error('Invalid JSON')
                return
            msg_type = msg.get('type')
            if msg_type == 'start':
                await self._handle_start(msg)
            elif msg_type in ('pause', 'resume'):
                if await self._policy_allows_control():
                    await self._send_status('paused' if msg_type == 'pause' else 'connected')
            elif msg_type == 'stop':
                await self._handle_stop()
            else:
                await self._send_error('Unknown message type')
        elif bytes_data:
            # The flag is set before the engine is stopped, so no frame slips through.
            if self.engine and not self._policy_stopped and not self._stopped:
                try:
                    await self.engine.feed_audio(bytes_data)
                    if self.session:
                        await self._increment_chunk_count()
                except Exception as e:
                    logger.error('[InkScriptio] Audio feed error: %s', type(e).__name__)
                    await self._send_error(AUDIO_FAILED, recoverable=True)

    async def _handle_start(self, msg):
        mode = msg.get('mode', 'live')
        strategy = msg.get('strategy', 'local_secure')
        model = msg.get('model', '')
        language = msg.get('language', 'cs')

        # One session per connection; never a new one after the policy ended one.
        if self._policy_stopped:
            await self._send_denial(self._policy_stopped)
            return

        # One session per connection: a repeated "start" must not leak engines.
        # A running session is checked by the re-check, which ends it properly.
        if self.session is not None:
            await self._send_error('Session already started', recoverable=False)
            return

        # Never trust the client: the shared transcription policy decides here,
        # before any audio is accepted or forwarded.
        reason = await self._checked_denial(strategy, model, language)
        if reason:
            await self._log_audit('live_start', {
                'denied': reason,
                'strategy': _known_or_unknown(strategy, (LOCAL_STRATEGY, CLOUD_STRATEGY)),
                'model': _known_model_or_unknown(model),
            })
            await self._send_denial(reason)
            await self.close(code=4003)
            return

        session, refusal = await self._create_session(strategy, model, language)
        if refusal:
            await self._send_error(
                'You already have an active live session' if refusal == USER_HAS_SESSION
                else 'Too many live sessions are running, try again later',
                recoverable=False)
            await self.close(code=refusal)
            return
        self.session = session
        self.heartbeat = asyncio.create_task(self._keep_session_alive())

        details = {
            'session_id': str(session.id),
            'strategy': strategy,
            'model': model,
            'language': language,
        }
        loaded = _loaded_model(strategy, model)
        if loaded != model:
            details['loaded_model'] = loaded
        await self._log_audit('live_start', details)

        if mode == 'live':
            try:
                self.engine = await self._create_engine(strategy, model, language)
                await self.engine.start()
                self._recheck_task = asyncio.create_task(
                    self._recheck_loop(strategy, model, language))
            except Exception as e:
                logger.error('[InkScriptio] Engine start failed: %s at %s', type(e).__name__, _where(e))
                await self._engine_start_failed(session)
                return

        await self.send(text_data=json.dumps({
            'type': 'session_started',
            'session_id': str(session.id),
        }))
        await self._send_status('connected')

    async def _engine_start_failed(self, session):
        """The engine did not start: record-only from here, the session is finalised.

        The browser still gets the session id, so the recording is uploaded to this
        session and keeps its method (a local session never goes to cloud).
        """
        engine, self.engine = self.engine, None
        await self._cancel_recheck()
        if engine:
            try:
                await engine.stop()
            except Exception as e:
                logger.error('[InkScriptio] Engine stop failed: %s at %s', type(e).__name__, _where(e))
        self._stopped = True
        self._stop_heartbeat()
        try:
            await self._update_session_stopped([])
            await self._log_audit('live_stop', {
                'session_id': str(session.id),
                'error': 'engine_start',
                'segments_count': 0,
            })
        except Exception as e:
            logger.error('[InkScriptio] Live session update failed: %s at %s',
                         type(e).__name__, _where(e))
        await self.send(text_data=json.dumps({
            'type': 'session_started',
            'session_id': str(session.id),
        }))
        await self._send_error(ENGINE_START_FAILED, recoverable=False)

    async def _handle_stop(self):
        await self._cancel_recheck()
        if self._stopped or self._policy_stopped:
            # The session row is final; the stop is only answered (a repeated stop
            # must not wipe the live text).
            self._stopped = True
            await self._send_stopped(0)
            return
        self._stopped = True

        # A session the policy no longer allows is aborted and its live text
        # dropped, also when the timer has not seen the change yet.
        if self.engine and self.session:
            reason = await self._bounded_denial()
            if reason:
                # Error frame and close 4003; nothing is sent after the close.
                await self._policy_stop(reason)
                return

        segments = []
        if self.engine:
            engine, self.engine = self.engine, None
            try:
                segments = await engine.stop() or []
            except Exception as e:
                # The session is still finalised and the client still answered.
                logger.error('[InkScriptio] Engine stop failed: %s at %s', type(e).__name__, _where(e))
                segments = []

        self._stop_heartbeat()
        if self.session:
            try:
                await self._update_session_stopped(segments)
                await self._log_audit('live_stop', {
                    'session_id': str(self.session.id),
                    'segments_count': len(segments),
                })
            except Exception as e:
                logger.error('[InkScriptio] Live session update failed: %s at %s',
                             type(e).__name__, _where(e))
        await self._send_stopped(len(segments))

    async def _send_stopped(self, segments_count):
        await self.send(text_data=json.dumps({
            'type': 'session_stopped',
            'session_id': str(self.session.id) if self.session else None,
            'segments_count': segments_count,
        }))
        await self._send_status('stopped')

    # Live slot: a running session is seen at least every HEARTBEAT_SECONDS

    async def _keep_session_alive(self):
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            try:
                await self._touch_session()
            except Exception as e:
                logger.warning('[InkScriptio] Live session heartbeat failed: %s', type(e).__name__)

    def _stop_heartbeat(self):
        if self.heartbeat:
            self.heartbeat.cancel()
            self.heartbeat = None

    async def _release_session(self):
        """Give the live slot back. Safe to call repeatedly."""
        self._stop_heartbeat()
        if self.session:
            await self._mark_session_stopped()

    # Policy re-check

    async def _checked_denial(self, strategy, model, language):
        """Refusal code or None; a failing check refuses (fail closed)."""
        try:
            return await self._session_denial(strategy, model, language)
        except Exception as e:
            logger.error('[InkScriptio] Live policy check failed: %s', type(e).__name__)
            return 'check_failed'

    async def _bounded_denial(self):
        """The denial check for the running session, bounded: a timeout refuses."""
        try:
            return await asyncio.wait_for(
                self._checked_denial(
                    self.session.strategy, self.session.model_name, self.session.language),
                timeout=DENIAL_CHECK_SECONDS)
        except asyncio.TimeoutError:
            logger.error('[InkScriptio] Live policy check timed out')
            return 'check_failed'

    async def _recheck_loop(self, strategy, model, language):
        """End the session as soon as the policy no longer allows it.

        Runs independently of audio frames, so a paused session is checked too.
        """
        while True:
            await asyncio.sleep(RECHECK_SECONDS)
            if self._policy_stopped or self.engine is None:
                return
            reason = await self._checked_denial(strategy, model, language)
            if reason:
                # Stop and disconnect wait for this task instead of cancelling it.
                self._policy_stop_task = asyncio.current_task()
                try:
                    await self._policy_stop(reason)
                except Exception as e:
                    logger.error('[InkScriptio] Policy stop failed: %s at %s',
                                 type(e).__name__, _where(e))
                return

    async def _policy_allows_control(self):
        """Check a control message of a started session without waiting for the timer."""
        if self._policy_stopped:
            await self._send_denial(self._policy_stopped)
            return False
        if self._stopped:
            # Late pause/resume after a stop: nothing to check, nothing to write.
            await self._send_status('stopped')
            return False
        if self.session is None:
            return True
        reason = await self._checked_denial(
            self.session.strategy, self.session.model_name, self.session.language)
        if reason:
            await self._policy_stop(reason)
            return False
        return True

    async def _wait_policy_stop(self):
        """Wait for a policy stop the timer is running; never cut it short.

        The wait is bounded; when it runs out, or when this task is cancelled,
        the policy stop is cancelled and joined.
        """
        task = self._policy_stop_task
        if task is None or task is asyncio.current_task() or task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=POLICY_STOP_WAIT_SECONDS)
        except asyncio.TimeoutError:
            logger.error('[InkScriptio] Policy stop did not finish in time')
            await _cancel_and_join(task)
        except asyncio.CancelledError:
            await _cancel_and_join(task)
            raise
        except Exception as e:
            logger.error('[InkScriptio] Policy stop failed: %s at %s', type(e).__name__, _where(e))

    async def _cancel_recheck(self):
        await self._wait_policy_stop()
        task = self._recheck_task
        self._recheck_task = None
        await _cancel_and_join(task)

    async def _policy_stop(self, reason, report=True):
        """End a session the policy no longer allows: no more audio to the provider.

        Database errors never stop the error frame and the close (report=False on
        disconnect, where there is nobody to tell).
        """
        if self._policy_stopped:
            return
        self._policy_stopped = reason  # first: audio frames are dropped from now on
        self._stop_heartbeat()
        engine, self.engine = self.engine, None
        await self._cancel_recheck()
        segments = []
        if engine:
            try:
                # The results are thrown away: do not wait for them.
                segments = await engine.abort() or []
            except Exception as e:
                logger.error('[InkScriptio] Engine stop failed: %s at %s', type(e).__name__, _where(e))
        if self.session:
            # The live text is dropped: the uploaded recording is transcribed in full.
            # Conditional: a session the upload already claimed is never reset.
            try:
                await self._update_session_stopped([])
            except Exception as e:
                logger.error('[InkScriptio] Live session update failed: %s at %s',
                             type(e).__name__, _where(e))
            try:
                await self._log_audit('live_stop', {
                    'session_id': str(self.session.id),
                    'denied': reason,
                    'segments_count': len(segments),
                })
            except Exception as e:
                logger.error('[InkScriptio] Live audit failed: %s at %s', type(e).__name__, _where(e))
        logger.info('[InkScriptio] Live session ended by policy: %s', reason)
        if not report:
            return
        try:
            await self._send_denial(reason)
            await self.close(code=4003)
        except Exception as e:  # the socket may already be gone
            logger.info('[InkScriptio] Could not report the policy stop: %s', type(e).__name__)

    async def _fail_session(self):
        """Clean up after an unexpected error: like a stop, then close."""
        try:
            await self._cancel_recheck()
        except Exception as e:
            logger.error('[InkScriptio] Live cleanup failed: %s at %s', type(e).__name__, _where(e))
        if self._policy_stopped or (self._stopped and self.engine is None):
            return  # already ended and reported; never a second close
        self._stopped = True
        self._stop_heartbeat()
        engine, self.engine = self.engine, None
        try:
            segments = []
            if engine:
                try:
                    segments = await engine.stop() or []
                except Exception as e:
                    logger.error('[InkScriptio] Engine stop failed: %s', type(e).__name__)
            if self.session:
                await self._update_session_stopped(segments)
                await self._log_audit('live_stop', {
                    'session_id': str(self.session.id),
                    'error': 'internal',
                    'segments_count': len(segments),
                })
        except Exception as e:
            logger.error('[InkScriptio] Live cleanup failed: %s at %s', type(e).__name__, _where(e))
        try:
            await self._send_error(INTERNAL_ERROR, recoverable=False)
            await self.close(code=1011)
        except Exception as e:
            logger.info('[InkScriptio] Could not report the error: %s', type(e).__name__)

    async def _send_denial(self, reason):
        await self.send(text_data=json.dumps({
            'type': 'error',
            'code': reason,
            'message': DENIAL_MESSAGES.get(reason, DENIAL_MESSAGES['check_failed']),
            'recoverable': False,
        }))

    async def _on_transcript(self, data):
        """Engine output to the browser; nothing once the policy ended the session."""
        if self._policy_stopped:
            return
        await self.send(text_data=json.dumps(data))

    async def _create_engine(self, strategy, model, language):
        if strategy == 'cloud_fast':
            from core.streaming.deepgram_engine import DeepgramStreamingEngine
            return DeepgramStreamingEngine(language=language, on_transcript=self._on_transcript)
        else:
            from core.streaming.local_engine import LocalStreamingEngine
            return LocalStreamingEngine(
                language=language, on_transcript=self._on_transcript, model_name=model,
            )

    async def _send_error(self, message, recoverable=True):
        await self.send(text_data=json.dumps({
            'type': 'error',
            'message': message,
            'recoverable': recoverable,
        }))

    async def _send_status(self, status):
        await self.send(text_data=json.dumps({
            'type': 'status',
            'status': status,
        }))

    # Database operations (sync -> async)

    @database_sync_to_async
    def _get_site_settings(self):
        from core.models import SiteSettings
        return SiteSettings.get()

    @database_sync_to_async
    def _session_denial(self, strategy, model, language):
        """Refusal code when this live session is not allowed now, else None.

        The one decision for start and for every re-check. Reads fresh state:
        the site settings and the user with the profile come from the database
        on every call (self.user in the scope is a stale object).
        """
        from django.core.exceptions import ObjectDoesNotExist
        from django.contrib.auth import get_user_model
        from core.models import SiteSettings
        from core import transcription_policy

        if strategy not in (LOCAL_STRATEGY, CLOUD_STRATEGY):
            return 'unknown_strategy'
        site = SiteSettings.get()
        if not site.live_streaming_enabled:
            return 'live_disabled'
        if not isinstance(language, str) or not transcription_languages.is_enabled(language, site):
            return 'language_unsupported'
        user = get_user_model().objects.select_related('profile').get(pk=self.user.pk)
        try:
            user.profile
        except ObjectDoesNotExist:
            return 'no_profile'

        policy_strategy = transcription_policy.CLOUD if strategy == CLOUD_STRATEGY else transcription_policy.LOCAL
        try:
            transcription_policy.check_method(user, model, policy_strategy, language, site)
        except transcription_policy.MethodNotAllowed as e:
            return e.reason

        # The live lists narrow further: only models that can stream.
        if strategy == CLOUD_STRATEGY:
            live = site.get_live_cloud_model_choices()
        else:
            live = site.get_live_local_model_choices()
        if model not in [key for key, _label in live]:
            return 'model_not_allowed'

        # The local engine may load another model than the chosen key: allow both.
        loaded = _loaded_model(strategy, model)
        if loaded != model:
            try:
                transcription_policy.check_method(user, loaded, policy_strategy, language, site)
            except transcription_policy.MethodNotAllowed as e:
                return e.reason
        return None

    def _limit_refusal(self, site_settings):
        """Close code when no session may start now, otherwise None."""
        from core.models import LiveSession
        running = LiveSession.running()
        if running.filter(owner=self.user).exists():
            return USER_HAS_SESSION
        if running.count() >= site_settings.max_concurrent_live_sessions:
            return LIMIT_REACHED
        return None

    @database_sync_to_async
    def _check_limits(self, site_settings):
        return self._limit_refusal(site_settings)

    @database_sync_to_async
    def _create_session(self, strategy, model, language):
        """Return (session, None), or (None, close code) when a limit is reached."""
        from core.models import LiveSession, SiteSettings

        SiteSettings.get()  # makes sure the row to lock exists
        with transaction.atomic():
            # The settings row serializes starts, so that two of them cannot
            # both see the last free slot.
            site_settings = SiteSettings.objects.select_for_update().get(pk=1)
            refusal = self._limit_refusal(site_settings)
            if refusal:
                return None, refusal
            now = timezone.now()
            # Left behind by a server process that died
            LiveSession.objects.filter(status='active').exclude(
                pk__in=LiveSession.running().values('pk')
            ).update(status='stopped', stopped_at=now)
            return LiveSession.objects.create(
                owner=self.user,
                status='active',
                strategy=strategy,
                model_name=model,
                language=language,
                last_seen_at=now,
            ), None

    @database_sync_to_async
    def _touch_session(self):
        self._own_active_session().update(last_seen_at=timezone.now())

    # Every write to the session row is conditional: only an active session that
    # no upload has claimed or linked is changed (the upload owns it from then on).
    # The one exception is the live text saved on disconnect, after the slot was
    # given back: it also reaches a stopped session, still only an unclaimed one.

    def _own_active_session(self):
        from core.models import LiveSession
        return LiveSession.objects.filter(
            id=self.session.id, status=LiveSession.Status.ACTIVE, transcription__isnull=True)

    @database_sync_to_async
    def _update_session_segments(self, segments):
        from core.models import LiveSession
        LiveSession.objects.filter(
            id=self.session.id, transcription__isnull=True,
            status__in=(LiveSession.Status.ACTIVE, LiveSession.Status.STOPPED),
        ).update(streaming_segments=segments)

    @database_sync_to_async
    def _mark_session_stopped(self):
        """Free the slot of an active, not yet uploaded session; the live text stays."""
        from core.models import LiveSession
        self._own_active_session().update(
            status=LiveSession.Status.STOPPED,
            stopped_at=timezone.now(),
        )

    @database_sync_to_async
    def _update_session_stopped(self, segments):
        """Mark an active, not yet uploaded session stopped; never touch a claimed one."""
        from core.models import LiveSession
        self._own_active_session().update(
            status=LiveSession.Status.STOPPED,
            stopped_at=timezone.now(),
            streaming_segments=segments,
        )

    @database_sync_to_async
    def _increment_chunk_count(self):
        self._own_active_session().update(
            total_chunks_received=models.F('total_chunks_received') + 1,
        )

    @database_sync_to_async
    def _log_audit(self, event_type, details):
        from accounts.models import AuditEvent
        AuditEvent.objects.create(
            user=self.user,
            username=self.user.username,
            event_type=event_type,
            details=details,
        )

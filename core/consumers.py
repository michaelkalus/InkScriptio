import asyncio
import json
import logging

from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.db import models, transaction
from django.utils import timezone

from accounts.oidc import oidc_session_expired
from core import languages as transcription_languages

logger = logging.getLogger(__name__)


HEARTBEAT_SECONDS = 30  # well below LiveSession.STALE_AFTER
LIMIT_REACHED = 4004
USER_HAS_SESSION = 4005


class LiveTranscriptionConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for live transcription sessions."""

    engine = None
    session = None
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
        # Free the slot first: the browser reconnects within a second and
        # transcribing the rest of the audio can take much longer.
        await self._release_session()
        if self.engine:
            try:
                segments = await self.engine.stop()
                if self.session:
                    await self._update_session_segments(segments)
            except Exception as e:
                logger.error(f'[InkScriptio] Engine cleanup error: {e}')
        logger.info(f'[InkScriptio] WS disconnected: code={code}')

    async def receive(self, text_data=None, bytes_data=None):
        if text_data:
            try:
                msg = json.loads(text_data)
                msg_type = msg.get('type')

                if msg_type == 'start':
                    await self._handle_start(msg)
                elif msg_type == 'pause':
                    await self._send_status('paused')
                elif msg_type == 'resume':
                    await self._send_status('connected')
                elif msg_type == 'stop':
                    await self._handle_stop()
                else:
                    await self._send_error(f'Unknown message type: {msg_type}')
            except json.JSONDecodeError:
                await self._send_error('Invalid JSON')
        elif bytes_data:
            if self.engine:
                try:
                    await self.engine.feed_audio(bytes_data)
                    if self.session:
                        await self._increment_chunk_count()
                except Exception as e:
                    logger.error(f'[InkScriptio] Audio feed error: {e}')
                    await self._send_error(str(e), recoverable=True)

    async def _handle_start(self, msg):
        mode = msg.get('mode', 'live')
        strategy = msg.get('strategy', 'local_secure')
        model = msg.get('model', '')
        language = msg.get('language', 'cs')

        # Never trust the client: enforce secure mode and the admin's model
        # allowlist here, before any audio is accepted or forwarded.
        error = await self._validate_start(strategy, model, language)
        if error:
            await self._log_audit('live_start', {
                'denied': error,
                'strategy': str(strategy)[:32],
                'model': str(model)[:64],
            })
            await self._send_error(error, recoverable=False)
            await self.close(code=4003)
            return

        # One session per connection: a repeated "start" must not leak engines
        if self.session is not None:
            await self._send_error('Session already started', recoverable=False)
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

        await self._log_audit('live_start', {
            'session_id': str(session.id),
            'strategy': strategy,
            'model': model,
            'language': language,
        })

        if mode == 'live':
            try:
                self.engine = await self._create_engine(strategy, model, language)
                await self.engine.start()
            except Exception as e:
                logger.error(f'[InkScriptio] Engine start failed: {e}')
                await self._release_session()
                await self._send_error(str(e), recoverable=False)
                return

        await self.send(text_data=json.dumps({
            'type': 'session_started',
            'session_id': str(session.id),
        }))
        await self._send_status('connected')

    async def _handle_stop(self):
        segments = []
        if self.engine:
            segments = await self.engine.stop()
            self.engine = None

        if self.session:
            await self._update_session_segments(segments)
            await self._release_session()
            await self._log_audit('live_stop', {
                'session_id': str(self.session.id),
                'segments_count': len(segments),
            })

        await self.send(text_data=json.dumps({
            'type': 'session_stopped',
            'session_id': str(self.session.id) if self.session else None,
            'segments_count': len(segments),
        }))
        await self._send_status('stopped')

    async def _keep_session_alive(self):
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            try:
                await self._touch_session()
            except Exception as e:
                logger.warning(f'[InkScriptio] Live session heartbeat failed: {e}')

    async def _release_session(self):
        """Give the live slot back. Safe to call repeatedly."""
        if self.heartbeat:
            self.heartbeat.cancel()
            self.heartbeat = None
        if self.session:
            await self._mark_session_stopped()

    async def _create_engine(self, strategy, model, language):
        async def on_transcript(data):
            await self.send(text_data=json.dumps(data))

        if strategy == 'cloud_fast':
            from core.streaming.deepgram_engine import DeepgramStreamingEngine
            return DeepgramStreamingEngine(language=language, on_transcript=on_transcript)
        else:
            from core.streaming.local_engine import LocalStreamingEngine
            return LocalStreamingEngine(
                language=language, on_transcript=on_transcript, model_name=model,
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
    def _validate_start(self, strategy, model, language):
        """Return an error message when the requested session is not allowed."""
        from core.models import SiteSettings, Transcription

        if strategy not in ('local_secure', 'cloud_fast'):
            return 'Unknown processing strategy'
        site_settings = SiteSettings.get()
        if not transcription_languages.is_enabled(language, site_settings):
            return 'Unsupported language'
        if not transcription_languages.model_supports(model, language):
            return 'The selected model does not support this language'
        if strategy == 'cloud_fast':
            profile = getattr(self.user, 'profile', None)
            if profile is None or profile.is_transcription_secure:
                return 'Cloud processing is disabled in secure mode'
            allowed = [k for k, _label in site_settings.get_live_cloud_model_choices()]
        else:
            allowed = [k for k, _label in site_settings.get_live_local_model_choices()]

        if model not in allowed:
            return 'Model is not enabled for live transcription'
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
        from core.models import LiveSession
        LiveSession.objects.filter(id=self.session.id).update(last_seen_at=timezone.now())

    @database_sync_to_async
    def _update_session_segments(self, segments):
        from core.models import LiveSession
        LiveSession.objects.filter(id=self.session.id).update(streaming_segments=segments)

    @database_sync_to_async
    def _mark_session_stopped(self):
        from core.models import LiveSession
        # Only an active one: the recording may already be uploaded.
        LiveSession.objects.filter(id=self.session.id, status='active').update(
            status='stopped',
            stopped_at=timezone.now(),
        )

    @database_sync_to_async
    def _increment_chunk_count(self):
        from core.models import LiveSession
        LiveSession.objects.filter(id=self.session.id).update(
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

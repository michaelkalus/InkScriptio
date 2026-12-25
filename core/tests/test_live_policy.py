"""The live WebSocket path follows the transcription method policy.

Start goes through core.transcription_policy.check_method (for the chosen
model; for a local session the model actually loaded must be available).
While a session runs the
decision is repeated every RECHECK_SECONDS and before every control message; a
session that is no longer allowed is ended at once and its recording is later
transcribed in full by an allowed method.
"""
import asyncio
import struct
from unittest.mock import AsyncMock, MagicMock, patch

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import AuditEvent
from core import consumers
from core.consumers import LiveTranscriptionConsumer
from core.models import LiveSession, SiteSettings, Transcription, UserProfile
from core.streaming.live_models import loaded_model_name

CLOUD_START = {'type': 'start', 'mode': 'live', 'strategy': 'cloud_fast',
               'model': 'deepgram-nova3', 'language': 'cs'}
LOCAL_START = {'type': 'start', 'mode': 'live', 'strategy': 'local_secure',
               'model': 'turbo', 'language': 'cs'}


# No Redis in these tests (CI has none): the consumer needs a channel layer for
# its channel name, so use the in-memory one, as LiveSocketPolicyTest does.
IN_MEMORY_CHANNELS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}


@override_settings(CHANNEL_LAYERS=IN_MEMORY_CHANNELS)
class NoRedisTestCase(TransactionTestCase):
    """Base for every test here; subclasses inherit the override."""


def wav_bytes():
    data = b'\x00\x00' * 800
    header = b'RIFF' + struct.pack('<I', 36 + len(data)) + b'WAVEfmt ' + struct.pack(
        '<IHHIIHH', 16, 1, 1, 8000, 16000, 2, 16) + b'data' + struct.pack('<I', len(data))
    return header + data


def fake_engine():
    engine = MagicMock()
    engine.start = AsyncMock()
    engine.stop = AsyncMock(return_value=[{'text': 'partial', 'start': 0.0, 'end': 1.0}])
    # A policy stop aborts: results that would be thrown away are not awaited.
    engine.abort = AsyncMock(return_value=[{'text': 'partial', 'start': 0.0, 'end': 1.0}])
    engine.feed_audio = AsyncMock()
    return engine


def recheck_tasks():
    return [t for t in asyncio.all_tasks()
            if not t.done() and '_recheck_loop' in getattr(t.get_coro(), '__qualname__', '')]


class LoadedModelNameTest(NoRedisTestCase):
    def test_mapping(self):
        self.assertEqual(loaded_model_name('whisperx-large-v3'), 'large-v3')
        self.assertEqual(loaded_model_name('turbo'), 'turbo')


class LivePolicyBase(NoRedisTestCase):
    def setUp(self):
        self.user = User.objects.create_user('lp', 'lp@example.com', 'pw-lp-1')
        site = SiteSettings.get()
        site.live_streaming_enabled = True
        site.save()
        self.engine = fake_engine()
        # The engine is faked where the consumer builds it: no model, no network.
        # (The light test environment cannot import the local engine module.)
        self.create_engine = AsyncMock(return_value=self.engine)
        patches = [
            patch.object(LiveTranscriptionConsumer, '_create_engine', self.create_engine),
            patch('core.transcription_policy.is_whisper_model_available', return_value=True),
            patch.object(consumers, 'RECHECK_SECONDS', 0.05),
        ]
        self.mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)

    async def open(self):
        communicator = WebsocketCommunicator(LiveTranscriptionConsumer.as_asgi(), '/ws/live-transcription/')
        communicator.scope['user'] = self.user
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        return communicator

    async def start(self, message):
        communicator = await self.open()
        await communicator.send_json_to(message)
        reply = await communicator.receive_json_from(timeout=3)
        return communicator, reply

    async def started(self, message):
        communicator, reply = await self.start(message)
        self.assertEqual(reply['type'], 'session_started', reply)
        status = await communicator.receive_json_from(timeout=3)
        self.assertEqual(status, {'type': 'status', 'status': 'connected'})
        return communicator

    def site_update(self, **fields):
        site = SiteSettings.get()
        for key, value in fields.items():
            setattr(site, key, value)
        site.save()

    def profile_update(self, **fields):
        UserProfile.objects.filter(user=self.user).update(**fields)

    async def assert_policy_stopped(self, communicator, code):
        frame = await communicator.receive_json_from(timeout=3)
        self.assertEqual(frame['type'], 'error', frame)
        self.assertEqual(frame['code'], code)
        self.assertFalse(frame['recoverable'])
        self.assertNotIn('partial', frame['message'])
        closed = await communicator.receive_output(timeout=3)
        self.assertEqual(closed, {'type': 'websocket.close', 'code': 4003})
        self.engine.abort.assert_awaited()
        self.engine.stop.assert_not_awaited()
        # Audio after the stop never reaches the engine.
        fed_before = self.engine.feed_audio.await_count
        await communicator.send_to(bytes_data=b'\x00' * 32)
        await asyncio.sleep(0.15)
        self.assertEqual(self.engine.feed_audio.await_count, fed_before)
        # A second start on the same connection is refused.
        await communicator.send_json_to(LOCAL_START)
        again = await communicator.receive_json_from(timeout=3)
        self.assertEqual(again['type'], 'error')
        self.assertFalse(again['recoverable'])
        await communicator.disconnect()
        self.assertEqual(recheck_tasks(), [])

    def assert_session_policy_stopped(self, code):
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.status, 'stopped')
        self.assertEqual(session.streaming_segments, [])
        self.assertIsNotNone(session.stopped_at)
        event = AuditEvent.objects.filter(event_type='live_stop').get()
        self.assertEqual(event.details, {
            'session_id': str(session.id), 'denied': code, 'segments_count': 1})
        return session


class StartRefusedTest(LivePolicyBase):
    def refused(self, message, code):
        async def run():
            communicator, reply = await self.start(message)
            closed = await communicator.receive_output(timeout=3)
            await communicator.disconnect()
            return reply, closed
        reply, closed = async_to_sync(run)()
        self.assertEqual(reply['type'], 'error')
        self.assertEqual(reply['code'], code)
        self.assertFalse(reply['recoverable'])
        self.assertEqual(closed, {'type': 'websocket.close', 'code': 4003})
        self.create_engine.assert_not_called()
        self.assertFalse(LiveSession.objects.filter(owner=self.user).exists())
        event = AuditEvent.objects.filter(event_type='live_start').get()
        self.assertEqual(event.details['denied'], code)
        return reply

    def test_cloud_in_secure_mode(self):
        self.site_update(secure_mode_transcription=True)
        reply = self.refused(CLOUD_START, 'secure_mode')
        self.assertIn('secure mode', reply['message'])

    def test_cloud_in_user_secure_mode(self):
        self.profile_update(secure_mode_transcription_user=True)
        self.refused(CLOUD_START, 'secure_mode')

    def test_model_outside_live_list(self):
        self.site_update(enabled_live_local_models=['turbo'])
        self.refused(dict(LOCAL_START, model='large-v3'), 'model_not_allowed')

    def test_local_model_not_enabled(self):
        self.site_update(enabled_local_models=['large-v3'])
        self.refused(LOCAL_START, 'model_not_allowed')

    def test_cloud_model_not_enabled(self):
        self.site_update(enabled_cloud_models=['openai-whisper'])
        self.refused(CLOUD_START, 'model_not_allowed')

    def test_loaded_model_missing_on_disk(self):
        self.mocks[1].side_effect = lambda key: key != 'large-v3'
        self.refused(dict(LOCAL_START, model='whisperx-large-v3'), 'model_missing')

    def test_local_model_missing_on_disk(self):
        self.mocks[1].return_value = False
        self.refused(LOCAL_START, 'model_missing')

    def test_unsupported_language(self):
        self.site_update(enabled_transcription_languages=['en'])
        self.refused(LOCAL_START, 'language_unsupported')

    def test_unknown_strategy(self):
        self.refused(dict(LOCAL_START, strategy='elsewhere'), 'unknown_strategy')

    def test_user_without_profile(self):
        UserProfile.objects.filter(user=self.user).delete()
        self.refused(LOCAL_START, 'no_profile')

    def test_check_error_refuses(self):
        async def run():
            communicator = await self.open()
            with patch.object(SiteSettings, 'get', side_effect=DatabaseError('boom')):
                await communicator.send_json_to(LOCAL_START)
                reply = await communicator.receive_json_from(timeout=3)
                closed = await communicator.receive_output(timeout=3)
            await communicator.disconnect()
            return reply, closed
        reply, closed = async_to_sync(run)()
        self.assertEqual(reply['code'], 'check_failed')
        self.assertNotIn('boom', reply['message'])
        self.assertEqual(closed, {'type': 'websocket.close', 'code': 4003})
        self.create_engine.assert_not_called()
        self.assertFalse(LiveSession.objects.filter(owner=self.user).exists())


class StartAllowedTest(LivePolicyBase):
    def run_start(self, message):
        async def run():
            communicator = await self.started(message)
            await communicator.send_json_to({'type': 'stop'})
            stopped = await communicator.receive_json_from(timeout=3)
            await communicator.disconnect()
            return stopped
        return async_to_sync(run)()

    def test_cloud_start(self):
        stopped = self.run_start(CLOUD_START)
        self.assertEqual(stopped['type'], 'session_stopped')
        self.create_engine.assert_awaited_once_with('cloud_fast', 'deepgram-nova3', 'cs')
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.strategy, 'cloud_fast')
        self.assertEqual(session.model_name, 'deepgram-nova3')
        event = AuditEvent.objects.filter(event_type='live_start').get()
        self.assertNotIn('loaded_model', event.details)
        self.assertNotIn('denied', event.details)

    def test_local_start(self):
        self.run_start(LOCAL_START)
        self.create_engine.assert_awaited_once_with('local_secure', 'turbo', 'cs')
        event = AuditEvent.objects.filter(event_type='live_start').get()
        self.assertNotIn('loaded_model', event.details)

    def test_whisperx_records_loaded_model(self):
        self.site_update(enabled_local_models=['whisperx-large-v3', 'large-v3'])
        self.run_start(dict(LOCAL_START, model='whisperx-large-v3'))
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.model_name, 'whisperx-large-v3')
        event = AuditEvent.objects.filter(event_type='live_start').get()
        self.assertEqual(event.details['loaded_model'], 'large-v3')
        self.assertEqual(event.details['model'], 'whisperx-large-v3')

    def test_loaded_model_need_not_be_enabled(self):
        # The administrator allows the chosen key; large-v3 is only what it loads.
        self.site_update(enabled_local_models=['turbo', 'whisperx-large-v3'])
        self.run_start(dict(LOCAL_START, model='whisperx-large-v3'))
        self.create_engine.assert_awaited_once()

    def test_loaded_model_need_not_be_in_live_list(self):
        self.site_update(enabled_live_local_models=['whisperx-large-v3'])
        self.run_start(dict(LOCAL_START, model='whisperx-large-v3'))
        self.create_engine.assert_awaited_once()

    def test_stop_and_disconnect_cancel_the_timer(self):
        async def run():
            communicator = await self.started(LOCAL_START)
            self.assertEqual(len(recheck_tasks()), 1)
            await communicator.send_json_to({'type': 'stop'})
            await communicator.receive_json_from(timeout=3)
            self.assertEqual(recheck_tasks(), [])
            await communicator.disconnect()

            communicator = await self.started(LOCAL_START)
            self.assertEqual(len(recheck_tasks()), 1)
            await communicator.disconnect()
            self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()


class RecheckTest(LivePolicyBase):
    def run_change(self, message, change, code):
        async def run():
            communicator = await self.started(message)
            await communicator.send_to(bytes_data=b'\x00' * 32)
            await asyncio.sleep(0.01)
            self.assertEqual(self.engine.feed_audio.await_count, 1)
            await database_sync_to_async(change)()
            await self.assert_policy_stopped(communicator, code)
        async_to_sync(run)()
        return self.assert_session_policy_stopped(code)

    def test_site_secure_mode_during_cloud_session(self):
        self.run_change(CLOUD_START, lambda: self.site_update(secure_mode_transcription=True),
                        'secure_mode')

    def test_user_secure_mode_during_cloud_session(self):
        self.run_change(CLOUD_START, lambda: self.profile_update(secure_mode_transcription_user=True),
                        'secure_mode')

    def test_model_removed_during_local_session(self):
        self.run_change(LOCAL_START, lambda: self.site_update(enabled_local_models=['large-v3']),
                        'model_not_allowed')

    def test_live_disabled_during_session(self):
        self.run_change(LOCAL_START, lambda: self.site_update(live_streaming_enabled=False),
                        'live_disabled')

    def test_secure_mode_during_local_session_continues(self):
        async def run():
            communicator = await self.started(LOCAL_START)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await asyncio.sleep(0.3)
            self.assertTrue(await communicator.receive_nothing(timeout=0.1))
            await communicator.send_json_to({'type': 'pause'})
            self.assertEqual(await communicator.receive_json_from(timeout=3),
                             {'type': 'status', 'status': 'paused'})
            await communicator.send_to(bytes_data=b'\x00' * 32)
            await asyncio.sleep(0.01)
            self.assertEqual(self.engine.feed_audio.await_count, 1)
            await communicator.disconnect()
        async_to_sync(run)()
        self.engine.stop.assert_awaited()
        self.assertFalse(AuditEvent.objects.filter(event_type='live_stop').exists())

    def test_paused_session_is_ended_by_timer(self):
        async def run():
            communicator = await self.started(CLOUD_START)
            await communicator.send_json_to({'type': 'pause'})
            self.assertEqual(await communicator.receive_json_from(timeout=3),
                             {'type': 'status', 'status': 'paused'})
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await self.assert_policy_stopped(communicator, 'secure_mode')
        async_to_sync(run)()
        self.assert_session_policy_stopped('secure_mode')

    def test_control_message_checks_without_timer(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(CLOUD_START)
                await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
                await communicator.send_json_to({'type': 'resume'})
                await self.assert_policy_stopped(communicator, 'secure_mode')
        async_to_sync(run)()
        self.assert_session_policy_stopped('secure_mode')

    def test_database_error_ends_session(self):
        async def run():
            communicator = await self.started(LOCAL_START)
            patcher = patch.object(SiteSettings, 'get', side_effect=DatabaseError('secret detail'))
            patcher.start()
            self.addCleanup(patcher.stop)
            frame = await communicator.receive_json_from(timeout=3)
            self.assertEqual(frame['code'], 'check_failed')
            self.assertFalse(frame['recoverable'])
            self.assertNotIn('secret', frame['message'])
            closed = await communicator.receive_output(timeout=3)
            self.assertEqual(closed, {'type': 'websocket.close', 'code': 4003})
            await communicator.disconnect()
            self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()
        self.engine.abort.assert_awaited()
        self.assert_session_policy_stopped('check_failed')

    def test_second_start_while_running_is_refused_and_session_ended_by_check(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(CLOUD_START)
                await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
                await communicator.send_json_to(CLOUD_START)
                again = await communicator.receive_json_from(timeout=3)
                self.assertEqual(again['message'], 'Session already started')
                self.engine.abort.assert_not_awaited()
                await communicator.send_json_to({'type': 'pause'})
                await self.assert_policy_stopped(communicator, 'secure_mode')
        async_to_sync(run)()
        self.assertEqual(LiveSession.objects.filter(owner=self.user).count(), 1)
        self.assert_session_policy_stopped('secure_mode')

    def test_stop_after_policy_stop_is_answered(self):
        async def run():
            communicator = await self.started(CLOUD_START)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            frame = await communicator.receive_json_from(timeout=3)
            self.assertEqual(frame['code'], 'secure_mode')
            await communicator.receive_output(timeout=3)
            await communicator.send_json_to({'type': 'stop'})
            stopped = await communicator.receive_json_from(timeout=3)
            self.assertEqual(stopped['type'], 'session_stopped')
            await communicator.disconnect()
        async_to_sync(run)()
        self.assertEqual(self.engine.abort.await_count, 1)
        self.engine.stop.assert_not_awaited()
        self.assert_session_policy_stopped('secure_mode')


class UploadAfterPolicyStopTest(LivePolicyBase):
    """R3: the whole recording is transcribed in batch by an allowed method."""

    def policy_stopped_session(self, message, change):
        async def run():
            communicator = await self.started(message)
            await database_sync_to_async(change)()
            frame = await communicator.receive_json_from(timeout=3)
            self.assertFalse(frame['recoverable'])
            await communicator.receive_output(timeout=3)
            await communicator.disconnect()
        async_to_sync(run)()
        return LiveSession.objects.get(owner=self.user)

    def upload(self, session):
        self.client.login(username='lp', password='pw-lp-1')
        with patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                patch('core.tasks.transcribe_audio.delay', return_value=MagicMock(id='t1')) as batch, \
                patch('core.tasks.post_process_live_recording.delay',
                      return_value=MagicMock(id='t2')) as live:
            resp = self.client.post(reverse('core:record_upload'), {
                'audio': SimpleUploadedFile('r.webm', wav_bytes(), content_type='audio/webm'),
                'session_id': str(session.id), 'language': 'cs', 'mode': 'record_only'})
        self.assertEqual(resp.status_code, 200, resp.content)
        live.assert_not_called()
        batch.assert_called_once()
        return Transcription.objects.get(owner=self.user)

    def test_cloud_session_in_secure_mode_goes_local(self):
        session = self.policy_stopped_session(
            CLOUD_START, lambda: self.site_update(secure_mode_transcription=True))
        transcription = self.upload(session)
        self.assertEqual(transcription.status, 'pending')
        self.assertEqual(transcription.processing_strategy, 'local_secure')
        self.assertEqual(transcription.segments, [])
        self.assertEqual(transcription.text, '')

    def test_local_session_with_removed_model_uses_allowed_local(self):
        session = self.policy_stopped_session(
            LOCAL_START, lambda: self.site_update(enabled_local_models=['large-v3']))
        transcription = self.upload(session)
        self.assertEqual(transcription.status, 'pending')
        self.assertEqual(transcription.processing_strategy, 'local_secure')
        self.assertEqual(transcription.whisper_model, 'large-v3')


def slow_abort(engine, delay=0.5):
    """Make the engine take a while to stop, like Deepgram waiting for results."""
    async def abort():
        await asyncio.sleep(delay)
        return [{'text': 'partial', 'start': 0.0, 'end': 1.0}]
    engine.abort.side_effect = abort


class PolicyStopRaceTest(LivePolicyBase):
    """Stop, disconnect and audio arriving while a timer-driven policy stop runs."""

    def test_stop_during_policy_stop_waits_for_it(self):
        slow_abort(self.engine)

        async def run():
            communicator = await self.started(CLOUD_START)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await asyncio.sleep(0.2)  # the timer is now inside the engine stop
            self.engine.abort.assert_awaited()
            await communicator.send_json_to({'type': 'stop'})
            first = await communicator.receive_json_from(timeout=3)
            self.assertEqual(first['type'], 'error', first)
            self.assertEqual(first['code'], 'secure_mode')
            closed = await communicator.receive_output(timeout=3)
            self.assertEqual(closed, {'type': 'websocket.close', 'code': 4003})
            stopped = await communicator.receive_json_from(timeout=3)
            self.assertEqual(stopped['type'], 'session_stopped')
            await communicator.disconnect()
            self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()
        self.engine.stop.assert_not_awaited()
        self.assert_session_policy_stopped('secure_mode')

    def test_disconnect_during_policy_stop_waits_for_it(self):
        slow_abort(self.engine)

        async def run():
            communicator = await self.started(CLOUD_START)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await asyncio.sleep(0.2)
            self.engine.abort.assert_awaited()
            await communicator.disconnect()
            self.assertEqual(recheck_tasks(), [])
            status = await database_sync_to_async(
                lambda: LiveSession.objects.get(owner=self.user).status)()
            self.assertEqual(status, 'stopped')
        async_to_sync(run)()
        self.assert_session_policy_stopped('secure_mode')

    def test_policy_stop_never_resets_a_claimed_session(self):
        slow_abort(self.engine)

        async def run():
            communicator = await self.started(CLOUD_START)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await asyncio.sleep(0.2)
            # The upload claims the session while the engine is still stopping.
            await database_sync_to_async(
                lambda: LiveSession.objects.filter(owner=self.user).update(status='uploading'))()
            frame = await communicator.receive_json_from(timeout=3)
            self.assertEqual(frame['code'], 'secure_mode')
            await communicator.disconnect()
        async_to_sync(run)()
        self.assertEqual(LiveSession.objects.get(owner=self.user).status, 'uploading')

    def test_audio_during_slow_policy_stop_is_dropped(self):
        slow_abort(self.engine)

        async def run():
            communicator = await self.started(CLOUD_START)
            await communicator.send_to(bytes_data=b'\x00' * 32)
            await asyncio.sleep(0.01)
            self.assertEqual(self.engine.feed_audio.await_count, 1)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await asyncio.sleep(0.2)
            self.engine.abort.assert_awaited()
            self.assertFalse(self.engine.abort.await_count == 0)
            await communicator.send_to(bytes_data=b'\x00' * 32)
            await asyncio.sleep(0.05)
            self.assertEqual(self.engine.feed_audio.await_count, 1)
            frame = await communicator.receive_json_from(timeout=3)
            self.assertEqual(frame['code'], 'secure_mode')
            await communicator.disconnect()
        async_to_sync(run)()


class ConsumerRobustnessTest(LivePolicyBase):
    def test_non_object_json_is_answered(self):
        async def run():
            communicator = await self.started(LOCAL_START)
            for text in ('[]', '3', '"start"', 'null'):
                await communicator.send_to(text_data=text)
                frame = await communicator.receive_json_from(timeout=3)
                self.assertEqual(frame['type'], 'error', text)
                self.assertEqual(frame['message'], 'Invalid JSON')
            # The session is still healthy.
            await communicator.send_to(bytes_data=b'\x00' * 32)
            await asyncio.sleep(0.01)
            self.assertEqual(self.engine.feed_audio.await_count, 1)
            self.assertEqual(len(recheck_tasks()), 1)
            await communicator.disconnect()
            self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()

    def test_unexpected_error_cleans_up(self):
        async def run():
            communicator = await self.started(LOCAL_START)
            with patch.object(LiveTranscriptionConsumer, '_policy_allows_control',
                              AsyncMock(side_effect=RuntimeError('secret detail'))):
                await communicator.send_json_to({'type': 'pause'})
                frame = await communicator.receive_json_from(timeout=3)
            self.assertEqual(frame['type'], 'error')
            self.assertFalse(frame['recoverable'])
            self.assertNotIn('secret', frame['message'])
            closed = await communicator.receive_output(timeout=3)
            self.assertEqual(closed['type'], 'websocket.close')
            self.assertEqual(recheck_tasks(), [])
            self.engine.stop.assert_awaited()
            await communicator.send_to(bytes_data=b'\x00' * 32)
            await asyncio.sleep(0.05)
            self.engine.feed_audio.assert_not_awaited()
            await communicator.disconnect()
        async_to_sync(run)()
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.status, 'stopped')
        # The live text of a healthy session is kept, as with a normal stop.
        self.assertEqual(len(session.streaming_segments), 1)

    def test_engine_start_failure(self):
        # C2: the browser still gets the session id (record-only continues), then a
        # fixed error; the session is finalised at once, a later stop is only answered.
        self.engine.start.side_effect = RuntimeError('secret config hint')

        async def run():
            communicator, reply = await self.start(LOCAL_START)
            self.assertEqual(reply['type'], 'session_started')
            session_id = reply['session_id']
            error = await communicator.receive_json_from(timeout=3)
            self.assertEqual(error['type'], 'error')
            self.assertFalse(error['recoverable'])
            self.assertNotIn('secret', error['message'])
            self.assertEqual(recheck_tasks(), [])
            await communicator.send_to(bytes_data=b'\x00' * 32)
            await asyncio.sleep(0.05)
            self.engine.feed_audio.assert_not_awaited()
            await communicator.send_json_to({'type': 'stop'})
            stopped = await communicator.receive_json_from(timeout=3)
            self.assertEqual(stopped['type'], 'session_stopped')
            self.assertEqual(stopped['session_id'], session_id)
            await communicator.disconnect()
        async_to_sync(run)()
        self.engine.stop.assert_awaited()
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.status, 'stopped')
        self.assertEqual(session.strategy, 'local_secure')

    def test_audio_feed_error_sends_fixed_sentence(self):
        self.engine.feed_audio.side_effect = RuntimeError('secret detail')

        async def run():
            communicator = await self.started(LOCAL_START)
            await communicator.send_to(bytes_data=b'\x00' * 32)
            frame = await communicator.receive_json_from(timeout=3)
            self.assertEqual(frame['type'], 'error')
            self.assertNotIn('secret', frame['message'])
            await communicator.disconnect()
        async_to_sync(run)()

    def test_unknown_message_type_not_echoed(self):
        async def run():
            communicator = await self.open()
            await communicator.send_json_to({'type': 'evil<script>'})
            frame = await communicator.receive_json_from(timeout=3)
            self.assertNotIn('evil', frame['message'])
            await communicator.disconnect()
        async_to_sync(run)()

    def test_late_control_after_stop_changes_nothing(self):
        async def run():
            communicator = await self.started(CLOUD_START)
            await communicator.send_json_to({'type': 'stop'})
            stopped = await communicator.receive_json_from(timeout=3)
            self.assertEqual(stopped['type'], 'session_stopped')
            await communicator.receive_json_from(timeout=3)  # status stopped
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await communicator.send_json_to({'type': 'pause'})
            frame = await communicator.receive_json_from(timeout=3)
            self.assertEqual(frame, {'type': 'status', 'status': 'stopped'})
            await communicator.send_json_to({'type': 'stop'})
            again = await communicator.receive_json_from(timeout=3)
            self.assertEqual(again['type'], 'session_stopped')
            await communicator.disconnect()
        async_to_sync(run)()
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.status, 'stopped')
        self.assertEqual(len(session.streaming_segments), 1)
        self.assertEqual(AuditEvent.objects.filter(event_type='live_stop').count(), 1)
        self.assertEqual(self.engine.stop.await_count, 1)

    def test_denied_audit_stores_no_free_text(self):
        async def run():
            communicator, reply = await self.start(
                {'type': 'start', 'mode': 'live', 'strategy': 'free text strategy',
                 'model': 'free text model', 'language': 'cs'})
            await communicator.disconnect()
        async_to_sync(run)()
        event = AuditEvent.objects.filter(event_type='live_start').get()
        self.assertEqual(event.details, {
            'denied': 'unknown_strategy', 'strategy': 'unknown', 'model': 'unknown'})

    def test_denied_audit_keeps_known_values(self):
        self.site_update(secure_mode_transcription=True)

        async def run():
            communicator, reply = await self.start(CLOUD_START)
            await communicator.disconnect()
        async_to_sync(run)()
        event = AuditEvent.objects.filter(event_type='live_start').get()
        self.assertEqual(event.details, {
            'denied': 'secure_mode', 'strategy': 'cloud_fast', 'model': 'deepgram-nova3'})


class DeepgramAbortTest(NoRedisTestCase):
    """abort() closes at once: no CloseStream, no wait for results."""

    def test_abort_skips_waiting(self):
        from core.streaming.deepgram_engine import DeepgramStreamingEngine

        async def run():
            sent = []
            on_transcript = AsyncMock()
            engine = DeepgramStreamingEngine(language='cs', on_transcript=on_transcript)
            socket = MagicMock()
            socket.send_control = AsyncMock(side_effect=lambda msg: sent.append(msg))
            engine._socket = socket
            engine._context_manager = MagicMock()
            engine._context_manager.__aexit__ = AsyncMock()
            engine._listen_task = asyncio.create_task(asyncio.sleep(60))
            engine._started = True
            engine.segments = [{'text': 'x'}]
            loop = asyncio.get_running_loop()
            began = loop.time()
            result = await engine.abort()
            self.assertLess(loop.time() - began, 1.0)
            self.assertEqual(sent, [])
            self.assertTrue(engine._listen_task.cancelled())
            engine._context_manager.__aexit__.assert_awaited()
            self.assertFalse(engine._started)
            self.assertEqual(result, [{'text': 'x'}])
            # Nothing is fed once aborted.
            await engine.feed_audio(b'\x00')
            socket.send_media.assert_not_called()
        async_to_sync(run)()

    def test_base_abort_falls_back_to_stop(self):
        from core.streaming.base import StreamingEngine

        class Engine(StreamingEngine):
            async def start(self):
                pass

            async def feed_audio(self, chunk):
                pass

            async def stop(self):
                return ['done']

        self.assertEqual(async_to_sync(Engine('cs', AsyncMock()).abort)(), ['done'])


class UploadRefusedLiveTextTest(LivePolicyBase):
    """I3: a session with live text whose method is refused at upload goes to batch."""

    LIVE_TEXT = [{'text': 'live words', 'start': 0.0, 'end': 1.0}]

    def make_session(self, strategy, model):
        return LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=strategy, model_name=model,
            language='cs', streaming_segments=self.LIVE_TEXT)

    def post(self, session):
        self.client.login(username='lp', password='pw-lp-1')
        with patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                patch('core.tasks.transcribe_audio.delay', return_value=MagicMock(id='t1')) as batch, \
                patch('core.tasks.post_process_live_recording.delay',
                      return_value=MagicMock(id='t2')) as live:
            resp = self.client.post(reverse('core:record_upload'), {
                'audio': SimpleUploadedFile('r.webm', wav_bytes(), content_type='audio/webm'),
                'session_id': str(session.id), 'language': 'cs', 'mode': 'live'})
        return resp, batch, live

    def test_cloud_session_in_secure_mode_goes_local_batch(self):
        session = self.make_session('cloud_fast', 'deepgram-nova3')
        self.site_update(secure_mode_transcription=True)
        resp, batch, live = self.post(session)
        self.assertEqual(resp.status_code, 200, resp.content)
        batch.assert_called_once()
        live.assert_not_called()
        transcription = Transcription.objects.get(owner=self.user)
        self.assertEqual(transcription.status, 'pending')
        self.assertEqual(transcription.processing_strategy, 'local_secure')
        self.assertEqual(transcription.segments, [])
        self.assertEqual(transcription.text, '')
        self.assertFalse(transcription.diarization_pending)
        session.refresh_from_db()
        self.assertEqual(session.streaming_segments, [])
        self.assertEqual(session.transcription_id, transcription.id)

        # A retry after a lost answer gets the same answer and stores nothing.
        retry, batch_again, live_again = self.post(session)
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json()['transcription_id'], str(transcription.id))
        batch_again.assert_not_called()
        live_again.assert_not_called()
        self.assertEqual(Transcription.objects.filter(owner=self.user).count(), 1)

    def test_local_session_with_removed_model_stays_local(self):
        session = self.make_session('local_secure', 'turbo')
        self.site_update(enabled_local_models=['large-v3'])
        resp, batch, live = self.post(session)
        self.assertEqual(resp.status_code, 200, resp.content)
        batch.assert_called_once()
        live.assert_not_called()
        transcription = Transcription.objects.get(owner=self.user)
        self.assertEqual(transcription.processing_strategy, 'local_secure')
        self.assertEqual(transcription.whisper_model, 'large-v3')
        self.assertEqual(transcription.segments, [])

    def test_allowed_session_keeps_live_text(self):
        session = self.make_session('cloud_fast', 'deepgram-nova3')
        resp, batch, live = self.post(session)
        self.assertEqual(resp.status_code, 200, resp.content)
        live.assert_called_once()
        batch.assert_not_called()
        transcription = Transcription.objects.get(owner=self.user)
        self.assertEqual(transcription.status, 'completed')
        self.assertEqual(transcription.text, 'live words')

    def test_queue_failure_restores_live_text(self):
        session = self.make_session('cloud_fast', 'deepgram-nova3')
        self.site_update(secure_mode_transcription=True)
        self.client.login(username='lp', password='pw-lp-1')
        with patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                patch('core.tasks.transcribe_audio.delay', side_effect=ConnectionError('down')):
            resp = self.client.post(reverse('core:record_upload'), {
                'audio': SimpleUploadedFile('r.webm', wav_bytes(), content_type='audio/webm'),
                'session_id': str(session.id), 'language': 'cs', 'mode': 'live'})
        self.assertEqual(resp.status_code, 503)
        session.refresh_from_db()
        self.assertEqual(session.streaming_segments, self.LIVE_TEXT)
        self.assertIsNone(session.transcription_id)
        self.assertFalse(Transcription.objects.filter(owner=self.user).exists())


def slow_stop(engine, delay=0.5, error=None):
    async def stop():
        await asyncio.sleep(delay)
        if error:
            raise error
        return [{'text': 'partial', 'start': 0.0, 'end': 1.0}]
    engine.stop.side_effect = stop


class StopChecksPolicyTest(LivePolicyBase):
    """C3: a stop or disconnect before the timer saw the denial still discards."""

    def test_stop_with_pending_denial_aborts(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(CLOUD_START)
                await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
                await communicator.send_json_to({'type': 'stop'})
                frame = await communicator.receive_json_from(timeout=3)
                self.assertEqual(frame['code'], 'secure_mode')
                closed = await communicator.receive_output(timeout=3)
                self.assertEqual(closed, {'type': 'websocket.close', 'code': 4003})
                # Nothing after the close.
                self.assertTrue(await communicator.receive_nothing(timeout=0.2))
                await communicator.disconnect()
        async_to_sync(run)()
        self.engine.abort.assert_awaited()
        self.engine.stop.assert_not_awaited()
        self.assert_session_policy_stopped('secure_mode')

    def test_stop_with_failing_check_aborts(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(LOCAL_START)
                with patch.object(SiteSettings, 'get', side_effect=DatabaseError('x')):
                    await communicator.send_json_to({'type': 'stop'})
                    frame = await communicator.receive_json_from(timeout=3)
                self.assertEqual(frame['code'], 'check_failed')
                await communicator.disconnect()
        async_to_sync(run)()
        self.engine.stop.assert_not_awaited()
        self.assert_session_policy_stopped('check_failed')

    def test_disconnect_with_pending_denial_aborts(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(CLOUD_START)
                await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
                await communicator.disconnect()
        async_to_sync(run)()
        self.engine.abort.assert_awaited()
        self.engine.stop.assert_not_awaited()
        self.assert_session_policy_stopped('secure_mode')

    def test_healthy_disconnect_is_unchanged(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(LOCAL_START)
                await communicator.disconnect()
        async_to_sync(run)()
        self.engine.stop.assert_awaited()
        session = LiveSession.objects.get(owner=self.user)
        # The slot is given back at once (live session limits), the live text is kept.
        self.assertEqual(session.status, 'stopped')
        self.assertEqual(len(session.streaming_segments), 1)
        self.assertFalse(AuditEvent.objects.filter(event_type='live_stop').exists())


class ClaimedRowTest(LivePolicyBase):
    """C4: no consumer write lands on a row the upload already claimed."""

    def claim(self):
        LiveSession.objects.filter(owner=self.user).update(status='uploading')

    def test_normal_stop_after_claim_writes_nothing(self):
        slow_stop(self.engine)

        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(LOCAL_START)
                await communicator.send_json_to({'type': 'stop'})
                await asyncio.sleep(0.2)  # inside the slow engine stop
                await database_sync_to_async(self.claim)()
                stopped = await communicator.receive_json_from(timeout=3)
                self.assertEqual(stopped['type'], 'session_stopped')
                await communicator.disconnect()
        async_to_sync(run)()
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.status, 'uploading')
        self.assertEqual(session.streaming_segments, [])

    def test_disconnect_after_claim_writes_nothing(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(LOCAL_START)
                await database_sync_to_async(self.claim)()
                await communicator.disconnect()
        async_to_sync(run)()
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.status, 'uploading')
        self.assertEqual(session.streaming_segments, [])

    def test_audio_after_claim_does_not_touch_the_row(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(LOCAL_START)
                await database_sync_to_async(self.claim)()
                await communicator.send_to(bytes_data=b'\x00' * 32)
                await asyncio.sleep(0.05)
                await communicator.disconnect()
        async_to_sync(run)()
        self.assertEqual(LiveSession.objects.get(owner=self.user).total_chunks_received, 0)


class NormalStopFailureTest(LivePolicyBase):
    def test_engine_stop_error_still_finalises(self):
        # M-N1
        self.engine.stop.side_effect = RuntimeError('secret')

        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(LOCAL_START)
                await communicator.send_json_to({'type': 'stop'})
                stopped = await communicator.receive_json_from(timeout=3)
                self.assertEqual(stopped['type'], 'session_stopped')
                await communicator.disconnect()
            # The next connection is not refused (no active session left).
            communicator = await self.open()
            await communicator.disconnect()
        async_to_sync(run)()
        session = LiveSession.objects.get(owner=self.user)
        self.assertEqual(session.status, 'stopped')
        self.assertEqual(AuditEvent.objects.filter(event_type='live_stop').count(), 1)


class PolicyStopWriteFailureTest(LivePolicyBase):
    """C8: database errors in the policy stop never block the error frame and 4003."""

    def test_session_and_audit_writes_failing(self):
        async def run():
            communicator = await self.started(CLOUD_START)
            with patch.object(LiveTranscriptionConsumer, '_update_session_stopped',
                              AsyncMock(side_effect=DatabaseError('x'))), \
                    patch.object(LiveTranscriptionConsumer, '_log_audit',
                                 AsyncMock(side_effect=DatabaseError('x'))):
                await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
                frame = await communicator.receive_json_from(timeout=3)
                self.assertEqual(frame['code'], 'secure_mode')
                closed = await communicator.receive_output(timeout=3)
                self.assertEqual(closed, {'type': 'websocket.close', 'code': 4003})
                await communicator.disconnect()
                self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()
        self.engine.abort.assert_awaited()

    def test_no_second_close_after_policy_stop(self):
        # M-N5
        async def run():
            communicator = await self.started(CLOUD_START)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await self.assert_policy_stop_frames(communicator)
            with patch.object(LiveTranscriptionConsumer, '_policy_allows_control',
                              AsyncMock(side_effect=RuntimeError('x'))):
                await communicator.send_json_to({'type': 'pause'})
                self.assertTrue(await communicator.receive_nothing(timeout=0.2))
            await communicator.disconnect()
        async_to_sync(run)()

    async def assert_policy_stop_frames(self, communicator):
        frame = await communicator.receive_json_from(timeout=3)
        self.assertEqual(frame['type'], 'error')
        closed = await communicator.receive_output(timeout=3)
        self.assertEqual(closed['type'], 'websocket.close')


class CancellationTest(LivePolicyBase):
    """C7: no task outlives a consumer that is cancelled or waits too long."""

    def test_cancel_while_disconnect_waits_for_policy_stop(self):
        slow_abort(self.engine, delay=5)

        async def run():
            communicator = await self.started(CLOUD_START)
            await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
            await asyncio.sleep(0.2)  # the timer is inside the slow abort
            self.engine.abort.assert_awaited()
            await communicator.send_input({'type': 'websocket.disconnect', 'code': 1000})
            await asyncio.sleep(0.1)  # disconnect waits for the policy stop
            communicator.future.cancel()
            try:
                await communicator.future
            except asyncio.CancelledError:
                pass
            await asyncio.sleep(0.05)
            self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()

    def test_wait_for_policy_stop_is_bounded(self):
        slow_abort(self.engine, delay=5)

        async def run():
            with patch.object(consumers, 'POLICY_STOP_WAIT_SECONDS', 0.2):
                communicator = await self.started(CLOUD_START)
                await database_sync_to_async(self.site_update)(secure_mode_transcription=True)
                await asyncio.sleep(0.2)
                loop = asyncio.get_running_loop()
                began = loop.time()
                await communicator.disconnect(timeout=3)
                self.assertLess(loop.time() - began, 2)
                self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()

    def test_deepgram_graceful_stop_cancelled_still_cleans_up(self):
        from core.streaming.deepgram_engine import DeepgramStreamingEngine

        async def run():
            engine = DeepgramStreamingEngine(language='cs', on_transcript=AsyncMock())
            socket = MagicMock()
            socket.send_control = AsyncMock()
            engine._socket = socket
            engine._context_manager = MagicMock()
            engine._context_manager.__aexit__ = AsyncMock()
            listen = asyncio.create_task(asyncio.sleep(60))
            engine._listen_task = listen
            engine._started = True
            stopping = asyncio.create_task(engine.stop())
            await asyncio.sleep(0.05)  # inside the wait for final results
            stopping.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await stopping
            await asyncio.sleep(0)
            self.assertTrue(listen.cancelled())
            engine._context_manager.__aexit__.assert_awaited()
        async_to_sync(run)()


class TranscriptAfterPolicyStopTest(NoRedisTestCase):
    """C10: nothing from an engine reaches the browser once the policy ended the session."""

    def test_callback_silent_after_policy_stop(self):
        consumer = LiveTranscriptionConsumer()
        consumer.send = AsyncMock()
        consumer._policy_stopped = None
        async_to_sync(consumer._on_transcript)({'type': 'transcript_final', 'text': 'a'})
        consumer.send.assert_awaited_once()
        consumer._policy_stopped = 'secure_mode'
        async_to_sync(consumer._on_transcript)({'type': 'transcript_final', 'text': 'b'})
        consumer.send.assert_awaited_once()

    def test_local_abort_discards_buffered_speech(self):
        import importlib
        import sys
        stubs = {name: MagicMock() for name in ('soundfile', 'torch') if name not in sys.modules}
        with patch.dict(sys.modules, stubs):
            for name in ('core.streaming.local_engine', 'core.streaming.vad'):
                sys.modules.pop(name, None)
            local_engine = importlib.import_module('core.streaming.local_engine')
            engine = local_engine.LocalStreamingEngine.__new__(local_engine.LocalStreamingEngine)
            engine.language = 'cs'
            engine.on_transcript = AsyncMock()
            engine.segments = [{'text': 'kept'}]
            engine._running = True
            engine._decoder = MagicMock()
            engine._decoder.flush = AsyncMock()
            engine._decoder.stop = AsyncMock()
            engine._vad = MagicMock()
            engine._handle_speech_segment = AsyncMock()
            result = async_to_sync(engine.abort)()
            for name in ('core.streaming.local_engine', 'core.streaming.vad'):
                sys.modules.pop(name, None)
        self.assertEqual(result, [{'text': 'kept'}])
        self.assertFalse(engine._running)
        engine._decoder.flush.assert_not_awaited()
        engine._vad.flush.assert_not_called()
        engine._handle_speech_segment.assert_not_awaited()
        engine.on_transcript.assert_not_awaited()
        engine._decoder.stop.assert_awaited()


class CatchAllLoggingTest(LivePolicyBase):
    def test_log_names_location_not_message(self):
        async def run():
            communicator = await self.started(LOCAL_START)
            with patch.object(LiveTranscriptionConsumer, '_policy_allows_control',
                              AsyncMock(side_effect=RuntimeError('secret detail'))):
                with self.assertLogs('core.consumers', 'ERROR') as logs:
                    await communicator.send_json_to({'type': 'pause'})
                    await communicator.receive_json_from(timeout=3)
            await communicator.disconnect()
            return logs
        logs = async_to_sync(run)()
        line = next(m for m in logs.output if 'handling failed' in m)
        self.assertIn('RuntimeError', line)
        self.assertRegex(line, r'at \S+:\S+:\d+')
        self.assertNotIn('secret', ' '.join(logs.output))


class HangingCheckTest(LivePolicyBase):
    """R3-2: a hanging denial check never leaves the engine running."""

    async def hang(self, *args, **kwargs):
        await asyncio.sleep(30)

    def test_disconnect_cancelled_during_check_aborts_engine(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60):
                communicator = await self.started(CLOUD_START)
                with patch.object(LiveTranscriptionConsumer, '_session_denial',
                                  AsyncMock(side_effect=self.hang)):
                    await communicator.send_input({'type': 'websocket.disconnect', 'code': 1000})
                    await asyncio.sleep(0.1)  # disconnect waits in the check
                    communicator.future.cancel()
                    try:
                        await communicator.future
                    except asyncio.CancelledError:
                        pass
                await asyncio.sleep(0.05)
                self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()
        self.engine.abort.assert_awaited()
        self.engine.stop.assert_not_awaited()

    def test_check_timeout_on_disconnect_fails_closed(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60), \
                    patch.object(consumers, 'DENIAL_CHECK_SECONDS', 0.2):
                communicator = await self.started(CLOUD_START)
                with patch.object(LiveTranscriptionConsumer, '_session_denial',
                                  AsyncMock(side_effect=self.hang)):
                    await communicator.disconnect(timeout=3)
                self.assertEqual(recheck_tasks(), [])
        async_to_sync(run)()
        self.engine.abort.assert_awaited()
        self.engine.stop.assert_not_awaited()
        self.assert_session_policy_stopped('check_failed')

    def test_check_timeout_on_stop_fails_closed(self):
        async def run():
            with patch.object(consumers, 'RECHECK_SECONDS', 60), \
                    patch.object(consumers, 'DENIAL_CHECK_SECONDS', 0.2):
                communicator = await self.started(CLOUD_START)
                with patch.object(LiveTranscriptionConsumer, '_session_denial',
                                  AsyncMock(side_effect=self.hang)):
                    await communicator.send_json_to({'type': 'stop'})
                    frame = await communicator.receive_json_from(timeout=3)
                self.assertEqual(frame['code'], 'check_failed')
                await communicator.disconnect()
        async_to_sync(run)()
        self.engine.abort.assert_awaited()
        self.assert_session_policy_stopped('check_failed')

"""Live sessions free their slot, respect the limits and do not lose text."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.consumers import LiveTranscriptionConsumer
from core.models import LiveSession, SiteSettings, Transcription

START = {'type': 'start', 'mode': 'record', 'strategy': 'local_secure',
         'model': 'turbo', 'language': 'cs'}
SEGMENTS = [{'text': 'Dobry den.', 'start': 0, 'end': 1, 'segment_index': 0}]


@override_settings(CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}})
class LiveSessionSlotTest(TransactionTestCase):
    def setUp(self):
        self.users = [User.objects.create_user(f'live{i}', password='pw-live-1') for i in range(3)]
        site = SiteSettings.get()
        site.live_streaming_enabled = True
        site.max_concurrent_live_sessions = 2
        site.save()

    def socket(self, user):
        communicator = WebsocketCommunicator(
            LiveTranscriptionConsumer.as_asgi(), '/ws/live-transcription/')
        communicator.scope['user'] = user
        return communicator

    def session(self, user, **fields):
        return LiveSession.objects.create(
            owner=user, strategy='local_secure', model_name='turbo', **fields)

    def test_dropped_connection_frees_the_slot_and_keeps_the_text(self):
        async def scenario():
            engine = AsyncMock()
            engine.stop.return_value = SEGMENTS
            first = self.socket(self.users[0])
            await first.connect()
            with patch.object(LiveTranscriptionConsumer, '_create_engine',
                              AsyncMock(return_value=engine)):
                await first.send_json_to({**START, 'mode': 'live'})
                await first.receive_json_from()
            await first.disconnect()   # no "stop" message
            again = self.socket(self.users[0])
            connected, _ = await again.connect()
            await again.disconnect()
            return connected

        self.assertTrue(async_to_sync(scenario)())
        session = LiveSession.objects.get()
        self.assertEqual(session.status, 'stopped')
        self.assertIsNotNone(session.stopped_at)
        self.assertEqual(session.streaming_segments, SEGMENTS)

    def test_connection_cancelled_by_the_server_frees_the_slot(self):
        # Daphne cancels a consumer that is still busy some seconds after the
        # connection was lost; disconnect() is never called then.
        async def scenario():
            communicator = self.socket(self.users[0])
            await communicator.connect()
            await communicator.send_json_to(START)
            await communicator.receive_json_from()
            communicator.future.cancel()
            await asyncio.wait([communicator.future])

        async_to_sync(scenario)()
        self.assertEqual(LiveSession.objects.get().status, 'stopped')

    def test_limit_holds_when_everybody_connects_before_anybody_starts(self):
        async def scenario():
            sockets = [self.socket(user) for user in self.users]
            for communicator in sockets:
                self.assertTrue((await communicator.connect())[0])
            replies = []
            for communicator in sockets:
                await communicator.send_json_to(START)
                replies.append((await communicator.receive_json_from())['type'])
            active = await LiveSession.objects.filter(status='active').acount()
            for communicator in sockets:
                await communicator.disconnect()
            return replies, active

        replies, active = async_to_sync(scenario)()
        self.assertEqual(replies, ['session_started', 'session_started', 'error'])
        self.assertEqual(active, 2)

    def test_one_session_per_user_holds_for_two_open_connections(self):
        async def scenario():
            sockets = [self.socket(self.users[0]) for _ in range(2)]
            for communicator in sockets:
                self.assertTrue((await communicator.connect())[0])
            replies = []
            for communicator in sockets:
                await communicator.send_json_to(START)
                replies.append((await communicator.receive_json_from())['type'])
            for communicator in sockets:
                await communicator.disconnect()
            return replies

        self.assertEqual(async_to_sync(scenario)(), ['session_started', 'error'])

    def test_session_left_by_a_crashed_server_does_not_block(self):
        dead = self.session(self.users[0], last_seen_at=timezone.now() - timedelta(minutes=10))
        older = self.session(self.users[1])   # from before last_seen_at existed

        async def scenario():
            communicator = self.socket(self.users[0])
            connected, _ = await communicator.connect()
            self.assertTrue(connected)
            await communicator.send_json_to(START)
            reply = await communicator.receive_json_from()
            await communicator.disconnect()
            return reply['type']

        self.assertEqual(async_to_sync(scenario)(), 'session_started')
        for session in (dead, older):
            session.refresh_from_db()
            self.assertEqual(session.status, 'stopped')

    def test_running_session_still_blocks(self):
        self.session(self.users[0], last_seen_at=timezone.now())

        async def scenario():
            return (await self.socket(self.users[0]).connect())[0]

        self.assertFalse(async_to_sync(scenario)())


class InterruptedRecordingTest(TestCase):
    """The text of a live session that was cut off must not pass for the whole."""

    def setUp(self):
        self.user = User.objects.create_user('live', password='pw-live-1')
        self.client.force_login(self.user)
        self.session = LiveSession.objects.create(
            owner=self.user, strategy='local_secure', model_name='turbo',
            status='stopped', streaming_segments=SEGMENTS)

    def upload(self, **extra):
        with patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                patch('core.tasks.transcribe_audio.delay') as transcribe, \
                patch('core.tasks.post_process_live_recording.delay') as diarize:
            transcribe.return_value.id = diarize.return_value.id = 'task'
            response = self.client.post(reverse('core:record_upload'), {
                'audio': SimpleUploadedFile('r.webm', b'webm', content_type='audio/webm'),
                'session_id': str(self.session.id), 'language': 'cs', 'mode': 'live', **extra})
        self.assertEqual(response.status_code, 200)
        return Transcription.objects.get(), transcribe, diarize

    def test_interrupted_recording_is_transcribed_from_the_audio(self):
        transcription, transcribe, diarize = self.upload(live_incomplete='1')
        self.assertEqual(transcription.status, 'pending')
        self.assertFalse(transcription.segments)
        transcribe.assert_called_once()
        diarize.assert_not_called()

    def test_uninterrupted_recording_keeps_the_live_text(self):
        transcription, transcribe, diarize = self.upload()
        self.assertEqual(transcription.status, 'completed')
        self.assertEqual(transcription.text, 'Dobry den.')
        transcribe.assert_not_called()
        diarize.assert_called_once()

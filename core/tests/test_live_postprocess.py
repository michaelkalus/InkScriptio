from django.test import TestCase
from django.contrib.auth.models import User
from unittest.mock import patch, MagicMock
from core.models import MediaFile, Transcription, LiveSession


class LivePostProcessTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('testuser', 'test@example.com', 'pw')
        self.media_file = MediaFile.objects.create(
            owner=self.user,
            file='test.webm',
            original_filename='recording.webm',
            mime_type='audio/webm',
            file_size=1024,
            source='recording',
        )
        self.transcription = Transcription.objects.create(
            owner=self.user,
            media_file=self.media_file,
            is_live=True,
            status='completed',
            diarization_pending=True,
            segments=[
                {'text': 'Hello world.', 'start': 0.0, 'end': 1.5},
                {'text': 'How are you?', 'start': 1.6, 'end': 3.0},
            ],
            text='Hello world. How are you?',
        )

    def test_task_callable(self):
        """Verify post_process_live_recording task exists and is callable."""
        from core.tasks import post_process_live_recording
        self.assertTrue(callable(post_process_live_recording))

    def test_task_handles_missing_transcription(self):
        """Task should handle non-existent transcription gracefully."""
        from core.tasks import post_process_live_recording
        import uuid
        # Should not raise — just logs and returns
        post_process_live_recording(str(uuid.uuid4()))

    def test_diarization_pending_cleared_on_no_media(self):
        """Task should clear diarization_pending when no media file."""
        from core.tasks import post_process_live_recording
        self.transcription.media_file = None
        self.transcription.save()
        post_process_live_recording(str(self.transcription.id))
        self.transcription.refresh_from_db()
        self.assertFalse(self.transcription.diarization_pending)
        self.assertEqual(self.transcription.status, 'completed')

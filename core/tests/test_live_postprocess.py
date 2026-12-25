from django.test import SimpleTestCase, TestCase
from django.contrib.auth.models import User
from unittest.mock import patch, MagicMock
from core.models import MediaFile, Transcription, LiveSession
from core.utils import flag_segments


class TwoSpeakers:
    """Stands in for the diarization DataFrame (the light environment has no pandas)."""
    rows = [{'start': 0.0, 'end': 1.55, 'speaker': 'SPEAKER_00'},
            {'start': 1.55, 'end': 9.0, 'speaker': 'SPEAKER_01'}]

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, name):
        return MagicMock(**{'nunique.return_value': len({row[name] for row in self.rows})})

    def iterrows(self):
        return enumerate(self.rows)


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

    def test_speakers_are_stored(self):
        # On PostgreSQL this also covers the row lock: media_file is a nullable join.
        from core.tasks import post_process_live_recording
        self.transcription.segments = [
            {'text': 'Hello world.', 'start': 0.0, 'end': 1.5},
            {'text': 'How are you?', 'start': 1.6, 'end': 3.0},
            {'text': 'Fine.', 'start': 3.1, 'end': 4.0, 'flagged': True},
        ]
        self.transcription.save()
        with patch('core.tasks.run_diarization_only', return_value=TwoSpeakers()):
            post_process_live_recording(str(self.transcription.id))
        self.transcription.refresh_from_db()
        self.assertFalse(self.transcription.diarization_pending)
        self.assertEqual(
            [(s['speaker'], s['text'], s.get('flagged', False)) for s in self.transcription.segments],
            [('SPEAKER_00', 'Hello world.', False), ('SPEAKER_01', 'How are you? Fine.', True)])


class FlagSegmentsTest(SimpleTestCase):
    def flagged(self, times):
        segments = [
            {'text': 'long', 'start': 0.0, 'end': 20.0},
            {'text': 'next', 'start': 20.5, 'end': 22.0},
            {'text': 'late', 'start': 40.0, 'end': 41.0},
        ]
        flag_segments(segments, times)
        return [s['text'] for s in segments if s.get('flagged')]

    def test_the_sentence_spoken_at_that_time(self):
        self.assertEqual(self.flagged([15]), ['long'])

    def test_the_closest_sentence_in_a_gap(self):
        self.assertEqual(self.flagged([24, 60]), ['next', 'late'])

    def test_values_that_are_not_times_are_ignored(self):
        self.assertEqual(self.flagged([None, 'x', float('nan'), float('inf'), 10 ** 400, -1, True, {}, [1]]), [])
        self.assertEqual(self.flagged('15'), [])

    def test_no_segments(self):
        segments = []
        flag_segments(segments, [1])
        self.assertEqual(segments, [])

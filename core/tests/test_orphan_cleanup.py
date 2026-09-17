from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase

from core.models import MediaFile, Transcription


class OrphanPendingCleanupTest(TestCase):
    """
    Regression tests for cleanup_orphaned_transcriptions handling PENDING rows.

    A transcription can be left stuck in PENDING when its Celery message is lost
    (worker killed during a deploy/restart before the task started). Before the
    fix, cleanup only looked at PROCESSING rows, so a lost-message PENDING hung
    forever. On worker startup, such orphaned PENDING rows must be re-dispatched.
    """

    def setUp(self):
        self.user = User.objects.create_user('orphanuser', 'orphan@example.com', 'password')
        self.media_file = MediaFile.objects.create(
            owner=self.user,
            file='t.mp3',
            original_filename='t.mp3',
            mime_type='audio/mpeg',
            file_size=1024,
            duration_seconds=60,
        )

    def _make(self, status, task_id='lost-task-id'):
        return Transcription.objects.create(
            media_file=self.media_file,
            owner=self.user,
            status=status,
            celery_task_id=task_id,
        )

    def _mock_inspector(self, mock_inspect, active=None, reserved=None):
        inspector = MagicMock()
        inspector.active.return_value = active or {}
        inspector.reserved.return_value = reserved or {}
        mock_inspect.return_value = inspector

    @patch('core.tasks.transcribe_audio.delay')
    @patch('inkscriptio.celery.app.control.inspect')
    def test_startup_redispatches_orphaned_pending(self, mock_inspect, mock_delay):
        self._mock_inspector(mock_inspect)
        mock_delay.return_value = MagicMock(id='fresh-task-id')
        t = self._make(Transcription.Status.PENDING)

        from core.tasks import cleanup_orphaned_transcriptions
        cleanup_orphaned_transcriptions(on_startup=True)

        mock_delay.assert_called_once_with(str(t.pk))
        t.refresh_from_db()
        # Still PENDING until the re-dispatched task actually runs, but now points
        # at the fresh task id so it is not re-dispatched again.
        self.assertEqual(t.status, Transcription.Status.PENDING)
        self.assertEqual(t.celery_task_id, 'fresh-task-id')

    @patch('core.tasks.transcribe_audio.delay')
    @patch('inkscriptio.celery.app.control.inspect')
    def test_periodic_run_leaves_pending_untouched(self, mock_inspect, mock_delay):
        self._mock_inspector(mock_inspect)
        t = self._make(Transcription.Status.PENDING)

        from core.tasks import cleanup_orphaned_transcriptions
        cleanup_orphaned_transcriptions(on_startup=False)

        mock_delay.assert_not_called()
        t.refresh_from_db()
        self.assertEqual(t.status, Transcription.Status.PENDING)

    @patch('core.tasks.transcribe_audio.delay')
    @patch('inkscriptio.celery.app.control.inspect')
    def test_startup_keeps_pending_with_live_task(self, mock_inspect, mock_delay):
        # A PENDING row whose task is still reserved by a worker is not orphaned.
        self._mock_inspector(mock_inspect, reserved={'w1': [{'id': 'alive-task-id'}]})
        self._make(Transcription.Status.PENDING, task_id='alive-task-id')

        from core.tasks import cleanup_orphaned_transcriptions
        cleanup_orphaned_transcriptions(on_startup=True)

        mock_delay.assert_not_called()

    @patch('core.tasks.transcribe_audio.delay')
    @patch('inkscriptio.celery.app.control.inspect')
    def test_startup_still_fails_orphaned_processing(self, mock_inspect, mock_delay):
        # Existing behavior preserved: orphaned PROCESSING is marked failed.
        self._mock_inspector(mock_inspect)
        t = self._make(Transcription.Status.PROCESSING)

        from core.tasks import cleanup_orphaned_transcriptions
        cleanup_orphaned_transcriptions(on_startup=True)

        t.refresh_from_db()
        self.assertEqual(t.status, Transcription.Status.FAILED)
        mock_delay.assert_not_called()

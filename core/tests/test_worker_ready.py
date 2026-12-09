from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase


def _queue(name):
    return SimpleNamespace(name=name)


class WorkerReadyQueuesTest(SimpleTestCase):
    """The worker_ready sender is the worker Consumer; the queues it consumes
    are on its kombu task_consumer (what `celery inspect active_queues` reports)."""

    def test_queue_names_from_task_consumer(self):
        from inkscriptio.celery import worker_queue_names
        sender = SimpleNamespace(task_consumer=SimpleNamespace(
            queues=[_queue('summary_queue'), _queue('celery')]))
        self.assertEqual(worker_queue_names(sender), ['summary_queue', 'celery'])

    def test_queue_names_unknown_returns_none(self):
        from inkscriptio.celery import worker_queue_names
        self.assertIsNone(worker_queue_names(None))
        self.assertIsNone(worker_queue_names(SimpleNamespace()))
        self.assertIsNone(worker_queue_names(SimpleNamespace(task_consumer=None)))
        self.assertIsNone(worker_queue_names(
            SimpleNamespace(task_consumer=SimpleNamespace(queues=[]))))

    @patch('core.tasks.cleanup_orphaned_transcriptions.apply_async')
    def test_on_worker_ready_passes_queue_names(self, mock_apply):
        from inkscriptio.celery import on_worker_ready
        sender = SimpleNamespace(task_consumer=SimpleNamespace(queues=[_queue('local_queue')]))
        on_worker_ready(sender)
        mock_apply.assert_called_once()
        kwargs = mock_apply.call_args.kwargs
        self.assertEqual(kwargs['countdown'], 15)
        self.assertEqual(kwargs['kwargs']['on_startup'], True)
        self.assertEqual(kwargs['kwargs']['worker_queues'], ['local_queue'])

    @patch('core.tasks.cleanup_orphaned_transcriptions.apply_async')
    def test_on_worker_ready_without_queues_passes_none(self, mock_apply):
        from inkscriptio.celery import on_worker_ready
        on_worker_ready(SimpleNamespace())
        self.assertIsNone(mock_apply.call_args.kwargs['kwargs']['worker_queues'])

    @patch('core.tasks.cleanup_orphaned_transcriptions.apply_async')
    def test_on_worker_ready_passes_aware_ready_time(self, mock_apply):
        from django.utils import timezone
        from django.utils.dateparse import parse_datetime
        from inkscriptio.celery import on_worker_ready
        before = timezone.now()
        on_worker_ready(SimpleNamespace())
        after = timezone.now()
        ready_at = mock_apply.call_args.kwargs['kwargs']['worker_ready_at']
        self.assertIsInstance(ready_at, str)
        parsed = parse_datetime(ready_at)
        self.assertTrue(timezone.is_aware(parsed))
        self.assertTrue(before <= parsed <= after)

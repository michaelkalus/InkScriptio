from django.test import TestCase
from django.contrib.auth.models import User
from core.models import MediaFile, Transcription, SummaryTemplate, AIToolResult
from core.tasks import generate_summary_task
from unittest.mock import patch, MagicMock


class SummaryTaskTest(TestCase):
    def setUp(self):
        """Create test user, media file, transcription, and template."""
        self.user = User.objects.create_user('testuser', 'test@example.com', 'password')

        self.media_file = MediaFile.objects.create(
            owner=self.user,
            file='test.mp3',
            original_filename='test.mp3',
            mime_type='audio/mpeg',
            file_size=1024,
            duration_seconds=60
        )

        self.transcription = Transcription.objects.create(
            media_file=self.media_file,
            owner=self.user,
            status=Transcription.Status.COMPLETED,
            text="This is a test transcription with some content to summarize."
        )

        self.template = SummaryTemplate.objects.create(
            name="Test Template",
            prompt="Summarize this text briefly.",
            is_global=True
        )

    @patch('core.ollama_utils.generate_summary_with_ollama')
    @patch('core.models.SiteSettings.get')
    def test_generate_summary_task_success(self, mock_settings, mock_ollama):
        """Test successful summary generation."""
        # Mock SiteSettings
        mock_settings.return_value = MagicMock(
            ollama_base_url='http://localhost:11434/v1',
            ollama_model='llama3.2-120k'
        )

        # Mock Ollama response
        mock_ollama.return_value = {
            'text': 'This is a brief summary.',
            'model': 'llama3.2-120k',
            'tokens': 50,
            'generation_time': 10.5
        }

        # Run task
        result = generate_summary_task(
            transcription_id=str(self.transcription.id),
            template_id=str(self.template.id),
            provider='ollama'
        )

        # Assertions
        self.assertTrue(result['success'])
        self.assertIn('result_id', result)
        self.assertEqual(result['tokens'], 50)

        # Check AIToolResult was created
        ai_result = AIToolResult.objects.get(id=result['result_id'])
        self.assertEqual(ai_result.tool_type, AIToolResult.ToolType.SUMMARY)
        self.assertEqual(ai_result.llm_provider, 'ollama')
        self.assertEqual(ai_result.model_name, 'llama3.2-120k')
        self.assertEqual(ai_result.tokens_used, 50)
        self.assertEqual(ai_result.result['status'], 'completed')
        self.assertIn('This is a brief summary', ai_result.result['text'])

    def test_generate_summary_task_not_completed(self):
        """Test task fails if transcription is not completed."""
        # Set transcription to pending
        self.transcription.status = Transcription.Status.PENDING
        self.transcription.save()

        # Run task and expect exception
        with self.assertRaises(ValueError) as context:
            generate_summary_task(
                transcription_id=str(self.transcription.id),
                template_id=str(self.template.id),
                provider='ollama'
            )

        self.assertIn('must be completed', str(context.exception))

    @patch('core.ollama_utils.generate_summary_with_ollama')
    @patch('core.models.SiteSettings.get')
    def test_generate_summary_passes_language(self, mock_settings, mock_ollama):
        """Test that transcription language is passed to Ollama."""
        mock_settings.return_value = MagicMock(
            ollama_base_url='http://localhost:11434/v1',
            ollama_model='qwen3-8b-24k',
            ollama_model_large=None
        )
        mock_ollama.return_value = {
            'text': 'Summary text.',
            'model': 'qwen3-8b-24k',
            'tokens': 50,
            'generation_time': 10.5
        }

        self.transcription.language = 'en'
        self.transcription.save()

        generate_summary_task(
            transcription_id=str(self.transcription.id),
            template_id=str(self.template.id),
            provider='ollama'
        )

        call_kwargs = mock_ollama.call_args.kwargs
        self.assertIn('language', call_kwargs)
        self.assertEqual(call_kwargs['language'], 'en')


class AnthropicUtilsTest(TestCase):
    @patch('anthropic.Anthropic')
    def test_generate_summary_with_anthropic_returns_expected_dict(self, mock_anthropic_cls):
        from core.anthropic_utils import generate_summary_with_anthropic

        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client
        mock_response = MagicMock()
        # Realistic Anthropic response: content blocks carry a .type, and a
        # normal completion stops with 'end_turn'.
        mock_response.content = [MagicMock(type='text', text='Test summary.')]
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 20
        mock_response.stop_reason = 'end_turn'
        mock_client.messages.create.return_value = mock_response

        result = generate_summary_with_anthropic(
            prompt="Summarize this.",
            text="Long transcription text.",
            model_name="claude-haiku-4-5-20251001",
            api_key="test-key"
        )

        self.assertEqual(result['text'], 'Test summary.')
        self.assertEqual(result['tokens'], 120)
        self.assertEqual(result['input_tokens'], 100)
        self.assertEqual(result['output_tokens'], 20)
        self.assertEqual(result['model'], 'claude-haiku-4-5-20251001')
        self.assertFalse(result['truncated'])
        self.assertIn('generation_time', result)


class SummaryTaskAnthropicTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('anthropicuser', 'a@example.com', 'password')
        self.media_file = MediaFile.objects.create(
            owner=self.user, file='test.mp3', original_filename='test.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60
        )
        self.transcription = Transcription.objects.create(
            media_file=self.media_file, owner=self.user,
            status=Transcription.Status.COMPLETED,
            text="Test transcription for anthropic."
        )
        self.template = SummaryTemplate.objects.create(
            name="Anthropic Template", prompt="Summarize.", is_global=True
        )

    @patch('core.anthropic_utils.generate_summary_with_anthropic')
    @patch('core.models.SiteSettings.get')
    def test_generate_summary_task_anthropic_success(self, mock_settings, mock_anthropic):
        mock_settings.return_value = MagicMock(
            anthropic_model='claude-haiku-4-5-20251001',
            effective_anthropic_api_key='test-key',
            cloud_summarization_enabled=True, secure_mode_summarization=False,
            ollama_model='llama3.2', ollama_model_large=None,
        )
        mock_anthropic.return_value = {
            'text': 'Claude summary.', 'model': 'claude-haiku-4-5-20251001',
            'tokens': 80, 'generation_time': 2.1
        }

        result = generate_summary_task(
            str(self.transcription.id),
            str(self.template.id),
            provider='anthropic'
        )

        self.assertTrue(result['success'])
        ai_result = AIToolResult.objects.get(id=result['result_id'])
        self.assertEqual(ai_result.result['text'], 'Claude summary.')
        self.assertEqual(ai_result.llm_provider, 'anthropic')


class OrphanSummaryCleanupTest(TestCase):
    """Regression: the periodic (on_startup=False) branch of
    cleanup_orphaned_summaries used timezone/timedelta without importing them,
    raising NameError on every 10-minute run."""

    def setUp(self):
        self.user = User.objects.create_user('orphanuser', 'o@example.com', 'pw')
        self.transcription = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='x')

    def _stuck_summary(self, minutes_ago, status='queued', started_minutes_ago=None,
                       provider='ollama'):
        from datetime import timedelta
        from django.utils import timezone
        result = {'status': status}
        if started_minutes_ago is not None:
            result['processing_started_at'] = (
                timezone.now() - timedelta(minutes=started_minutes_ago)).isoformat()
        r = AIToolResult.objects.create(
            transcription=self.transcription, tool_type='summary',
            llm_provider=provider, result=result)
        # created_at is auto_now_add; backdate it via a raw update.
        AIToolResult.objects.filter(pk=r.pk).update(
            created_at=timezone.now() - timedelta(minutes=minutes_ago))
        return r

    def _cleanup(self, on_startup=False, worker_queues=None, worker_ready_at='now'):
        from django.utils import timezone
        from core.tasks import cleanup_orphaned_summaries
        if worker_ready_at == 'now':
            worker_ready_at = timezone.now().isoformat() if on_startup else None
        cleanup_orphaned_summaries(on_startup=on_startup, worker_queues=worker_queues,
                                   worker_ready_at=worker_ready_at)

    def _ready_minutes_ago(self, minutes):
        from datetime import timedelta
        from django.utils import timezone
        return (timezone.now() - timedelta(minutes=minutes)).isoformat()

    def _status(self, r):
        r.refresh_from_db()
        return r.result['status']

    def test_periodic_cleanup_marks_old_stuck_summary_failed(self):
        r = self._stuck_summary(minutes_ago=7 * 60)
        # Must not raise NameError on the periodic branch.
        self._cleanup()
        r.refresh_from_db()
        self.assertEqual(r.result['status'], 'failed')
        self.assertEqual(r.result['error'], 'Task was interrupted (worker restart or crash)')

    def test_periodic_cleanup_leaves_summary_waiting_in_queue(self):
        r = self._stuck_summary(minutes_ago=40)
        self._cleanup()
        self.assertEqual(self._status(r), 'queued')

    def test_periodic_cleanup_fails_long_processing_summary(self):
        r = self._stuck_summary(minutes_ago=40, status='processing', started_minutes_ago=40)
        self._cleanup()
        self.assertEqual(self._status(r), 'failed')

    def test_periodic_cleanup_uses_processing_start_not_creation(self):
        r = self._stuck_summary(minutes_ago=40, status='processing', started_minutes_ago=5)
        self._cleanup()
        self.assertEqual(self._status(r), 'processing')

    def test_periodic_cleanup_processing_without_start_falls_back_to_creation(self):
        old = self._stuck_summary(minutes_ago=40, status='processing')
        recent = self._stuck_summary(minutes_ago=5, status='processing')
        self._cleanup()
        self.assertEqual(self._status(old), 'failed')
        self.assertEqual(self._status(recent), 'processing')

    def test_startup_cleanup_fails_processing_but_keeps_young_queued(self):
        processing = self._stuck_summary(minutes_ago=2, status='processing', started_minutes_ago=1)
        queued = self._stuck_summary(minutes_ago=40)
        old_queued = self._stuck_summary(minutes_ago=7 * 60)
        self._cleanup(on_startup=True, worker_queues=['summary_queue'])
        self.assertEqual(self._status(processing), 'failed')
        self.assertEqual(self._status(queued), 'queued')
        self.assertEqual(self._status(old_queued), 'failed')

    def test_startup_of_transcription_worker_leaves_ollama_summary(self):
        r = self._stuck_summary(minutes_ago=2, status='processing', started_minutes_ago=1)
        self._cleanup(on_startup=True, worker_queues=['local_queue'])
        self.assertEqual(self._status(r), 'processing')

    def test_startup_of_summary_worker_fails_ollama_summary(self):
        r = self._stuck_summary(minutes_ago=2, status='processing', started_minutes_ago=1)
        self._cleanup(on_startup=True, worker_queues=['summary_queue'])
        self.assertEqual(self._status(r), 'failed')

    def test_startup_of_default_worker_fails_only_anthropic_summary(self):
        anthropic = self._stuck_summary(minutes_ago=2, status='processing',
                                        started_minutes_ago=1, provider='anthropic')
        ollama = self._stuck_summary(minutes_ago=2, status='processing', started_minutes_ago=1)
        self._cleanup(on_startup=True, worker_queues=['celery'])
        self.assertEqual(self._status(anthropic), 'failed')
        self.assertEqual(self._status(ollama), 'processing')

    def test_startup_with_unknown_queues_fails_nothing(self):
        anthropic = self._stuck_summary(minutes_ago=2, status='processing',
                                        started_minutes_ago=1, provider='anthropic')
        ollama = self._stuck_summary(minutes_ago=2, status='processing', started_minutes_ago=1)
        for queues in (None, []):
            self._cleanup(on_startup=True, worker_queues=queues)
            self.assertEqual(self._status(anthropic), 'processing')
            self.assertEqual(self._status(ollama), 'processing')

    def test_startup_never_fails_young_queued_summary(self):
        queued = self._stuck_summary(minutes_ago=5 * 60)
        anthropic_queued = self._stuck_summary(minutes_ago=5 * 60, provider='anthropic')
        self._cleanup(on_startup=True, worker_queues=['summary_queue', 'celery', 'local_queue'])
        self.assertEqual(self._status(queued), 'queued')
        self.assertEqual(self._status(anthropic_queued), 'queued')

    @patch('inkscriptio.celery.app.control.inspect')
    def test_startup_transcription_cleanup_passes_worker_queues(self, mock_inspect):
        from core.tasks import cleanup_orphaned_transcriptions
        inspector = MagicMock()
        inspector.active.return_value = {'w1': [{'id': 'alive'}]}
        inspector.reserved.return_value = {}
        mock_inspect.return_value = inspector
        Transcription.objects.create(
            owner=self.user, status=Transcription.Status.PROCESSING, celery_task_id='alive')
        r = self._stuck_summary(minutes_ago=2, status='processing', started_minutes_ago=1)
        ready_at = self._ready_minutes_ago(0)
        cleanup_orphaned_transcriptions(on_startup=True, worker_queues=['local_queue'],
                                        worker_ready_at=ready_at)
        self.assertEqual(self._status(r), 'processing')
        cleanup_orphaned_transcriptions(on_startup=True, worker_queues=['summary_queue'],
                                        worker_ready_at=ready_at)
        self.assertEqual(self._status(r), 'failed')

    def test_startup_fails_summary_started_before_worker_ready(self):
        r = self._stuck_summary(minutes_ago=10, status='processing', started_minutes_ago=5)
        self._cleanup(on_startup=True, worker_queues=['summary_queue'],
                      worker_ready_at=self._ready_minutes_ago(1))
        self.assertEqual(self._status(r), 'failed')

    def test_startup_spares_summary_started_after_worker_ready(self):
        # The restarted worker claimed the next queued summary during the
        # countdown before the cleanup ran.
        r = self._stuck_summary(minutes_ago=10, status='processing', started_minutes_ago=0)
        self._cleanup(on_startup=True, worker_queues=['summary_queue'],
                      worker_ready_at=self._ready_minutes_ago(1))
        self.assertEqual(self._status(r), 'processing')

    def test_startup_without_start_key_falls_back_to_creation(self):
        old = self._stuck_summary(minutes_ago=10, status='processing')
        new = self._stuck_summary(minutes_ago=0, status='processing')
        self._cleanup(on_startup=True, worker_queues=['summary_queue'],
                      worker_ready_at=self._ready_minutes_ago(1))
        self.assertEqual(self._status(old), 'failed')
        self.assertEqual(self._status(new), 'processing')

    def test_startup_without_ready_time_fails_nothing(self):
        r = self._stuck_summary(minutes_ago=10, status='processing', started_minutes_ago=5)
        self._cleanup(on_startup=True, worker_queues=['summary_queue'], worker_ready_at=None)
        self.assertEqual(self._status(r), 'processing')

    def test_startup_with_malformed_ready_time_fails_nothing(self):
        r = self._stuck_summary(minutes_ago=10, status='processing', started_minutes_ago=5)
        for bad in ('garbage', '2026-13-45T99:00:00+00:00', '2026-12-08T10:00:00'):
            self._cleanup(on_startup=True, worker_queues=['summary_queue'], worker_ready_at=bad)
            self.assertEqual(self._status(r), 'processing')

    def test_startup_with_malformed_stored_start_leaves_summary(self):
        rows = []
        for bad in ('garbage', '2026-13-45T99:00:00+00:00', '2026-12-08T10:00:00', 12345):
            r = self._stuck_summary(minutes_ago=10, status='processing')
            r.result['processing_started_at'] = bad
            r.save(update_fields=['result'])
            rows.append(r)
        self._cleanup(on_startup=True, worker_queues=['summary_queue'],
                      worker_ready_at=self._ready_minutes_ago(1))
        for r in rows:
            self.assertEqual(self._status(r), 'processing')

    def test_periodic_with_malformed_stored_start_does_not_raise(self):
        r = self._stuck_summary(minutes_ago=40, status='processing')
        r.result['processing_started_at'] = '2026-13-45T99:00:00+00:00'
        r.save(update_fields=['result'])
        self._cleanup()
        # Unparseable start: periodic rule falls back to created_at (40 min).
        self.assertEqual(self._status(r), 'failed')

    def test_cleanup_writes_summary_log(self):
        from core.models import SummaryLog
        before = SummaryLog.objects.count()
        self._stuck_summary(minutes_ago=7 * 60)
        self._cleanup()
        self.assertEqual(SummaryLog.objects.count(), before)

    def test_periodic_cleanup_leaves_recent_summary(self):
        from core.tasks import cleanup_orphaned_summaries
        r = self._stuck_summary(minutes_ago=5)
        cleanup_orphaned_summaries(on_startup=False)
        r.refresh_from_db()
        self.assertEqual(r.result['status'], 'queued')

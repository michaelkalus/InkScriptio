from unittest.mock import patch, MagicMock

from django.contrib.auth.models import User
from django.test import TestCase

from core.models import (
    Automation, AutomationRun, AIToolResult, MediaFile, SiteSettings, SummaryTemplate, Transcription,
)
from core.summary_service import (
    SummaryNotAllowed, check_summary_allowed, check_summary_policy, start_summary, summary_queue_for,
)
from core.tasks import generate_summary_task


class SummaryServiceBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('svcuser', 'svc@example.com', 'password')
        self.other = User.objects.create_user('svcother', 'other@example.com', 'password')
        self.site = SiteSettings.get()
        self.transcription = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text="Some text to summarize.")
        self.template = SummaryTemplate.objects.create(
            name="Global", prompt="Summarize.", is_global=True)

    def _code(self, func, *args, **kwargs):
        with self.assertRaises(SummaryNotAllowed) as ctx:
            func(*args, **kwargs)
        return ctx.exception.code


@patch('core.summary_service.check_celery_worker_available', return_value=True)
@patch('core.summary_service.check_ollama_available', return_value=True)
class SummaryPolicyTest(SummaryServiceBase):
    def test_queue_for(self, *_):
        self.assertEqual(summary_queue_for('anthropic'), 'celery')
        self.assertEqual(summary_queue_for('ollama'), 'summary_queue')

    def test_secure_mode_blocks_cloud(self, *_):
        self.user.profile.secure_mode_summarization_user = True
        self.user.profile.save()
        code = self._code(check_summary_allowed, self.user, self.transcription, self.template, 'anthropic')
        self.assertEqual(code, 'secure_mode')

    def test_cloud_disabled(self, *_):
        self.site.cloud_summarization_enabled = False
        self.site.save()
        code = self._code(check_summary_allowed, self.user, self.transcription, self.template, 'anthropic')
        self.assertEqual(code, 'cloud_disabled')

    def test_foreign_private_template(self, *_):
        tpl = SummaryTemplate.objects.create(
            name="Private", prompt="x", is_global=False, owner=self.other)
        code = self._code(check_summary_allowed, self.user, self.transcription, tpl, 'ollama')
        self.assertEqual(code, 'no_template_access')

    def test_global_template_allowed(self, *_):
        check_summary_allowed(self.user, self.transcription, self.template, 'ollama')

    def test_foreign_transcription_denied(self, *_):
        code = self._code(check_summary_policy, self.other, self.transcription, self.template, 'ollama')
        self.assertEqual(code, 'no_transcription_access')

    def test_not_completed(self, *_):
        self.transcription.status = Transcription.Status.PENDING
        self.transcription.save()
        code = self._code(check_summary_policy, self.user, self.transcription, self.template, 'ollama')
        self.assertEqual(code, 'not_completed')

    def test_ollama_down(self, mock_ollama, mock_worker):
        mock_ollama.return_value = False
        code = self._code(check_summary_allowed, self.user, self.transcription, self.template, 'ollama')
        self.assertEqual(code, 'ollama_unavailable')

    def test_no_worker(self, mock_ollama, mock_worker):
        mock_worker.return_value = False
        code = self._code(check_summary_allowed, self.user, self.transcription, self.template, 'ollama')
        self.assertEqual(code, 'no_worker')


@patch('core.summary_service.check_celery_worker_available', return_value=True)
@patch('core.summary_service.check_ollama_available', return_value=True)
class StartSummaryTest(SummaryServiceBase):
    @patch('core.summary_service.generate_summary_task')
    def test_start_summary_creates_queued_result_and_dispatches(self, mock_task, *_):
        with self.captureOnCommitCallbacks(execute=True):
            result = start_summary(self.user, self.transcription, self.template, 'ollama')
        self.assertEqual(result.result, {"status": "queued"})
        mock_task.apply_async.assert_called_once()
        kwargs = mock_task.apply_async.call_args.kwargs
        self.assertEqual(kwargs['queue'], 'summary_queue')
        self.assertEqual(kwargs['kwargs']['result_id'], str(result.id))
        # Old workers reject unknown kwargs during a rolling restart: omit it when unset.
        self.assertNotIn('automation_run_id', kwargs['kwargs'])

    @patch('core.summary_service.generate_summary_task')
    def test_start_summary_links_run(self, mock_task, *_):
        automation = Automation.objects.create(
            owner=self.user, name="A", trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        run = AutomationRun.objects.create(automation=automation, transcription=self.transcription)
        with self.captureOnCommitCallbacks(execute=True):
            result = start_summary(
                self.user, self.transcription, self.template, 'ollama', automation_run=run)
        self.assertEqual(result.automation_run, run)
        self.assertEqual(
            mock_task.apply_async.call_args.kwargs['kwargs']['automation_run_id'], str(run.id))

    @patch('core.summary_service.generate_summary_task')
    def test_start_summary_denied_creates_nothing(self, mock_task, mock_ollama, mock_worker):
        mock_ollama.return_value = False
        with self.assertRaises(SummaryNotAllowed):
            start_summary(self.user, self.transcription, self.template, 'ollama')
        self.assertEqual(AIToolResult.objects.count(), 0)
        mock_task.apply_async.assert_not_called()


class TaskRecheckTest(SummaryServiceBase):
    def _queued(self, provider='anthropic', template=None):
        return AIToolResult.objects.create(
            transcription=self.transcription, tool_type=AIToolResult.ToolType.SUMMARY,
            template=template or self.template, llm_provider=provider, result={"status": "queued"})

    def _run(self, result, provider='anthropic', template=None):
        return generate_summary_task(
            str(self.transcription.id), str((template or self.template).id),
            provider=provider, result_id=str(result.id), automation_run_id=None)

    @patch('core.anthropic_utils.generate_summary_with_anthropic')
    @patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k'})
    def test_task_rechecks_policy_before_cloud_call(self, mock_llm):
        result = self._queued()
        self.user.profile.secure_mode_summarization_user = True
        self.user.profile.save()
        out = self._run(result)
        mock_llm.assert_not_called()
        self.assertFalse(out['success'])
        result.refresh_from_db()
        self.assertEqual(result.result['status'], 'failed')
        self.assertEqual(out['error_code'], 'secure_mode')
        self.assertEqual(result.result['error'], "Cloud providers are disabled in secure mode")

    @patch('core.anthropic_utils.generate_summary_with_anthropic')
    @patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k'})
    def test_task_rechecks_template_access(self, mock_llm):
        tpl = SummaryTemplate.objects.create(
            name="Mine", prompt="x", is_global=False, owner=self.user)
        result = self._queued(template=tpl)
        tpl.owner = self.other
        tpl.save()
        out = self._run(result, template=tpl)
        mock_llm.assert_not_called()
        self.assertFalse(out['success'])
        result.refresh_from_db()
        self.assertEqual(result.result['status'], 'failed')
        self.assertEqual(out['error_code'], 'no_template_access')
        self.assertEqual(result.result['error'], "You don't have access to this template")

    @patch('core.anthropic_utils.generate_summary_with_anthropic')
    @patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k'})
    def test_task_ignores_duplicate_delivery(self, mock_llm):
        result = self._queued()
        result.result = {"status": "processing"}
        result.save()
        out = self._run(result)
        mock_llm.assert_not_called()
        self.assertFalse(out['success'])
        result.refresh_from_db()
        self.assertEqual(result.result['status'], 'processing')

    @patch('core.anthropic_utils.generate_summary_with_anthropic')
    @patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k'})
    def test_task_fails_without_owner(self, mock_llm):
        result = self._queued()
        Transcription.objects.filter(pk=self.transcription.pk).update(owner=None)
        out = self._run(result)
        mock_llm.assert_not_called()
        self.assertFalse(out['success'])
        result.refresh_from_db()
        self.assertEqual(result.result['status'], 'failed')

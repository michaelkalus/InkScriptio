"""The sign-in age limit stops e-mail with summary and cloud summaries only."""
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AuditEvent
from core.automations import actions, engine
from core.automations.actions import (
    CreateSummaryAction, SendEmailAction, SendNotificationAction,
)
from core.models import (
    AIToolResult, Automation, AutomationRun, AutomationStep, SiteSettings,
    SummaryTemplate, Transcription,
)

MAIL = dict(EMAIL_HOST='smtp.test',
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


class SignInBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('aged', 'aged@example.com', 'pw')
        self.site = SiteSettings.get()
        self.site.api_read_sign_in_max_age_days = 30
        self.site.automations_enabled = True
        self.site.automation_external_channels = ['email', 'email_notification']
        self.site.email_notifications_enabled = True
        self.site.save()
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='Transcript text.')
        self.template = SummaryTemplate.objects.create(name='tpl', prompt='x', is_global=True)
        self.automation = Automation.objects.create(
            owner=self.user, name='Auto', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        self.run = AutomationRun.objects.create(automation=self.automation, transcription=self.t)

    def login_days_ago(self, days):
        self.user.last_login = None if days is None else timezone.now() - timedelta(days=days)
        self.user.save(update_fields=['last_login'])


@override_settings(**MAIL)
class EmailStepTest(SignInBase):
    def add_summary(self):
        res = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama',
            result={'status': 'completed', 'text': 'Body.'}, automation_run=self.run)
        self.run.step_results = [{
            'order': 0, 'action_type': 'create_summary', 'status': 'done',
            'output_ref': {'ai_tool_result_id': str(res.id)}}]
        self.run.save()

    def execute(self, action, key):
        self.run.refresh_from_db()
        return action.execute(self.run, {'order': 1, 'action_type': key, 'config': {}})

    def attempts(self):
        return AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND)

    def test_send_email_refused_when_stale(self):
        self.add_summary()
        self.login_days_ago(31)
        out = self.execute(SendEmailAction(), 'send_email')
        self.assertEqual(out.status, 'failed')
        self.assertEqual(out.error, str(actions.SIGN_IN_REASON))
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(self.attempts().exists())
        self.run.refresh_from_db()
        self.assertFalse(any(e.get('attempt_id') for e in self.run.step_results))

    def test_send_email_allowed_when_recent(self):
        self.add_summary()
        self.login_days_ago(1)
        out = self.execute(SendEmailAction(), 'send_email')
        self.assertEqual(out.status, 'done')
        self.assertEqual(len(mail.outbox), 1)

    def test_send_email_allowed_when_limit_empty(self):
        self.add_summary()
        self.site.api_read_sign_in_max_age_days = None
        self.site.save()
        self.login_days_ago(None)
        out = self.execute(SendEmailAction(), 'send_email')
        self.assertEqual(out.status, 'done')
        self.assertEqual(len(mail.outbox), 1)

    def test_notification_still_sent_when_stale(self):
        self.login_days_ago(31)
        out = self.execute(SendNotificationAction(), 'send_notification')
        self.assertEqual(out.status, 'done')
        self.assertEqual(len(mail.outbox), 1)

    def test_run_is_terminal_and_not_resent_after_sign_in(self):
        self.add_summary()
        self.login_days_ago(31)
        automation = Automation.objects.create(
            owner=self.user, name='Mailer',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        AutomationStep.objects.create(automation=automation, order=1, action_type='send_email')
        with patch('core.tasks.advance_run', MagicMock(), create=True):
            run = engine.start_run(automation, self.t)
            engine.advance(run.id)
            run.refresh_from_db()
            self.assertEqual(run.status, AutomationRun.Status.FAILED)
            self.login_days_ago(0)
            engine.reconcile_runs()
            engine.advance(run.id)
        run.refresh_from_db()
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(len(mail.outbox), 0)


@patch('core.summary_service.generate_summary_task')
@patch('core.summary_service.check_celery_worker_available', return_value=True)
@patch('core.summary_service.check_ollama_available', return_value=True)
class SummaryProviderTest(SignInBase):
    def step(self, mode):
        return {'order': 0, 'action_type': 'create_summary', 'config': {'mode': mode},
                'summary_template_id': self.template.id}

    def allow_cloud(self):
        self.site.cloud_summarization_enabled = True
        self.site.save()
        patcher = patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_auto_summary_goes_local_when_stale(self, *_):
        self.allow_cloud()
        self.login_days_ago(0)
        self.assertEqual(actions.resolve_provider('auto', self.user, self.site), 'anthropic')
        self.login_days_ago(31)
        self.assertEqual(actions.resolve_provider('auto', self.user, self.site), 'ollama')

    def test_explicit_cloud_summary_fails_when_stale(self, *_):
        self.allow_cloud()
        self.login_days_ago(31)
        with patch('core.summary_service.start_summary') as start:
            out = CreateSummaryAction().execute(self.run, self.step('cloud'))
        self.assertEqual(out.status, 'failed')
        self.assertEqual(out.error, str(actions.SIGN_IN_REASON))
        start.assert_not_called()
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.GENERATE_SUMMARY).exists())

    def test_explicit_cloud_summary_works_when_recent(self, *_):
        self.allow_cloud()
        self.login_days_ago(1)
        out = CreateSummaryAction().execute(self.run, self.step('cloud'))
        self.assertEqual(out.status, 'waiting')

    def test_local_summary_unaffected_when_stale(self, *_):
        self.login_days_ago(31)
        out = CreateSummaryAction().execute(self.run, self.step('local'))
        self.assertEqual(out.status, 'waiting')

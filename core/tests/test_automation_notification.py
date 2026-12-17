"""Send-notification automation action: content-free e-mail, audit, validation."""
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AuditEvent
from core.automations.actions import REGISTRY, SendNotificationAction
from core.automations.validation import validate_automation
from core.models import (
    AIToolResult, Automation, AutomationRun, SiteSettings, SummaryTemplate, Transcription,
)

SUMMARY_TEXT = 'Confidential summary body.'
MAIL = dict(EMAIL_HOST='smtp.test',
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


@override_settings(**MAIL)
class NotificationBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('notifier', 'notifier@example.com', 'pw')
        self.user.last_login = timezone.now()
        self.user.save(update_fields=['last_login'])
        self.site = SiteSettings.get()
        self.site.automation_external_channels = ['email_notification']
        self.site.email_notifications_enabled = True
        self.site.save()
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='Transcript.',
            original_filename_snapshot='secret-meeting.mp3')
        self.template = SummaryTemplate.objects.create(
            name='secret-template', prompt='x', is_global=True)
        self.automation = Automation.objects.create(
            owner=self.user, name='Auto one',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        self.run = AutomationRun.objects.create(automation=self.automation, transcription=self.t)
        self.action = SendNotificationAction()

    def add_summary(self, run, order):
        res = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama',
            result={'status': 'completed', 'text': SUMMARY_TEXT}, automation_run=run)
        run.step_results = list(run.step_results or []) + [{
            'order': order, 'action_type': 'create_summary', 'status': 'done',
            'output_ref': {'ai_tool_result_id': str(res.id)}}]
        run.save()
        return res

    def step(self, order=0):
        return {'order': order, 'action_type': 'send_notification', 'config': {}}

    def run_step(self, order=0):
        self.run.refresh_from_db()
        return self.action.execute(self.run, self.step(order))

    def events(self, phase=None):
        items = list(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND))
        if phase:
            items = [e for e in items if e.details.get('phase') == phase]
        return items


class SendNotificationTest(NotificationBase):
    def test_registered(self):
        self.assertIsInstance(REGISTRY['send_notification'], SendNotificationAction)
        self.assertEqual(SendNotificationAction.external_channel, 'email_notification')

    def test_sends_without_a_summary_step(self):
        outcome = self.run_step(order=0)
        self.assertEqual(outcome.status, 'done')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['notifier@example.com'])

    def test_mail_has_links_and_no_content(self):
        self.add_summary(self.run, 0)
        self.run_step(order=1)
        body = mail.outbox[0].body + mail.outbox[0].subject + str(mail.outbox[0].alternatives)
        self.assertIn(f'/transcriptions/{self.t.id}/', body)
        self.assertIn('/settings/automations/', body)
        for secret in (self.t.display_filename, self.automation.name, SUMMARY_TEXT,
                       'Transcript.', 'secret-template'):
            self.assertNotIn(secret, body)

    def test_unavailable_when_channel_off(self):
        self.site.automation_external_channels = ['email']
        self.site.save()
        out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertTrue(out.error)
        self.assertEqual(mail.outbox, [])

    def test_unavailable_when_site_switch_off(self):
        self.site.email_notifications_enabled = False
        self.site.save()
        self.assertEqual(self.run_step().status, 'failed')
        self.assertEqual(mail.outbox, [])

    def test_user_without_email_fails(self):
        self.user.email = ''
        self.user.save()
        self.assertEqual(self.run_step().status, 'failed')
        self.assertEqual(mail.outbox, [])

    def test_attempt_then_outcome_audit_rows(self):
        out = self.run_step()
        attempt, outcome = self.events('attempt'), self.events('outcome')
        self.assertEqual(len(attempt), 1)
        self.assertEqual(len(outcome), 1)
        self.assertLess(attempt[0].pk, outcome[0].pk)
        d = attempt[0].details
        self.assertEqual(d['channel'], 'email_notification')
        self.assertEqual(d['content_type'], 'notification')
        self.assertEqual(d['destination'], 'notifier@example.com')
        self.assertEqual(d['transcription_id'], str(self.t.id))
        self.assertEqual(d['automation_id'], str(self.automation.id))
        self.assertEqual(d['run_id'], str(self.run.id))
        self.assertEqual(d['attempt_id'], out.output_ref['attempt_id'])
        self.assertNotIn('ai_tool_result_id', d)
        self.assertTrue(outcome[0].details['success'])
        self.assertEqual(outcome[0].details['channel'], 'email_notification')
        self.assertEqual(outcome[0].details['attempt_id'], d['attempt_id'])
        for e in self.events():
            self.assertNotIn(SUMMARY_TEXT, json.dumps(e.details))

    def test_failed_send_is_audited_and_fails_step(self):
        with patch('core.notifications.send_automation_notification_email',
                   side_effect=RuntimeError('smtp secret')):
            out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertNotIn('smtp secret', out.error)
        self.assertFalse(self.events('outcome')[0].details['success'])

    def test_repeat_refused_when_attempt_stored(self):
        self.run.step_results = [{'order': 0, 'attempt_id': 'earlier'}]
        self.run.save()
        out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.events(), [])

    def test_incomplete_transcript_warning_present(self):
        self.run.transcript_incomplete = True
        self.run.save()
        self.run_step()
        self.assertIn('incomplete transcript', mail.outbox[0].body)
        self.assertIn('incomplete transcript', mail.outbox[0].alternatives[0][0])

    def test_no_warning_when_complete(self):
        self.run_step()
        self.assertNotIn('incomplete', mail.outbox[0].body)

    def test_ignores_personal_email_notifications_preference(self):
        self.user.profile.email_notifications = False
        self.user.profile.save()
        self.assertEqual(self.run_step().status, 'done')
        self.assertEqual(len(mail.outbox), 1)

    def test_email_in_user_language(self):
        self.user.profile.language = 'cs'
        self.user.profile.save()
        self.run_step()
        from django.utils import translation
        from django.utils.translation import gettext
        with translation.override('cs'):
            expected = gettext('Automation finished')
        self.assertNotEqual(expected, 'Automation finished')
        self.assertEqual(mail.outbox[0].subject, expected)


class NotificationValidationTest(NotificationBase):
    def test_validation_accepts_notification_without_summary(self):
        cleaned = validate_automation(self.user, {
            'name': 'n', 'trigger_type': Automation.Trigger.TRANSCRIPTION_COMPLETED,
            'steps': [{'action_type': 'send_notification'}]})
        self.assertEqual(cleaned['steps'][0]['action_type'], 'send_notification')
        self.assertEqual(cleaned['steps'][0]['config'], {})

    def test_validate_config_drops_everything(self):
        self.assertEqual(self.action.validate_config({'config': {'to': 'x@y.z'}}), {})


class NotificationEditorTest(NotificationBase):
    def test_editor_offers_the_step_and_loads_static_script(self):
        from django.urls import reverse
        self.site.automations_enabled = True
        self.site.save()
        self.client.force_login(self.user)
        response = self.client.get(reverse('core:automation_create'))
        self.assertContains(response, 'value="send_notification"')
        self.assertContains(response, 'js/automation_edit.')
        self.assertNotContains(response, 'function automationEditor')

    def test_editor_script_is_not_deferred_and_follows_its_data(self):
        import re
        from django.urls import reverse
        self.site.automations_enabled = True
        self.site.save()
        self.client.force_login(self.user)
        html = self.client.get(reverse('core:automation_create')).content.decode()
        tag = re.search(r'<script[^>]*js/automation_edit\.[^>]*>', html).group(0)
        self.assertNotIn('defer', tag)
        self.assertNotIn('async', tag)
        self.assertLess(html.index('id="automation-editor-data"'), html.index(tag))

    def test_describe_names_the_step(self):
        from core.automation_views import describe_automation
        from core.models import AutomationStep
        AutomationStep.objects.create(
            automation=self.automation, order=0, action_type='send_notification')
        parts = describe_automation(self.automation)
        self.assertEqual(len(parts['steps']), 1)
        self.assertNotEqual(parts['steps'][0], 'Unknown action')

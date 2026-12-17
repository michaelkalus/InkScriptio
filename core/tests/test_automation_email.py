"""Send-email automation action: authorization, audit-before-send, outcome."""
import json
import smtplib
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AuditEvent
from core.automations.actions import REGISTRY, SendEmailAction
from core.models import (
    AIToolResult, Automation, AutomationRun, SiteSettings, SummaryTemplate, Transcription,
)

SUMMARY_TEXT = 'Confidential summary body.'
MAIL = dict(EMAIL_HOST='smtp.test',
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


@override_settings(**MAIL)
class EmailBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('mailer', 'mailer@example.com', 'pw')
        self.user.last_login = timezone.now()
        self.user.save(update_fields=['last_login'])
        self.site = SiteSettings.get()
        self.site.automation_external_channels = ['email']
        self.site.email_notifications_enabled = True
        self.site.save()
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='Transcript.')
        self.template = SummaryTemplate.objects.create(name='tpl', prompt='x', is_global=True)
        self.automation = Automation.objects.create(
            owner=self.user, name='Auto one',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        self.run = AutomationRun.objects.create(automation=self.automation, transcription=self.t)
        self.result = self.add_summary(self.run, 0)
        self.action = SendEmailAction()

    def add_summary(self, run, order, text=SUMMARY_TEXT, status='completed'):
        res = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama',
            result={'status': status, 'text': text}, automation_run=run)
        run.step_results = list(run.step_results or []) + [{
            'order': order, 'action_type': 'create_summary', 'status': 'done',
            'output_ref': {'ai_tool_result_id': str(res.id)}}]
        run.save()
        return res

    def step(self, order=1, **extra):
        return {'order': order, 'action_type': 'send_email', 'config': {}, **extra}

    def run_step(self, order=1, **extra):
        self.run.refresh_from_db()
        return self.action.execute(self.run, self.step(order, **extra))

    def events(self, phase=None):
        qs = AuditEvent.objects.filter(event_type=AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND)
        items = list(qs)
        if phase:
            items = [e for e in items if e.details.get('phase') == phase]
        return items


class SendEmailTest(EmailBase):
    def test_registered(self):
        self.assertIsInstance(REGISTRY['send_email'], SendEmailAction)
        self.assertEqual(SendEmailAction.external_channel, 'email')

    def test_validate_config_drops_everything(self):
        self.assertEqual(self.action.validate_config(
            {'config': {'to': 'evil@example.com'}, 'to': 'x@y.z'}), {})

    def test_sends_to_profile_email_only(self):
        out = self.run_step(config={'to': 'evil@example.com'})
        self.assertEqual(out.status, 'done')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['mailer@example.com'])
        self.assertEqual(out.output_ref['ai_tool_result_id'], str(self.result.id))
        self.assertTrue(out.output_ref['attempt_id'])
        self.assertIn(SUMMARY_TEXT, mail.outbox[0].body)

    def test_channel_disabled_fails_step(self):
        self.site.automation_external_channels = []
        self.site.save()
        out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertTrue(out.error)
        self.assertEqual(mail.outbox, [])

    def test_global_email_switch_off_fails_step(self):
        self.site.email_notifications_enabled = False
        self.site.save()
        self.assertEqual(self.run_step().status, 'failed')
        self.assertEqual(mail.outbox, [])

    def test_user_without_email_fails_step(self):
        self.user.email = ''
        self.user.save()
        self.assertEqual(self.run_step().status, 'failed')
        self.assertEqual(mail.outbox, [])

    def test_secure_mode_user_still_gets_email(self):
        self.user.profile.secure_mode_summarization_user = True
        self.user.profile.save()
        self.assertEqual(self.run_step().status, 'done')
        self.assertEqual(len(mail.outbox), 1)

    def test_no_completed_summary_fails_step(self):
        self.run.step_results = []
        self.run.save()
        out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.events(), [])

    def test_uses_summary_from_parent_run(self):
        other = Automation.objects.create(
            owner=self.user, name='child',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        child = AutomationRun.objects.create(
            automation=other, transcription=self.t, parent_run=self.run)
        out = self.action.execute(child, self.step(order=0))
        self.assertEqual(out.status, 'done')
        self.assertEqual(len(mail.outbox), 1)

    def test_html_escapes_summary(self):
        self.result.result = {'status': 'completed', 'text': '<script>alert(1)</script>'}
        self.result.save()
        self.run_step()
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('<script>alert(1)</script>', html)

    def test_plain_text_part_is_not_html_escaped(self):
        self.t.original_filename_snapshot = 'Q&A <draft>.mp3'
        self.t.save()
        self.template.name = 'Notes & "tasks"'
        self.template.save()
        self.automation.name = 'R&D <flow>'
        self.automation.save()
        self.run_step()
        body = mail.outbox[0].body
        self.assertNotIn('&amp;', body)
        self.assertNotIn('&lt;', body)
        self.assertNotIn('&quot;', body)
        self.assertIn('Q&A <draft>.mp3', body)
        self.assertIn('R&D <flow>', body)
        self.assertIn('Notes & "tasks"', body)
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn('Q&amp;A &lt;draft&gt;.mp3', html)

    def test_outcome_event_carries_destination_and_result_id(self):
        self.run_step()
        attempt, outcome = self.events('attempt')[0], self.events('outcome')[0]
        self.assertEqual(outcome.details['destination'], 'mailer@example.com')
        self.assertEqual(outcome.details['ai_tool_result_id'], str(self.result.id))
        self.assertEqual(outcome.details['destination'], attempt.details['destination'])
        self.assertEqual(outcome.details['ai_tool_result_id'],
                         attempt.details['ai_tool_result_id'])

    def test_run_vanished_before_attempt_is_stored_fails_without_send(self):
        with patch('core.automations.engine.record_step_data', return_value=False):
            out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertTrue(out.error)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.events(), [])

    def test_subject_has_no_header_injection(self):
        self.t.original_filename_snapshot = 'a\r\nBcc: evil@example.com.mp3'
        self.t.save()
        self.run_step()
        self.assertNotIn('\n', mail.outbox[0].subject)
        self.assertNotIn('\r', mail.outbox[0].subject)

    def test_email_in_user_language(self):
        self.user.profile.language = 'cs'
        self.user.profile.save()
        self.run_step()
        self.assertIn('Souhrn', mail.outbox[0].subject)

    def test_external_send_audit_logged_without_content(self):
        out = self.run_step()
        attempt, outcome = self.events('attempt'), self.events('outcome')
        self.assertEqual(len(attempt), 1)
        self.assertEqual(len(outcome), 1)
        d = attempt[0].details
        self.assertEqual(d['channel'], 'email')
        self.assertEqual(d['destination'], 'mailer@example.com')
        self.assertEqual(d['content_type'], 'summary')
        self.assertEqual(d['transcription_id'], str(self.t.id))
        self.assertEqual(d['ai_tool_result_id'], str(self.result.id))
        self.assertEqual(d['automation_id'], str(self.automation.id))
        self.assertEqual(d['run_id'], str(self.run.id))
        self.assertEqual(d['attempt_id'], out.output_ref['attempt_id'])
        self.assertTrue(outcome[0].details['success'])
        self.assertEqual(outcome[0].details['attempt_id'], d['attempt_id'])
        for e in self.events():
            self.assertNotIn(SUMMARY_TEXT, json.dumps(e.details))

    def test_smtp_error_fails_step_and_audits_failure(self):
        with patch('django.core.mail.backends.locmem.EmailBackend.send_messages',
                   side_effect=smtplib.SMTPException('secret detail')):
            out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertNotIn('secret detail', out.error)
        outcome = self.events('outcome')
        self.assertEqual(len(outcome), 1)
        self.assertFalse(outcome[0].details['success'])
        self.assertNotIn('secret detail', json.dumps(outcome[0].details))

    def assert_clean_error_log(self, logs, marker):
        self.assertTrue(logs.records)
        for record in logs.records:
            self.assertIsNone(record.exc_info)
            self.assertNotIn(marker, record.getMessage())
            self.assertNotIn(marker, str(record.args))

    def test_send_failure_log_has_no_exception_text(self):
        marker = 'MARKER-SUBJECT-LEAK'
        with patch('django.core.mail.backends.locmem.EmailBackend.send_messages',
                   side_effect=smtplib.SMTPException(marker)):
            with self.assertLogs('core.automations.actions', level='ERROR') as logs:
                self.run_step()
        self.assert_clean_error_log(logs, marker)
        self.assertIn('SMTPException', logs.records[0].getMessage())

    def test_attempt_failure_and_outcome_audit_logs_have_no_exception_text(self):
        marker = 'MARKER-DB-LEAK'
        with patch('core.automations.actions.AuditEvent.log', side_effect=RuntimeError(marker)):
            with self.assertLogs('core.automations.actions', level='ERROR') as logs:
                self.run_step()
        self.assert_clean_error_log(logs, marker)

    def test_outcome_audit_failure_log_has_no_exception_text(self):
        marker = 'MARKER-OUTCOME-LEAK'
        real = AuditEvent.log

        def flaky(*args, **kwargs):
            if (kwargs.get('details') or {}).get('phase') == 'outcome':
                raise RuntimeError(marker)
            return real(*args, **kwargs)

        with patch('core.automations.actions.AuditEvent.log', side_effect=flaky):
            with self.assertLogs('core.automations.actions', level='ERROR') as logs:
                self.run_step()
        self.assert_clean_error_log(logs, marker)

    def test_zero_sent_counts_as_failure(self):
        with patch('django.core.mail.backends.locmem.EmailBackend.send_messages',
                   return_value=0):
            out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertFalse(self.events('outcome')[0].details['success'])

    def test_console_backend_counts_as_unavailable(self):
        with override_settings(
                EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend'):
            out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertEqual(mail.outbox, [])

    def test_no_email_host_counts_as_unavailable(self):
        with override_settings(EMAIL_HOST=''):
            self.assertEqual(self.run_step().status, 'failed')

    def test_audit_attempt_written_before_send(self):
        seen = {}

        def fake_send(backend, messages):
            seen['attempts'] = len(self.events('attempt'))
            seen['stored'] = [e.get('attempt_id') for e in
                              AutomationRun.objects.get(pk=self.run.pk).step_results
                              if e.get('order') == 1]
            return 1

        with patch('django.core.mail.backends.locmem.EmailBackend.send_messages',
                   fake_send):
            self.run_step()
        self.assertEqual(seen['attempts'], 1)
        self.assertTrue(seen['stored'][0])

    def test_audit_write_failure_prevents_send(self):
        with patch('core.automations.actions.AuditEvent.log', side_effect=RuntimeError('db')):
            out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertEqual(mail.outbox, [])

    def test_existing_attempt_without_outcome_is_not_resent(self):
        from core.automations import engine
        engine.record_step_data(str(self.run.id), 1, attempt_id='prev-attempt')
        out = self.run_step()
        self.assertEqual(out.status, 'failed')
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.events('attempt'), [])

    def test_email_switch_turned_off_after_queueing_blocks_send(self):
        self.run.refresh_from_db()
        stale = self.run
        SiteSettings.objects.filter(pk=self.site.pk).update(automation_external_channels=[])
        out = self.action.execute(stale, self.step())
        self.assertEqual(out.status, 'failed')
        self.assertEqual(mail.outbox, [])

    def test_address_read_at_send_time(self):
        self.run.refresh_from_db()
        stale = self.run
        User.objects.filter(pk=self.user.pk).update(email='new@example.com')
        self.action.execute(stale, self.step())
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])


class SummaryEmailDisclosureAndFooterTest(EmailBase):
    def test_disclosure_in_both_parts_when_enabled(self):
        self.site.ai_disclosure_summary_enabled = True
        self.site.ai_disclosure_summary_text = 'Made by AI & <co>'
        self.site.save()
        self.run_step()
        body = mail.outbox[0].body
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn('Made by AI & <co>', body)
        self.assertIn('Made by AI &amp; &lt;co&gt;', html)
        self.assertNotIn('Made by AI & <co>', html)

    def test_no_disclosure_when_disabled(self):
        self.site.ai_disclosure_summary_enabled = False
        self.site.ai_disclosure_summary_text = 'Made by AI'
        self.site.save()
        self.run_step()
        self.assertNotIn('Made by AI', mail.outbox[0].body)
        self.assertNotIn('Made by AI', mail.outbox[0].alternatives[0][0])

    def test_no_disclosure_when_blank(self):
        self.site.ai_disclosure_summary_enabled = True
        self.site.ai_disclosure_summary_text = '   '
        self.site.save()
        self.run_step()
        self.assertNotIn('ai-disclosure', mail.outbox[0].alternatives[0][0])

    @override_settings(SITE_URL='http://testserver')
    def test_footer_points_to_automation_settings(self):
        from django.urls import reverse
        from django.utils import translation
        self.run_step()
        body = mail.outbox[0].body
        html = mail.outbox[0].alternatives[0][0]
        with translation.override('en'):
            path = reverse('core:automation_list')
        url = 'http://testserver' + path
        for part in (body, html):
            self.assertIn(url, part)
            self.assertIn('Auto one', part)
            self.assertNotIn('Manage notification settings', part)

    def test_other_emails_keep_notification_footer(self):
        from django.template.loader import render_to_string
        html = render_to_string('emails/transcription_failed.html', {
            'settings_url': 'http://x/settings/', 'username': 'u'})
        self.assertIn('Manage notification settings', html)

    def test_footer_in_user_language(self):
        self.user.profile.language = 'cs'
        self.user.profile.save()
        self.run_step()
        self.assertIn('Tento e-mail odeslala va\u0161e automatizace', mail.outbox[0].body)
        self.assertIn('/cs/', mail.outbox[0].body)


class IncompleteTranscriptEmailTest(EmailBase):
    WARNING = ('Note: this summary was created from an incomplete transcript - '
               'some parts of the recording could not be transcribed.')

    def bodies(self):
        msg = mail.outbox[0]
        return msg.body, msg.alternatives[0][0]

    def test_no_warning_for_complete_run(self):
        self.assertEqual(self.run_step().status, 'done')
        text, html = self.bodies()
        self.assertNotIn('incomplete transcript', text)
        self.assertNotIn('incomplete transcript', html)

    def test_warning_when_sending_run_is_incomplete(self):
        AutomationRun.objects.filter(pk=self.run.pk).update(transcript_incomplete=True)
        self.assertEqual(self.run_step().status, 'done')
        text, html = self.bodies()
        self.assertIn(self.WARNING, text)
        self.assertIn(self.WARNING, html)
        self.assertLess(text.index(self.WARNING), text.index(SUMMARY_TEXT))
        self.assertLess(html.index(self.WARNING), html.index(SUMMARY_TEXT))

    def test_warning_when_producing_run_is_incomplete(self):
        parent = self.run
        AutomationRun.objects.filter(pk=parent.pk).update(
            transcript_incomplete=True, status=AutomationRun.Status.COMPLETED)
        child_automation = Automation.objects.create(
            owner=self.user, name='Child',
            trigger_type=Automation.Trigger.AUTOMATION_COMPLETED,
            trigger_automation=self.automation)
        # The flag lives on the producing run only (e.g. a run created before
        # the flag existed); the email still warns.
        self.run = AutomationRun.objects.create(
            automation=child_automation, transcription=self.t, parent_run=parent, depth=1)
        self.assertEqual(self.run_step().status, 'done')
        text, html = self.bodies()
        self.assertIn(self.WARNING, text)
        self.assertIn(self.WARNING, html)

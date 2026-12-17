"""One content-free notice per sign-in period when outgoing steps are skipped."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AuditEvent
from core.automations import actions
from core.automations.actions import (
    SIGN_IN_REASON, SendEmailAction, notify_outward_skipped,
)
from core.models import (
    Automation, AutomationRun, SiteSettings, SummaryTemplate, Transcription, UserProfile,
)

MAIL = dict(EMAIL_HOST='smtp.test',
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


@override_settings(**MAIL)
class SkipNoticeTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('skipper', 'skipper@example.com', 'pw')
        self.stale = timezone.now() - timedelta(days=60)
        self.set_login(self.stale)
        self.site = SiteSettings.get()
        self.site.api_read_sign_in_max_age_days = 30
        self.site.automation_external_channels = []
        self.site.email_notifications_enabled = True
        self.site.save()
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='Transcript.',
            original_filename_snapshot='secret-meeting.mp3')
        self.automation = Automation.objects.create(
            owner=self.user, name='Secret automation',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)

    def set_login(self, value):
        self.user.last_login = value
        self.user.save(update_fields=['last_login'])

    def refuse(self):
        """Refuse one step the way the engine does, return the reason."""
        owner = User.objects.select_related('profile').get(pk=self.user.pk)
        return SendEmailAction().refusal(owner, SiteSettings.get())

    def notices(self):
        return AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.AUTOMATION_SKIP_NOTICE)

    def test_one_notice_for_two_refused_steps(self):
        self.assertEqual(self.refuse(), str(SIGN_IN_REASON))
        self.assertEqual(self.refuse(), str(SIGN_IN_REASON))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.notices().count(), 1)

    def test_new_notice_after_next_sign_in_period(self):
        self.refuse()
        self.set_login(timezone.now() - timedelta(days=45))
        self.refuse()
        self.assertEqual(len(mail.outbox), 1)
        self.set_login(timezone.now() - timedelta(days=40))  # signed in, still stale later
        UserProfile.objects.filter(user=self.user).update(
            automation_skip_notified_at=timezone.now() - timedelta(days=50))
        self.refuse()
        self.assertEqual(len(mail.outbox), 2)

    def test_never_signed_in_gets_exactly_one(self):
        self.set_login(None)
        self.refuse()
        self.refuse()
        self.assertEqual(len(mail.outbox), 1)

    def test_survives_audit_cleanup(self):
        self.refuse()
        AuditEvent.objects.all().delete()
        self.refuse()
        self.assertEqual(len(mail.outbox), 1)

    def test_notice_has_no_content_and_links_to_login(self):
        self.refuse()
        message = mail.outbox[0]
        body = message.subject + message.body + str(message.alternatives)
        self.assertIn('/accounts/login', body)
        for secret in ('secret-meeting', 'Secret automation', 'Transcript.'):
            self.assertNotIn(secret, body)
        self.assertEqual(message.to, ['skipper@example.com'])

    def test_smtp_failure_consumes_notice_and_keeps_step_reason(self):
        with patch('core.notifications._send_email_counted', side_effect=OSError('boom')):
            self.assertEqual(self.refuse(), str(SIGN_IN_REASON))
        self.assertEqual(self.notices().count(), 0)
        self.assertEqual(self.refuse(), str(SIGN_IN_REASON))
        self.assertEqual(len(mail.outbox), 0)  # the claim stays consumed

    def test_not_sent_when_email_notifications_disabled(self):
        self.site.email_notifications_enabled = False
        self.site.save()
        self.assertEqual(self.refuse(), str(SIGN_IN_REASON))
        self.assertEqual(mail.outbox, [])
        # the claim was not consumed: switching the site switch on sends it
        self.site.email_notifications_enabled = True
        self.site.save()
        self.refuse()
        self.assertEqual(len(mail.outbox), 1)

    def test_personal_preference_is_ignored(self):
        UserProfile.objects.filter(user=self.user).update(email_notifications=False)
        self.refuse()
        self.assertEqual(len(mail.outbox), 1)

    def test_needs_no_automation_channel(self):
        self.assertEqual(self.site.automation_external_channels, [])
        owner = User.objects.get(pk=self.user.pk)
        self.assertTrue(notify_outward_skipped(owner, owner.last_login))
        self.assertEqual(len(mail.outbox), 1)

    def test_claim_is_one_conditional_update(self):
        with self.assertNumQueries(1):
            self.assertTrue(actions._claim_skip_notice(self.user, self.stale))
        self.assertFalse(actions._claim_skip_notice(self.user, self.stale))

    def test_claim_uses_the_last_login_the_check_saw(self):
        UserProfile.objects.filter(user=self.user).update(
            automation_skip_notified_at=timezone.now() - timedelta(days=1))
        # The user signed in after the notice, then the check (which saw the
        # older value) refuses: the passed value is older than the notice.
        self.set_login(timezone.now())
        self.assertFalse(actions._claim_skip_notice(self.user, self.stale))
        # Had the check seen the new login, a notice would be due again.
        self.assertTrue(actions._claim_skip_notice(self.user, self.user.last_login))

    def test_never_raises(self):
        with patch.object(actions, '_claim_skip_notice', side_effect=RuntimeError('x')):
            self.assertFalse(notify_outward_skipped(self.user, self.stale))

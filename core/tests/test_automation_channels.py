"""Automation channel list and the neutral sign-in age helper."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from accounts import api_auth
from core.models import SiteSettings


class ChannelListTests(TestCase):
    def test_email_key_kept_and_relabelled(self):
        self.assertEqual(
            str(dict(SiteSettings.AUTOMATION_CHANNEL_CHOICES)['email']), 'Email with summary')

    def test_notification_channel_exists_and_is_off_by_default(self):
        self.assertEqual(
            str(dict(SiteSettings.AUTOMATION_CHANNEL_CHOICES)['email_notification']),
            'Email notification (no content)')
        self.assertFalse(SiteSettings.get().is_automation_channel_enabled('email_notification'))

    def test_existing_email_installation_still_enabled(self):
        site = SiteSettings.get()
        site.automation_external_channels = ['email']
        site.save()
        site = SiteSettings.get()
        self.assertTrue(site.is_automation_channel_enabled('email'))
        self.assertFalse(site.is_automation_channel_enabled('email_notification'))


class SignInExpiredTests(TestCase):
    def test_old_name_is_gone(self):
        self.assertFalse(hasattr(api_auth, 'read_sign_in_expired'))

    def test_expired_and_fresh(self):
        site = SiteSettings.get()
        site.api_read_sign_in_max_age_days = 30
        user = User.objects.create_user('u', password='x')
        user.last_login = timezone.now() - timedelta(days=31)
        self.assertTrue(api_auth.sign_in_expired(user, site))
        user.last_login = timezone.now() - timedelta(days=1)
        self.assertFalse(api_auth.sign_in_expired(user, site))
        user.last_login = None
        self.assertTrue(api_auth.sign_in_expired(user, site))
        site.api_read_sign_in_max_age_days = None
        self.assertFalse(api_auth.sign_in_expired(user, site))

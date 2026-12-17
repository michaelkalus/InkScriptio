"""Encrypted webhook endpoints and delivery rows."""
from datetime import timedelta

from auditlog.models import LogEntry
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from core.automations import secretbox
from core.models import (
    Automation, AutomationStep, MediaFile, Transcription, WebhookDelivery, WebhookEndpoint,
)

URL = 'https://hook.eu2.make.com/abc123?token=zzz'


class SecretboxTests(TestCase):
    def test_roundtrip(self):
        self.assertEqual(secretbox.decrypt(secretbox.encrypt('https://x/y?z=1')), 'https://x/y?z=1')

    def test_token_differs_from_plain_and_between_calls(self):
        a, b = secretbox.encrypt('secret'), secretbox.encrypt('secret')
        self.assertNotIn('secret', a)
        self.assertNotEqual(a, b)

    def test_wrong_key_raises_secret_unavailable(self):
        token = secretbox.encrypt('secret')
        with override_settings(SECRET_KEY='other'):
            with self.assertRaises(secretbox.SecretUnavailable):
                secretbox.decrypt(token)

    def test_damaged_token_raises(self):
        with self.assertRaises(secretbox.SecretUnavailable):
            secretbox.decrypt('not-a-token')

    def test_placeholder_keys_refused(self):
        for key in ('django-insecure-dev-key-change-in-production', 'change-me-now',
                    'changeme', 'django-insecure-abc'):
            with override_settings(SECRET_KEY=key):
                with self.assertRaises(secretbox.SecretUnavailable):
                    secretbox.encrypt('x')


class EndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('wh', 'wh@example.com', 'pw')

    def test_create_for_stores_host_and_no_plain_url(self):
        ep, secret = WebhookEndpoint.create_for(self.user, 'Make', URL)
        self.assertEqual(ep.host, 'hook.eu2.make.com')
        self.assertNotIn('make.com/abc', ep.url_encrypted)
        self.assertNotIn(secret, ep.secret_encrypted)
        self.assertEqual(ep.get_url(), URL)
        self.assertEqual(ep.get_secret(), secret)
        self.assertGreaterEqual(len(secret), 40)

    def test_auditlog_entry_has_no_url_or_secret(self):
        ep, secret = WebhookEndpoint.create_for(self.user, 'Make', URL)
        entries = LogEntry.objects.filter(object_pk=str(ep.pk))
        self.assertTrue(entries.exists())
        for entry in entries:
            blob = str(entry.changes)
            self.assertNotIn('url_encrypted', blob)
            self.assertNotIn('secret_encrypted', blob)
            self.assertNotIn(ep.url_encrypted, blob)
            self.assertNotIn(secret, blob)
            self.assertNotIn('abc123', blob)


class DeliveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('wd', 'wd@example.com', 'pw')
        self.media = MediaFile.objects.create(
            owner=self.user, original_filename='a.wav', file_size=10, duration_seconds=5)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=self.media,
            status=Transcription.Status.COMPLETED, language='cs')

    def test_deleting_transcription_removes_deliveries(self):
        from django.utils import timezone
        d = WebhookDelivery.objects.create(
            owner=self.user, transcription=self.t,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        self.assertEqual(d.status, 'pending')
        self.assertEqual(d.tries, 0)
        self.t.delete()
        self.assertFalse(WebhookDelivery.objects.filter(pk=d.pk).exists())

    def test_readable_window_is_seven_days(self):
        self.assertEqual(WebhookDelivery.READ_WINDOW, timedelta(days=7))

    def test_deleting_endpoint_keeps_delivery(self):
        from django.utils import timezone
        ep, _ = WebhookEndpoint.create_for(self.user, 'Make', URL)
        d = WebhookDelivery.objects.create(
            owner=self.user, transcription=self.t, endpoint=ep,
            readable_until=timezone.now())
        ep.delete()
        d.refresh_from_db()
        self.assertIsNone(d.endpoint)


class InvalidReasonTests(TestCase):
    def test_missing_endpoint_reported(self):
        user = User.objects.create_user('ir', 'ir@example.com', 'pw')
        auto = Automation.objects.create(
            owner=user, name='a', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        ep, _ = WebhookEndpoint.create_for(user, 'Make', URL)
        step = AutomationStep.objects.create(
            automation=auto, order=1, action_type='send_webhook', webhook_endpoint=ep)
        ep.delete()
        step.refresh_from_db()
        self.assertIn('webhook endpoint', str(auto.get_invalid_reason()))

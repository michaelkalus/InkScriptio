"""Encrypted webhook endpoints and delivery rows."""
from datetime import timedelta

from auditlog.models import LogEntry
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from core.automations import secretbox
from core.models import (
    Automation, AutomationRun, AutomationStep, MediaFile, Transcription, WebhookDelivery, WebhookEndpoint,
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

    def test_non_string_input_is_secret_unavailable(self):
        for bad in (None, b'x', 123):
            with self.assertRaises(secretbox.SecretUnavailable):
                secretbox.decrypt(bad)
            with self.assertRaises(secretbox.SecretUnavailable):
                secretbox.encrypt(bad)

    def test_bytes_placeholder_key_does_not_raise_type_error(self):
        with override_settings(SECRET_KEY=b'changeme'):
            with self.assertRaises(secretbox.SecretUnavailable):
                secretbox.encrypt('x')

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


class EndpointAuditAndCascadeTests(TestCase):
    def test_rename_writes_clean_auditlog_entry(self):
        user = User.objects.create_user('rn', 'rn@example.com', 'pw')
        ep, secret = WebhookEndpoint.create_for(user, 'Make', URL)
        ep.name = 'Renamed'
        ep.save()
        entries = LogEntry.objects.filter(object_pk=str(ep.pk), action=LogEntry.Action.UPDATE)
        self.assertEqual(entries.count(), 1)
        blob = str(entries[0].changes)
        self.assertIn('name', blob)
        self.assertNotIn('url_encrypted', blob)
        self.assertNotIn('secret_encrypted', blob)
        self.assertNotIn(secret, blob)

    def test_deleting_owner_removes_endpoints_and_deliveries(self):
        from django.utils import timezone
        user = User.objects.create_user('ow', 'ow@example.com', 'pw')
        media = MediaFile.objects.create(
            owner=user, original_filename='a.wav', file_size=10, duration_seconds=5)
        t = Transcription.objects.create(
            owner=user, media_file=media, status=Transcription.Status.COMPLETED, language='cs')
        ep, _ = WebhookEndpoint.create_for(user, 'Make', URL)
        WebhookDelivery.objects.create(
            owner=user, transcription=t, endpoint=ep, readable_until=timezone.now())
        user.delete()
        self.assertFalse(WebhookEndpoint.objects.exists())
        self.assertFalse(WebhookDelivery.objects.exists())

    def test_deleting_run_nulls_delivery_run(self):
        from django.utils import timezone
        user = User.objects.create_user('rr', 'rr@example.com', 'pw')
        media = MediaFile.objects.create(
            owner=user, original_filename='a.wav', file_size=10, duration_seconds=5)
        t = Transcription.objects.create(
            owner=user, media_file=media, status=Transcription.Status.COMPLETED, language='cs')
        auto = Automation.objects.create(
            owner=user, name='a', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        run = AutomationRun.objects.create(automation=auto, transcription=t)
        d = WebhookDelivery.objects.create(
            owner=user, transcription=t, run=run, readable_until=timezone.now())
        run.delete()
        d.refresh_from_db()
        self.assertIsNone(d.run)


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
        self.assertIsNone(step.webhook_endpoint_id)
        self.assertIn('webhook endpoint', str(auto.get_invalid_reason()))

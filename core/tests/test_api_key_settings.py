from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from accounts.models import ApiKey, AuditEvent


class ApiKeySettingsUITest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('uiuser', 'ui@example.com', 'pw')
        self.client.login(username='uiuser', password='pw')

    def test_create_key_shows_plaintext_once(self):
        response = self.client.post(
            reverse('core:api_key_create'), {'name': 'AI Noter'}, follow=True)
        self.assertEqual(response.status_code, 200)
        key = ApiKey.objects.get(owner=self.user)
        self.assertEqual(key.name, 'AI Noter')
        # plaintext shown on the settings page after redirect
        content = response.content.decode()
        self.assertIn('ink_', content)
        # ... but only once: reload does not show it again
        response2 = self.client.get(reverse('core:settings_api_keys'))
        # prefix in the table is fine; full key (longer than prefix) must be gone
        self.assertEqual(response2.content.decode().count(key.key_prefix), 1)

    def test_create_requires_name(self):
        self.client.post(reverse('core:api_key_create'), {'name': ''})
        self.assertEqual(ApiKey.objects.count(), 0)

    def test_create_logs_audit_without_plaintext(self):
        self.client.post(reverse('core:api_key_create'), {'name': 'k'})
        event = AuditEvent.objects.get(
            event_type=AuditEvent.EventType.API_KEY_CREATED)
        key = ApiKey.objects.get(owner=self.user)
        self.assertNotIn('ink_', str(event.details).replace(key.key_prefix, ''))

    def test_revoke_deactivates(self):
        key, _ = ApiKey.create_key(self.user, 'k')
        self.client.post(reverse('core:api_key_revoke', args=[key.pk]))
        key.refresh_from_db()
        self.assertFalse(key.is_active)
        self.assertTrue(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.API_KEY_REVOKED).exists())

    def test_revoke_owner_isolation(self):
        other = User.objects.create_user('other', 'o@example.com', 'pw')
        key, _ = ApiKey.create_key(other, 'k')
        response = self.client.post(reverse('core:api_key_revoke', args=[key.pk]))
        self.assertEqual(response.status_code, 404)
        key.refresh_from_db()
        self.assertTrue(key.is_active)

    def test_settings_page_lists_keys(self):
        key, _ = ApiKey.create_key(self.user, 'My Device')
        response = self.client.get(reverse('core:settings_api_keys'))
        content = response.content.decode()
        self.assertIn('My Device', content)
        self.assertIn(key.key_prefix, content)

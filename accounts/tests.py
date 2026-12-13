import hashlib
import json
import re

from django.contrib.auth.models import User
from django.http import JsonResponse
from django.test import TestCase, RequestFactory, override_settings
from django.utils import timezone
from datetime import timedelta

from accounts.models import ApiKey, AuditEvent
from accounts.api_auth import api_key_required


@api_key_required
def _dummy_view(request):
    return JsonResponse({'ok': True, 'user': request.user.username})


class ApiKeyModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('apiuser', 'api@example.com', 'pw')

    def test_create_key_returns_instance_and_plaintext(self):
        key, plaintext = ApiKey.create_key(self.user, 'AI Noter')
        self.assertTrue(plaintext.startswith('ink_'))
        self.assertGreater(len(plaintext), 30)
        self.assertEqual(key.owner, self.user)
        self.assertEqual(key.name, 'AI Noter')
        self.assertTrue(key.is_active)
        self.assertIsNone(key.last_used_at)

    def test_plaintext_is_never_stored(self):
        key, plaintext = ApiKey.create_key(self.user, 'k')
        self.assertNotEqual(key.key_hash, plaintext)
        self.assertNotIn(plaintext, key.key_hash)
        self.assertEqual(key.key_hash, hashlib.sha256(plaintext.encode()).hexdigest())
        self.assertEqual(key.key_prefix, plaintext[:12])

    def test_hash_lookup_finds_key(self):
        key, plaintext = ApiKey.create_key(self.user, 'k')
        found = ApiKey.objects.get(key_hash=ApiKey.hash_key(plaintext))
        self.assertEqual(found.pk, key.pk)

    def test_keys_are_unique(self):
        _, p1 = ApiKey.create_key(self.user, 'a')
        _, p2 = ApiKey.create_key(self.user, 'b')
        self.assertNotEqual(p1, p2)

    def test_new_audit_event_types_exist(self):
        self.assertEqual(AuditEvent.EventType.API_KEY_CREATED, 'api_key_created')
        self.assertEqual(AuditEvent.EventType.API_KEY_REVOKED, 'api_key_revoked')
        self.assertEqual(AuditEvent.EventType.API_UPLOAD, 'api_upload')
        self.assertEqual(AuditEvent.EventType.API_AUTH_FAILED, 'api_auth_failed')


class ApiKeyRequiredDecoratorTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user('apiuser2', 'api2@example.com', 'pw')
        self.key, self.plaintext = ApiKey.create_key(self.user, 'test')

    def _get(self, auth_header=None):
        kwargs = {}
        if auth_header is not None:
            kwargs['HTTP_AUTHORIZATION'] = auth_header
        return self.factory.get('/api/device/ping', **kwargs)

    def test_valid_key_calls_view_and_sets_user(self):
        response = _dummy_view(self._get(f'Bearer {self.plaintext}'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('apiuser2', response.content.decode())

    def test_missing_header_401(self):
        response = _dummy_view(self._get())
        self.assertEqual(response.status_code, 401)
        self.assertIn('error', json.loads(response.content))

    def test_malformed_header_401(self):
        for bad in ['Bearer', 'Basic abc', f'Bearer {self.plaintext} extra',
                    'Bearer ' + 'x' * 200, 'Bearer wrongprefix_abc123']:
            response = _dummy_view(self._get(bad))
            self.assertEqual(response.status_code, 401, msg=bad)

    def test_unknown_key_401_and_audit(self):
        response = _dummy_view(self._get('Bearer ink_' + 'a' * 40))
        self.assertEqual(response.status_code, 401)
        event = AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.API_AUTH_FAILED).first()
        self.assertIsNotNone(event)
        # token must never appear in audit details
        self.assertNotIn('a' * 40, str(event.details))

    def test_revoked_key_401(self):
        self.key.is_active = False
        self.key.save()
        response = _dummy_view(self._get(f'Bearer {self.plaintext}'))
        self.assertEqual(response.status_code, 401)

    def test_inactive_owner_401(self):
        self.user.is_active = False
        self.user.save()
        response = _dummy_view(self._get(f'Bearer {self.plaintext}'))
        self.assertEqual(response.status_code, 401)

    def test_last_used_at_set_on_first_use(self):
        self.assertIsNone(self.key.last_used_at)
        _dummy_view(self._get(f'Bearer {self.plaintext}'))
        self.key.refresh_from_db()
        self.assertIsNotNone(self.key.last_used_at)

    def test_last_used_at_throttled_within_60s(self):
        _dummy_view(self._get(f'Bearer {self.plaintext}'))
        self.key.refresh_from_db()
        first = self.key.last_used_at
        _dummy_view(self._get(f'Bearer {self.plaintext}'))
        self.key.refresh_from_db()
        self.assertEqual(self.key.last_used_at, first)

    def test_last_used_at_updates_after_60s(self):
        old = timezone.now() - timedelta(seconds=120)
        ApiKey.objects.filter(pk=self.key.pk).update(last_used_at=old)
        _dummy_view(self._get(f'Bearer {self.plaintext}'))
        self.key.refresh_from_db()
        self.assertGreater(self.key.last_used_at, old)


class ApiKeyAdminTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('adm', 'adm@example.com', 'pw')
        self.client.login(username='adm', password='pw')

    def test_admin_create_generates_key_and_flashes_once(self):
        response = self.client.post(
            '/en/admin/accounts/apikey/add/',
            {'owner': self.admin.pk, 'name': 'admin-made', 'scopes': ['upload'], 'is_active': 'on'},
            follow=True)
        self.assertEqual(response.status_code, 200)
        key = ApiKey.objects.get(name='admin-made')
        self.assertTrue(key.key_hash)
        self.assertTrue(key.key_prefix.startswith('ink_'))

        # Extract the full plaintext token from the response content
        content = response.content.decode()
        match = re.search(r'ink_[A-Za-z0-9_-]{30,}', content)
        self.assertIsNotNone(match, "Full plaintext token not found in response")
        plaintext = match.group(0)

        # Assert token is longer than prefix
        self.assertGreater(len(plaintext), len(key.key_prefix))

        # Assert token matches the stored key_hash
        self.assertEqual(hashlib.sha256(plaintext.encode()).hexdigest(), key.key_hash)

        # Second load: plaintext is gone, but prefix still appears
        response2 = self.client.get('/en/admin/accounts/apikey/')
        content2 = response2.content.decode()
        self.assertNotIn(plaintext, content2, "Plaintext token should not appear on second load")
        self.assertIn(key.key_prefix, content2, "Prefix should still appear in changelist")


class ClientIpSpoofingTest(TestCase):
    """Rightmost X-Forwarded-For entry wins — leftmost is client-spoofable."""

    def test_get_client_ip_uses_rightmost_xff(self):
        from django.test import RequestFactory
        from core.utils import get_client_ip
        request = RequestFactory().get(
            '/', HTTP_X_FORWARDED_FOR='6.6.6.6, 192.168.2.50')
        self.assertEqual(get_client_ip(request), '192.168.2.50')

    def test_get_client_ip_falls_back_to_remote_addr(self):
        from django.test import RequestFactory
        from core.utils import get_client_ip
        request = RequestFactory().get('/')
        self.assertEqual(get_client_ip(request), '127.0.0.1')

    def test_audit_event_logs_rightmost_xff(self):
        from django.test import RequestFactory
        request = RequestFactory().get(
            '/', HTTP_X_FORWARDED_FOR='6.6.6.6, 192.168.2.50')
        event = AuditEvent.log(
            AuditEvent.EventType.LOGIN_FAILED, request=request, username='x')
        self.assertEqual(event.ip_address, '192.168.2.50')

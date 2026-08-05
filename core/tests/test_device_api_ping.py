from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from accounts.models import ApiKey


class DeviceApiPingTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('pinguser', 'ping@example.com', 'pw')
        self.key, self.plaintext = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.plaintext}'}

    def test_ping_ok(self):
        response = self.client.get('/api/device/ping', **self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'ok')

    def test_ping_without_token_401_json(self):
        response = self.client.get('/api/device/ping')
        self.assertEqual(response.status_code, 401)
        self.assertIn('error', response.json())

    def test_ping_no_language_redirect(self):
        """API paths must be outside i18n_patterns — no /en/ redirect."""
        response = self.client.get('/api/device/ping', **self.auth)
        self.assertNotEqual(response.status_code, 302)

    def test_ping_wrong_method_405_json(self):
        response = self.client.post('/api/device/ping', **self.auth)
        self.assertEqual(response.status_code, 405)
        self.assertIn('error', response.json())

    def test_ping_rate_limit_429_json(self):
        self.client.raise_request_exception = False
        response = None
        for _ in range(31):
            response = self.client.get('/api/device/ping', **self.auth)
        self.assertEqual(response.status_code, 429)
        self.assertIn('error', response.json())

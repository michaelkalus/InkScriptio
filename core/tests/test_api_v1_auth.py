from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from accounts.models import ApiKey
from core.models import SiteSettings
from core.tests.ratelimit_clock import frozen_ratelimit_clock

User = get_user_model()


class ApiV1AuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('u', password='x')
        self.set_last_login(days_ago=1)
        self.read_key = ApiKey.create_key(self.user, 'r', scopes=['read'])[1]
        self.upload_key = ApiKey.create_key(self.user, 'w', scopes=['upload'])[1]
        self.set_enabled(True)

    def set_enabled(self, value):
        site = SiteSettings.get()
        site.api_enabled = value
        site.save()

    def set_last_login(self, days_ago):
        self.user.last_login = (
            None if days_ago is None else timezone.now() - timedelta(days=days_ago))
        self.user.save(update_fields=['last_login'])

    def set_max_age(self, days):
        site = SiteSettings.get()
        site.api_read_sign_in_max_age_days = days
        site.save()

    def test_stale_sign_in_blocks_read(self):
        self.set_last_login(days_ago=31)
        resp = self.get('/api/v1/transcriptions', self.read_key)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'sign in again'})
        resp = self.client.post('/api/v1/search', data='{"q": "x"}',
                                content_type='application/json',
                                HTTP_AUTHORIZATION=f'Bearer {self.read_key}')
        self.assertEqual(resp.json(), {'error': 'sign in again'})

    def test_never_signed_in_blocks_read(self):
        self.set_last_login(days_ago=None)
        resp = self.get('/api/v1/transcriptions', self.read_key)
        self.assertEqual(resp.json(), {'error': 'sign in again'})

    def test_recent_sign_in_allows_read(self):
        self.set_last_login(days_ago=29)
        self.assertEqual(self.get('/api/v1/transcriptions', self.read_key).status_code, 200)

    def test_sign_in_age_follows_site_setting(self):
        self.set_last_login(days_ago=10)
        self.set_max_age(7)
        self.assertEqual(self.get('/api/v1/transcriptions', self.read_key).status_code, 403)
        self.set_max_age(None)
        self.set_last_login(days_ago=None)
        self.assertEqual(self.get('/api/v1/transcriptions', self.read_key).status_code, 200)

    def test_stale_sign_in_does_not_block_upload_scope_or_me(self):
        self.set_last_login(days_ago=400)
        resp = self.get('/api/v1/me', self.read_key)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['read_blocked_by_sign_in_age'])
        self.assertEqual(self.get('/api/v1/jobs/00000000-0000-0000-0000-000000000000',
                                  self.upload_key).status_code, 404)

    def test_web_sign_in_unlocks_read(self):
        self.set_last_login(days_ago=60)
        self.assertEqual(self.get('/api/v1/transcriptions', self.read_key).status_code, 403)
        self.client.login(username='u', password='x')
        self.client.logout()
        self.assertEqual(self.get('/api/v1/transcriptions', self.read_key).status_code, 200)

    def get(self, path, key=None):
        kwargs = {'HTTP_AUTHORIZATION': f'Bearer {key}'} if key else {}
        return self.client.get(path, **kwargs)

    def test_disabled_api_returns_403_before_auth(self):
        self.set_enabled(False)
        resp = self.get('/api/v1/me')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'api disabled'})

    def test_missing_header_is_401_when_enabled(self):
        self.assertEqual(self.get('/api/v1/me').status_code, 401)

    def test_wrong_method_is_405(self):
        resp = self.client.post('/api/v1/me')
        self.assertEqual(resp.status_code, 405)
        self.assertEqual(resp.json(), {'error': 'method not allowed'})

    def test_me_needs_no_scope(self):
        self.assertEqual(self.get('/api/v1/me', self.upload_key).status_code, 200)

    def test_missing_scope(self):
        resp = self.get('/api/v1/transcriptions', self.upload_key)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(),
                         {'error': 'insufficient scope', 'required': 'read'})

    def test_read_key_allowed(self):
        self.assertEqual(self.get('/api/v1/transcriptions', self.read_key).status_code, 200)

    def test_secure_mode_blocks_read(self):
        profile = self.user.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        resp = self.get('/api/v1/transcriptions', self.read_key)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'secure mode'})

    def test_site_secure_mode_blocks_read_but_not_superuser(self):
        site = SiteSettings.get()
        site.secure_mode_summarization = True
        site.save()
        self.assertEqual(
            self.get('/api/v1/transcriptions', self.read_key).status_code, 403)
        admin = User.objects.create_superuser('a', 'a@example.com', 'x')
        admin.last_login = timezone.now()
        admin.save(update_fields=['last_login'])
        admin_key = ApiKey.create_key(admin, 'r', scopes=['read'])[1]
        self.assertEqual(
            self.get('/api/v1/transcriptions', admin_key).status_code, 200)

    def test_secure_mode_does_not_block_me(self):
        profile = self.user.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        self.assertEqual(self.get('/api/v1/me', self.read_key).status_code, 200)

    @frozen_ratelimit_clock()
    def test_rate_limited_is_json_with_retry_after(self):
        for _ in range(30):
            self.assertEqual(self.get('/api/v1/me', self.read_key).status_code, 200)
        resp = self.get('/api/v1/me', self.read_key)
        self.assertEqual(resp.status_code, 429)
        self.assertEqual(resp.json(), {'error': 'rate limited'})
        self.assertEqual(resp['Retry-After'], '60')

    def test_disabled_api_returns_403_even_with_valid_key(self):
        self.set_enabled(False)
        resp = self.get('/api/v1/me', self.read_key)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'api disabled'})

    @frozen_ratelimit_clock()
    def test_failed_auth_ip_limit_is_json_with_retry_after(self):
        bad = 'ink_' + 'x' * 40
        for _ in range(30):
            self.assertEqual(self.get('/api/v1/me', bad).status_code, 401)
        resp = self.get('/api/v1/me', bad)
        self.assertEqual(resp.status_code, 429)
        self.assertEqual(resp.json(), {'error': 'rate limited'})
        self.assertEqual(resp['Retry-After'], '60')


class ApiV1CsrfAndMethodTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('csrf', password='x')
        self.read_key = ApiKey.create_key(self.user, 'r', scopes=['read'])[1]
        self.upload_key = ApiKey.create_key(self.user, 'w', scopes=['upload'])[1]
        SiteSettings.objects.update_or_create(pk=1, defaults={'api_enabled': True})

    def test_post_endpoints_are_csrf_exempt(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)  # a session cookie must not turn CSRF on either
        resp = client.post('/api/v1/search', '{"q": "anything"}', content_type='application/json',
                           HTTP_AUTHORIZATION=f'Bearer {self.read_key}')
        self.assertEqual(resp.status_code, 200)
        resp = client.post('/api/v1/recordings', {},
                           HTTP_AUTHORIZATION=f'Bearer {self.upload_key}')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {'error': 'missing audio part'})

    def test_405_has_allow_header(self):
        cases = [
            ('post', '/api/v1/me', 'GET'),
            ('get', '/api/v1/recordings', 'POST'),
            ('get', '/api/v1/search', 'POST'),
            ('delete', '/api/v1/transcriptions', 'GET'),
        ]
        for method, path, allow in cases:
            with self.subTest(path=path):
                resp = getattr(self.client, method)(path)
                self.assertEqual(resp.status_code, 405)
                self.assertEqual(resp['Allow'], allow)
                self.assertEqual(resp.json(), {'error': 'method not allowed'})

    def test_has_scope_requires_list(self):
        key = ApiKey.create_key(self.user, 'odd')[0]
        for value in ('read', 'readupload', {'read': True}, None, ('read',)):
            with self.subTest(scopes=value):
                key.scopes = value
                self.assertFalse(key.has_scope('read'))
        key.scopes = ['read']
        self.assertTrue(key.has_scope('read'))

from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from accounts.models import ApiKey
from core.models import SiteSettings

User = get_user_model()


class ApiV1MeTests(TestCase):
    def setUp(self):
        cache.clear()
        site = SiteSettings.get()
        site.api_enabled = True
        site.save()
        self.user = User.objects.create_user(
            'jdoe', 'j@example.com', 'x', first_name='Jane', last_name='Doe')
        self.key, self.plain = ApiKey.create_key(
            self.user, 'Claude', scopes=['read', 'upload'])

    def get(self):
        return self.client.get(
            '/api/v1/me', HTTP_AUTHORIZATION=f'Bearer {self.plain}')

    def test_shape(self):
        resp = self.get()
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['user'], {'username': 'jdoe', 'name': 'Jane Doe'})
        self.assertEqual(data['key'], {
            'name': 'Claude', 'prefix': self.key.key_prefix,
            'scopes': ['read', 'upload']})
        self.assertIsInstance(data['sharing_enabled'], bool)
        self.assertIs(data['read_blocked_by_secure_mode'], False)
        # create_user leaves last_login empty: reads wait for a web sign-in.
        self.assertIs(data['read_blocked_by_sign_in_age'], True)
        self.assertNotIn('j@example.com', resp.content.decode())

    def test_name_falls_back_to_username(self):
        self.user.first_name = self.user.last_name = ''
        self.user.save()
        self.assertEqual(self.get().json()['user']['name'], 'jdoe')

    def test_secure_mode_flag(self):
        with mock.patch(
                'core.models.UserProfile.is_summarization_secure',
                new_callable=mock.PropertyMock, return_value=True):
            self.assertIs(self.get().json()['read_blocked_by_secure_mode'], True)

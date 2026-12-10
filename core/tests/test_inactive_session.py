"""A deactivated account must lose its running session, whatever backend signed it in."""

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from accounts.models import ApiKey
from accounts.oidc import InkscriptioOIDCBackend


class InactiveSessionTest(TestCase):
    def _signed_in_then_deactivated(self, backend):
        name = 'leaver-' + backend.rsplit('.', 1)[-1].lower()
        user = User.objects.create_user(name, f'{name}@example.com', 'pw-leaver-123')
        self.client.force_login(user, backend=backend)
        self.assertEqual(self.client.get(reverse('core:transcription_list')).status_code, 200)
        user.is_active = False
        user.save(update_fields=['is_active'])
        return user

    def test_every_backend_drops_the_session(self):
        for backend in settings.AUTHENTICATION_BACKENDS:
            with self.subTest(backend=backend):
                user = self._signed_in_then_deactivated(backend)
                response = self.client.get(reverse('core:transcription_list'))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse('accounts:login'), response['Location'])
                self.client.post(reverse('core:api_key_create'), {'name': 'after offboarding'})
                self.assertFalse(ApiKey.objects.filter(owner=user).exists())
                self.client.logout()

    def test_oidc_backend_get_user(self):
        user = User.objects.create_user('sso', 'sso@example.com')
        backend = InkscriptioOIDCBackend()
        self.assertEqual(backend.get_user(user.pk), user)
        user.is_active = False
        user.save(update_fields=['is_active'])
        self.assertIsNone(backend.get_user(user.pk))
        self.assertIsNone(backend.get_user(user.pk + 1000))

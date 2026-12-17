from django.contrib.auth import aauthenticate
from django.contrib.auth.models import User
from django.core.signing import TimestampSigner
from django.test import TestCase
from django.urls import reverse

from accounts.models import AuditEvent, UserIdentity


def link(user, subject='s1'):
    return UserIdentity.objects.create(user=user, issuer='https://idp', subject=subject)


class PasswordBackendTest(TestCase):
    def setUp(self):
        self.local = User.objects.create_user('local', 'l@example.com', 'pw')
        self.linked = User.objects.create_user('linked', 'k@example.com', 'pw')
        link(self.linked)
        self.boss = User.objects.create_superuser('boss', 'b@example.com', 'pw')
        link(self.boss, 's2')

    def _failed(self):
        return AuditEvent.objects.filter(event_type=AuditEvent.EventType.LOGIN_FAILED)

    def test_local_account_signs_in_with_password(self):
        self.assertTrue(self.client.login(username='local', password='pw'))

    def test_linked_account_cannot_sign_in_with_password(self):
        resp = self.client.post(reverse('accounts:login'), {'username': 'linked', 'password': 'pw'})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertNotContains(resp, 'SSO')
        self.assertContains(resp, 'Invalid username or password.')
        event = self._failed().get()
        self.assertEqual(event.details['reason'], 'sso_account')
        self.assertEqual(event.details['user_id'], self.linked.pk)

    def test_linked_superuser_cannot_sign_in_to_admin(self):
        self.client.post(reverse('admin:login'), {'username': 'boss', 'password': 'pw'})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self._failed().filter(details__reason='sso_account').count(), 1)

    async def test_async_authenticate_also_refuses(self):
        self.assertIsNone(await aauthenticate(username='linked', password='pw'))
        self.assertIsNotNone(await aauthenticate(username='local', password='pw'))
        self.assertEqual(await self._failed().filter(details__reason='sso_account').acount(), 1)

    def test_demo_link_login_survives_the_redirect(self):
        from core.models import SiteSettings
        site = SiteSettings.get()
        site.demo_user = self.local
        site.demo_link_nonce = 'nonce1'
        site.save()
        token = TimestampSigner(salt='demo-login').sign(f'{self.local.pk}:7:nonce1')
        resp = self.client.get(reverse('demo_login', args=[token]))
        self.assertEqual(resp.status_code, 302)
        page = self.client.get(reverse('core:dashboard'))
        self.assertEqual(page.status_code, 200)

    def test_wrong_password_on_linked_account_writes_no_sso_reason(self):
        self.client.post(reverse('accounts:login'), {'username': 'linked', 'password': 'bad'})
        event = self._failed().get()
        self.assertNotIn('reason', event.details or {})

    def test_deleting_identity_allows_password_again(self):
        self.assertFalse(self.client.login(username='linked', password='pw'))
        self.linked.identities.all().delete()
        self.assertTrue(self.client.login(username='linked', password='pw'))

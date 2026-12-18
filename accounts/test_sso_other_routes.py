"""Other ways into an account linked to SSO: demo link, own admin password page,
password reset, and the session surviving the removal of a leftover password."""

from unittest import mock

from django.conf import settings as dj_settings
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.backends.db import SessionStore
from django.core import mail
from django.core.signing import TimestampSigner
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from accounts.models import AuditEvent, UserIdentity
from accounts.oidc import InkscriptioOIDCBackend
from core.models import SiteSettings

ISSUER = 'https://idp.example/tenant/v2.0'
OIDC = 'accounts.oidc.InkscriptioOIDCBackend'
SSO_MESSAGE = 'This account signs in through SSO; a password cannot be set.'


def link(user, sub='sub-x'):
    return UserIdentity.objects.create(user=user, issuer=ISSUER, subject=sub)


class DemoLinkTest(TestCase):
    def test_link_issued_while_local_is_refused_once_the_user_is_linked(self):
        user = User.objects.create_user('demo', 'demo@example.com', 'pw-demo-1234')
        site = SiteSettings.get()
        site.demo_user = user
        site.demo_link_nonce = 'nonce1'
        site.save()
        token = TimestampSigner(salt='demo-login').sign(f'{user.pk}:7:nonce1')
        link(user)
        resp = self.client.get(reverse('demo_login', args=[token]))
        self.assertEqual(resp.status_code, 403)
        self.assertNotIn(SESSION_KEY, self.client.session)
        rows = AuditEvent.objects.filter(event_type=AuditEvent.EventType.DEMO_LOGIN_FAILED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().details['reason'], 'sso_account')


class OwnPasswordPageTest(TestCase):
    def setUp(self):
        self.linked = User.objects.create_user('linked', 'l@example.com', 'pw-linked-1234', is_staff=True)
        link(self.linked)
        self.local = User.objects.create_user('local', 'o@example.com', 'pw-local-1234', is_staff=True)

    def _post(self):
        return self.client.post(reverse('admin:password_change'), {
            'old_password': 'pw-linked-1234', 'new_password1': 'N3w-pass-word', 'new_password2': 'N3w-pass-word',
        })

    def test_linked_staff_user_is_refused_and_hash_unchanged(self):
        self.client.force_login(self.linked, backend=OIDC)
        before = User.objects.get(pk=self.linked.pk).password
        for resp in (self._post(), self.client.get(reverse('admin:password_change'))):
            self.assertRedirects(resp, reverse('admin:index'), fetch_redirect_response=False)
        msgs = [str(m) for m in resp.wsgi_request._messages]
        self.assertIn(SSO_MESSAGE, msgs)
        self.assertEqual(User.objects.get(pk=self.linked.pk).password, before)

    def test_local_staff_user_still_changes_password(self):
        self.client.force_login(self.local)
        self.assertEqual(self.client.get(reverse('admin:password_change')).status_code, 200)
        resp = self.client.post(reverse('admin:password_change'), {
            'old_password': 'pw-local-1234', 'new_password1': 'N3w-pass-word', 'new_password2': 'N3w-pass-word',
        })
        self.assertRedirects(resp, reverse('admin:password_change_done'), fetch_redirect_response=False)
        self.assertTrue(User.objects.get(pk=self.local.pk).check_password('N3w-pass-word'))
        self.assertEqual(self.client.get(reverse('admin:password_change_done')).status_code, 200)


@override_settings(EMAIL_HOST='smtp.example.com')
class ResetFlowTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.email_notifications_enabled = True
        site.save()
        self.linked = User.objects.create_user('linked', 'l@example.com', 'pw-linked-1234')
        link(self.linked)
        self.local = User.objects.create_user('local', 'o@example.com', 'pw-local-1234')

    def _url(self, user, token=None):
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        return reverse('accounts:password_reset_confirm', args=[uid, token or default_token_generator.make_token(user)])

    def test_confirm_with_old_token_does_not_set_a_password_for_a_linked_account(self):
        url = self._url(self.linked)
        before = User.objects.get(pk=self.linked.pk).password
        resp = self.client.get(url, follow=True)
        self.assertFalse(resp.context.get('validlink'))
        resp = self.client.post(resp.request['PATH_INFO'], {'new_password1': 'N3w-pass-word', 'new_password2': 'N3w-pass-word'})
        self.assertEqual(User.objects.get(pk=self.linked.pk).password, before)
        self.assertFalse(User.objects.get(pk=self.linked.pk).check_password('N3w-pass-word'))

    def test_confirm_still_works_for_a_local_account(self):
        resp = self.client.get(self._url(self.local), follow=True)
        self.assertTrue(resp.context.get('validlink'))
        self.client.post(resp.request['PATH_INFO'], {'new_password1': 'N3w-pass-word', 'new_password2': 'N3w-pass-word'})
        self.assertTrue(User.objects.get(pk=self.local.pk).check_password('N3w-pass-word'))

    def test_no_reset_or_welcome_link_mailed_to_a_linked_account(self):
        from core.notifications import send_notification_email
        for kind in ('password_reset', 'welcome'):
            send_notification_email(kind, self.linked.pk)
        for m in mail.outbox:
            body = m.body + ''.join(str(a[0]) for a in m.alternatives)
            self.assertNotIn('/accounts/reset/', body)

    def test_reset_mail_still_goes_to_a_local_account(self):
        from core.notifications import send_notification_email
        send_notification_email('password_reset', self.local.pk)
        self.assertEqual(len(mail.outbox), 1)


class SessionSurvivesPasswordWipeTest(TestCase):
    def test_session_stays_valid_when_refresh_removes_a_leftover_password(self):
        site = SiteSettings.get()
        site.sso_enabled = True
        site.sso_allowed_group_ids = []
        site.save()
        user = User.objects.create_user('anna', 'anna@example.com', 'pw-anna-1234')
        link(user, 'sub-1')
        self.client.force_login(user, backend=OIDC)
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)
        self.assertTrue(User.objects.get(pk=user.pk).has_usable_password())

        request = RequestFactory().get('/oidc/callback/')
        request.session = SessionStore(self.client.session.session_key)
        from django.contrib.auth import get_user
        request.user = get_user(request)
        self.assertEqual(request.user, user)

        backend = InkscriptioOIDCBackend()
        backend.request = request
        claims = {'iss': ISSUER, 'sub': 'sub-1', 'tid': 't1', 'email': 'anna@example.com'}
        with mock.patch.object(InkscriptioOIDCBackend, 'get_userinfo', return_value=claims):
            backend.get_or_create_user('access', 'id', {})
        request.session.save()
        self.client.cookies[dj_settings.SESSION_COOKIE_NAME] = request.session.session_key

        self.assertFalse(User.objects.get(pk=user.pk).has_usable_password())
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)

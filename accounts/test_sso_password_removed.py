"""Linking an account to SSO removes its password; the admin cannot set one."""

from unittest import mock

from django.contrib.auth.models import Permission, User
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import UserIdentity
from accounts.oidc import InkscriptioOIDCBackend
from core.models import SiteSettings

ISSUER = 'https://idp.example/tenant/v2.0'
BACKEND = 'accounts.backends.PasswordBackend'


def claims(sub='sub-1', email='anna@example.com'):
    return {'iss': ISSUER, 'sub': sub, 'tid': 't1', 'email': email}


def sign_in(user_claims):
    backend = InkscriptioOIDCBackend()
    with mock.patch.object(InkscriptioOIDCBackend, 'get_userinfo', return_value=user_claims):
        return backend.get_or_create_user('access', 'id', {})


class SsoPasswordRemovedTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.sso_enabled = True
        site.sso_auto_create_users = True
        site.sso_allowed_group_ids = []
        site.email_notifications_enabled = False
        site.save()
        self.admin = User.objects.create_superuser('root', 'root@example.com', 'pw-root-1234')
        self.linked = User.objects.create_user('linked', 'linked@example.com', 'pw-linked-1234')
        UserIdentity.objects.create(user=self.linked, issuer=ISSUER, subject='linked-sub')
        self.local = User.objects.create_user('local', 'local@example.com', 'pw-local-1234')

    def _password_url(self, user):
        return reverse('admin:auth_user_password_change', args=[user.pk])

    def _post_password(self, user, password='N3w-pass-word'):
        return self.client.post(self._password_url(user), {'password1': password, 'password2': password})

    def test_linking_makes_password_unusable(self):
        user = User.objects.create_user('anna', 'anna@example.com', 'pw-anna-1234')
        user.profile.sso_link_allowed = True
        user.profile.save(update_fields=['sso_link_allowed'])
        self.assertTrue(user.has_usable_password())
        self.assertEqual(sign_in(claims()).pk, user.pk)
        user.refresh_from_db()
        user.profile.refresh_from_db()
        self.assertFalse(user.has_usable_password())
        self.assertTrue(user.profile.is_sso_user)

    def test_next_sso_login_wipes_a_leftover_usable_password(self):
        # Account linked before this change keeps its old hash.
        user = User.objects.create_user('anna', 'anna@example.com', 'pw-anna-1234')
        UserIdentity.objects.create(user=user, issuer=ISSUER, subject='sub-1')
        self.assertTrue(user.has_usable_password())
        sign_in(claims())
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())

    def test_admin_password_change_refused_for_linked_account(self):
        self.client.force_login(self.admin, backend=BACKEND)
        resp = self._post_password(self.linked)
        self.assertRedirects(resp, reverse('admin:auth_user_change', args=[self.linked.pk]),
                             fetch_redirect_response=False)
        self.linked.refresh_from_db()
        self.assertTrue(self.linked.has_usable_password())  # untouched, still the old hash
        self.assertFalse(self.linked.check_password('N3w-pass-word'))

    def test_admin_password_change_refused_for_linked_account_without_hash(self):
        self.linked.set_unusable_password()
        self.linked.save()
        self.client.force_login(self.admin, backend=BACKEND)
        self._post_password(self.linked)
        self.linked.refresh_from_db()
        self.assertFalse(self.linked.has_usable_password())

    def test_admin_password_change_still_works_for_local_account(self):
        self.client.force_login(self.admin, backend=BACKEND)
        self._post_password(self.local)
        self.local.refresh_from_db()
        self.assertTrue(self.local.check_password('N3w-pass-word'))

    def test_password_change_is_403_for_staff_without_change_permission(self):
        staff = User.objects.create_user('staff', 'staff@example.com', 'pw-staff-1234', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_user'))
        self.client.force_login(staff, backend=BACKEND)
        for target in (self.linked, self.local):
            self.assertEqual(self.client.get(self._password_url(target)).status_code, 403)
            self.assertEqual(self._post_password(target).status_code, 403)
        self.local.refresh_from_db()
        self.assertFalse(self.local.check_password('N3w-pass-word'))

    def test_reset_button_hidden_and_reset_action_refused_for_linked_account(self):
        self.client.force_login(self.admin, backend=BACKEND)
        self.assertTrue(self.linked.has_usable_password())  # old hash still stored
        change = reverse('admin:auth_user_change', args=[self.linked.pk])
        reset_url = reverse('admin:auth_user_send_password_reset', args=[self.linked.pk])
        self.assertNotContains(self.client.get(change), reset_url)
        with mock.patch('core.notifications.send_notification_email.delay') as delay:
            resp = self.client.get(reset_url)
        self.assertRedirects(resp, change, fetch_redirect_response=False)
        delay.assert_not_called()
        # A local account still shows the button.
        local_change = reverse('admin:auth_user_change', args=[self.local.pk])
        self.assertContains(self.client.get(local_change),
                            reverse('admin:auth_user_send_password_reset', args=[self.local.pk]))

    def test_recovery_unlink_then_admin_sets_password_then_password_login_works(self):
        self.linked.set_unusable_password()
        self.linked.save()
        self.assertFalse(self.client.login(username='linked', password='N3w-pass-word'))
        self.linked.identities.all().delete()
        self.client.force_login(self.admin, backend=BACKEND)
        self._post_password(self.linked)
        self.client.logout()
        self.assertTrue(self.client.login(username='linked', password='N3w-pass-word'))

"""SSO accounts are bound to the provider's issuer + subject, not to the email address."""

from unittest import mock

from django.contrib.auth.models import User
from django.core.exceptions import SuspiciousOperation
from django.test import TestCase, override_settings

from accounts.models import AuditEvent, Organization, UserIdentity
from accounts.oidc import InkscriptioOIDCBackend
from core.models import SiteSettings

ISSUER = 'https://login.microsoftonline.com/tenant-1/v2.0'


def claims(sub='sub-1', email='anna@example.com', **extra):
    data = {
        'iss': ISSUER, 'sub': sub, 'tid': 'tenant-1', 'email': email,
        'given_name': 'Anna', 'family_name': 'Nova',
    }
    data.update(extra)
    return data


class SsoIdentityTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.sso_enabled = True
        site.sso_auto_create_users = True
        site.sso_allowed_group_ids = []
        site.email_notifications_enabled = False
        site.save()

    def sign_in(self, user_claims):
        backend = InkscriptioOIDCBackend()
        with mock.patch.object(InkscriptioOIDCBackend, 'get_userinfo', return_value=user_claims):
            return backend.get_or_create_user('access', 'id', {})

    def events(self, event_type):
        return AuditEvent.objects.filter(event_type=event_type)

    # --- first sign-in ---

    def test_first_sign_in_creates_user_identity_and_organization(self):
        user = self.sign_in(claims(groups=['g1', 'g2']))
        identity = UserIdentity.objects.get(issuer=ISSUER, subject='sub-1')
        self.assertEqual(identity.user, user)
        self.assertEqual(identity.tenant_id, 'tenant-1')
        self.assertEqual(identity.groups, ['g1', 'g2'])
        self.assertEqual(identity.email_at_link, 'anna@example.com')
        self.assertIsNotNone(identity.last_login_at)
        self.assertTrue(user.profile.is_sso_user)
        self.assertEqual(user.profile.organization, Organization.get_default())
        self.assertFalse(user.profile.sso_link_allowed)

    def test_no_auto_create_means_no_user(self):
        site = SiteSettings.get()
        site.sso_auto_create_users = False
        site.save()
        self.assertIsNone(self.sign_in(claims()))
        self.assertFalse(User.objects.filter(email='anna@example.com').exists())
        self.assertFalse(UserIdentity.objects.exists())

    # --- returning user ---

    def test_returning_user_is_found_by_subject_even_when_email_changes(self):
        user = self.sign_in(claims())
        again = self.sign_in(claims(email='anna.married@example.com', groups=['g9']))
        self.assertEqual(again.pk, user.pk)
        again.refresh_from_db()
        self.assertEqual(again.email, 'anna.married@example.com')
        self.assertEqual(UserIdentity.objects.count(), 1)
        self.assertEqual(UserIdentity.objects.get().groups, ['g9'])
        self.assertEqual(User.objects.count(), 1)

    def test_same_email_with_another_subject_does_not_take_over_the_account(self):
        user = self.sign_in(claims())
        intruder = self.sign_in(claims(sub='other-subject'))
        self.assertIsNone(intruder)
        self.assertEqual(UserIdentity.objects.filter(user=user).count(), 1)
        self.assertEqual(User.objects.count(), 1)
        event = self.events(AuditEvent.EventType.SSO_LINK_REFUSED).get()
        self.assertEqual(event.details['reason'], 'link_not_allowed')
        self.assertEqual(event.details['user_id'], user.pk)

    def test_same_subject_from_another_issuer_is_a_different_identity(self):
        self.sign_in(claims())
        other = self.sign_in(claims(iss='https://other.example/', email='other@example.com'))
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(other.email, 'other@example.com')

    def test_organization_is_restored_on_every_sign_in(self):
        user = self.sign_in(claims())
        user.profile.organization = None
        user.profile.save(update_fields=['organization'])
        self.sign_in(claims())
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.organization, Organization.get_default())

    # --- linking existing accounts ---

    def test_local_account_with_the_same_email_is_not_linked(self):
        local = User.objects.create_user('anna', 'anna@example.com', 'pw-local-1234')
        self.assertIsNone(self.sign_in(claims()))
        self.assertFalse(UserIdentity.objects.exists())
        self.assertEqual(User.objects.count(), 1)
        self.assertIsNone(local.profile.organization)
        self.assertEqual(self.events(AuditEvent.EventType.SSO_LINK_REFUSED).count(), 1)

    def test_email_match_is_case_insensitive_and_still_refused(self):
        User.objects.create_user('anna', 'Anna@Example.com', 'pw-local-1234')
        self.assertIsNone(self.sign_in(claims()))
        self.assertEqual(User.objects.count(), 1)

    def test_account_with_linking_allowed_is_linked_once(self):
        local = User.objects.create_user('anna', 'anna@example.com', 'pw-local-1234')
        local.profile.sso_link_allowed = True
        local.profile.save(update_fields=['sso_link_allowed'])

        user = self.sign_in(claims())
        self.assertEqual(user.pk, local.pk)
        local.profile.refresh_from_db()
        self.assertFalse(local.profile.sso_link_allowed)
        self.assertEqual(local.profile.organization, Organization.get_default())
        self.assertEqual(UserIdentity.objects.get().user, local)
        event = self.events(AuditEvent.EventType.SSO_IDENTITY_LINKED).get()
        self.assertEqual(event.details['user_id'], local.pk)

        # The permission is used up: another subject with that email is refused.
        self.assertIsNone(self.sign_in(claims(sub='second-subject')))
        self.assertEqual(UserIdentity.objects.count(), 1)

    def test_two_accounts_with_the_email_are_never_linked(self):
        for name in ('anna', 'anna2'):
            user = User.objects.create_user(name, 'anna@example.com', 'pw-local-1234')
            user.profile.sso_link_allowed = True
            user.profile.save(update_fields=['sso_link_allowed'])
        self.assertIsNone(self.sign_in(claims()))
        self.assertFalse(UserIdentity.objects.exists())
        event = self.events(AuditEvent.EventType.SSO_LINK_REFUSED).get()
        self.assertEqual(event.details['reason'], 'ambiguous_email')

    def test_inactive_account_is_not_linked(self):
        local = User.objects.create_user('anna', 'anna@example.com', 'pw-local-1234')
        local.profile.sso_link_allowed = True
        local.profile.save(update_fields=['sso_link_allowed'])
        local.is_active = False
        local.save(update_fields=['is_active'])
        self.assertIsNone(self.sign_in(claims()))
        self.assertFalse(UserIdentity.objects.exists())

    def test_username_taken_by_another_account_does_not_crash(self):
        User.objects.create_user('anna@example.com', 'someone-else@example.com', 'pw-local-1234')
        self.assertIsNone(self.sign_in(claims()))
        self.assertEqual(User.objects.count(), 1)
        event = self.events(AuditEvent.EventType.SSO_LINK_REFUSED).get()
        self.assertEqual(event.details['reason'], 'username_taken')

    def test_audit_details_hold_no_email_address(self):
        User.objects.create_user('anna', 'anna@example.com', 'pw-local-1234')
        self.sign_in(claims())
        details = self.events(AuditEvent.EventType.SSO_LINK_REFUSED).get().details
        self.assertNotIn('anna@example.com', str(details))

    # --- claims ---

    def test_missing_subject_or_issuer_is_rejected(self):
        for broken in (claims(sub=''), claims(iss='')):
            with self.subTest(broken=broken):
                with self.assertRaises(SuspiciousOperation):
                    self.sign_in(broken)
        self.assertFalse(User.objects.exists())

    @override_settings(OIDC_EXPECTED_TENANT_ID='tenant-1')
    def test_foreign_tenant_is_rejected(self):
        with self.assertRaises(SuspiciousOperation):
            self.sign_in(claims(tid='tenant-2'))
        self.assertIsNotNone(self.sign_in(claims()))

    def test_identity_claims_come_from_the_id_token(self):
        """The userinfo endpoint must not override iss / sub / tid of the verified ID token."""
        backend = InkscriptioOIDCBackend()
        # Userinfo of another subject is refused outright (test_oidc_backend);
        # here the same subject tries to override issuer and tenant.
        userinfo = {'sub': 'from-id-token', 'iss': 'https://evil.example/', 'tid': 'tenant-evil',
                    'email': 'anna@example.com'}
        payload = {'iss': ISSUER, 'sub': 'from-id-token', 'tid': 'tenant-1', 'groups': ['g1']}
        parent = 'mozilla_django_oidc.auth.OIDCAuthenticationBackend.get_userinfo'
        metadata = {'issuer': ISSUER, 'token_endpoint': ISSUER + '/token',
                    'jwks_uri': ISSUER + '/keys', 'userinfo_endpoint': ISSUER + '/userinfo'}
        with override_settings(OIDC_ISSUER=ISSUER), \
                mock.patch('accounts.oidc.get_provider_metadata', return_value=metadata), \
                mock.patch(parent, return_value=userinfo):
            merged = backend.get_userinfo('access', 'id', payload)
        self.assertEqual(merged['sub'], 'from-id-token')
        self.assertEqual(merged['iss'], ISSUER)
        self.assertEqual(merged['groups'], ['g1'])
        self.assertEqual(merged['email'], 'anna@example.com')


class ExistingAccountsMigrationTest(TestCase):
    """What the data migration does, expressed on the helper it calls."""

    def test_existing_sso_accounts_get_organization_and_one_time_link(self):
        from core.sso_migration import prepare_existing_accounts
        sso = User.objects.create_user('sso@example.com', 'sso@example.com')
        sso.profile.is_sso_user = True
        sso.profile.save(update_fields=['is_sso_user'])
        local = User.objects.create_user('local', 'local@example.com', 'pw-local-1234')

        from core.models import UserProfile
        prepare_existing_accounts(Organization, UserProfile)

        sso.profile.refresh_from_db()
        local.profile.refresh_from_db()
        self.assertEqual(Organization.objects.count(), 1)
        self.assertEqual(sso.profile.organization, Organization.objects.get())
        self.assertTrue(sso.profile.sso_link_allowed)
        self.assertIsNone(local.profile.organization)
        self.assertFalse(local.profile.sso_link_allowed)


class OrganizationTest(TestCase):
    def test_default_organization_is_created_once(self):
        Organization.objects.all().delete()
        first = Organization.get_default()
        self.assertEqual(Organization.get_default(), first)
        self.assertEqual(Organization.objects.count(), 1)

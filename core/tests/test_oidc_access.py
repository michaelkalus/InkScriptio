"""Provider-neutral claims and the access policy of the OIDC backend.

Groups and email are read from the configured claims, allowed groups and
email domains come from Site Settings, and a shared issuer (Google) needs
an allowed domain, a matching hd claim and a verified email address.
"""
import logging
from unittest import mock

from django.contrib.auth.models import User
from django.core.exceptions import SuspiciousOperation
from django.db.models.query import QuerySet
from django.test import TestCase, override_settings

from accounts.models import AuditEvent, UserIdentity
from accounts.oidc import InkscriptioOIDCBackend
from core.models import SiteSettings, UserProfile

ISS = 'https://idp.example.com/realms/acme'
GOOGLE = 'https://accounts.google.com'
ENTRA = 'https://login.microsoftonline.com/tenant-1/v2.0'

PARENT_USERINFO = 'mozilla_django_oidc.auth.OIDCAuthenticationBackend.get_userinfo'
REFUSED = AuditEvent.EventType.SSO_LINK_REFUSED


def metadata(issuer):
    return {
        'issuer': issuer,
        'token_endpoint': issuer + '/token',
        'jwks_uri': issuer + '/certs',
        'userinfo_endpoint': issuer + '/userinfo',
    }


def claims(sub='sub-1', email='anna@example.com', iss=ISS, **extra):
    data = {'iss': iss, 'sub': sub, 'given_name': 'Anna', 'family_name': 'Nova'}
    if email is not None:
        data['email'] = email
    data.update(extra)
    return data


@override_settings(
    OIDC_ISSUER=ISS, OIDC_RP_CLIENT_ID='client', OIDC_EXPECTED_TENANT_ID='',
    OIDC_GROUPS_CLAIM='groups', OIDC_EMAIL_CLAIM='email', OIDC_ALLOW_INSECURE_HTTP=False,
)
class OidcAccessTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.sso_enabled = True
        site.sso_auto_create_users = True
        site.sso_allowed_group_ids = []
        site.sso_allowed_email_domains = []
        site.email_notifications_enabled = False
        site.save()
        # Refusals are logged on purpose; keep the test output clean.
        for name in ('inkscriptio', 'mozilla_django_oidc'):
            log = logging.getLogger(name)
            self.enterContext(mock.patch.object(log, 'handlers', [logging.NullHandler()]))
            self.enterContext(mock.patch.object(log, 'propagate', False))

    def policy(self, **fields):
        site = SiteSettings.get()
        for name, value in fields.items():
            setattr(site, name, value)
        site.save()

    def sign_in(self, id_token_claims):
        """Run get_or_create_user with the real get_userinfo and normalisation."""
        backend = InkscriptioOIDCBackend()
        issuer = id_token_claims.get('iss') or ISS
        with mock.patch('accounts.oidc.get_provider_metadata', return_value=metadata(issuer)), \
                mock.patch(PARENT_USERINFO, return_value={'sub': id_token_claims.get('sub')}):
            return backend.get_or_create_user('access', 'id', dict(id_token_claims))

    def refused_reason(self):
        return AuditEvent.objects.filter(event_type=REFUSED).get().details['reason']

    # --- groups ---

    def test_keycloak_group_names(self):
        self.policy(sso_allowed_group_ids=['transcribers'])
        user = self.sign_in(claims(groups=['transcribers']))
        self.assertIsNotNone(user)
        identity = UserIdentity.objects.get(user=user)
        self.assertEqual(identity.groups, ['transcribers'])
        self.assertEqual(identity.provider, 'oidc')

    def test_group_missing_refused(self):
        self.policy(sso_allowed_group_ids=['transcribers'])
        with self.assertRaises(SuspiciousOperation):
            self.sign_in(claims())
        self.assertFalse(User.objects.exists())

    @override_settings(OIDC_GROUPS_CLAIM='realm_access.roles')
    def test_groups_from_dotted_claim(self):
        self.policy(sso_allowed_group_ids=['r1'])
        user = self.sign_in(claims(realm_access={'roles': ['r1']}))
        self.assertIsNotNone(user)
        self.assertEqual(UserIdentity.objects.get(user=user).groups, ['r1'])

    def test_broken_group_policy_refuses(self):
        for broken in ('transcribers', {'a': 1}):
            with self.subTest(policy=broken):
                self.policy(sso_allowed_group_ids=broken)
                with self.assertRaises(SuspiciousOperation):
                    self.sign_in(claims(groups=['transcribers', 'a']))
        self.assertFalse(User.objects.exists())

    def test_broken_domain_policy_refuses(self):
        for broken in ('example.com', ['@'], ['@@'], [1], ['  ']):
            with self.subTest(policy=broken):
                self.policy(sso_allowed_email_domains=broken)
                with self.assertRaises(SuspiciousOperation):
                    self.sign_in(claims(email='x@evil.test'))
        self.assertFalse(User.objects.exists())

    # --- email ---

    @override_settings(OIDC_EMAIL_CLAIM='upn')
    def test_email_from_upn_claim(self):
        user = self.sign_in(claims(email=None, upn='Jan@Example.com'))
        self.assertEqual(user.email, 'jan@example.com')

    def test_unverified_email_creates_nothing(self):
        self.assertIsNone(self.sign_in(claims(email_verified=False)))
        self.assertEqual(self.refused_reason(), 'no_email')
        self.assertFalse(User.objects.exists())
        self.assertFalse(UserIdentity.objects.exists())

    def test_unverified_email_does_not_link(self):
        local = User.objects.create_user('anna', 'anna@example.com', 'pw-local-1234')
        local.profile.sso_link_allowed = True
        local.profile.save(update_fields=['sso_link_allowed'])
        self.assertIsNone(self.sign_in(claims(email_verified=False)))
        self.assertFalse(UserIdentity.objects.exists())
        local.profile.refresh_from_db()
        self.assertTrue(local.profile.sso_link_allowed)

    def test_known_identity_survives_unverified_email(self):
        user = self.sign_in(claims())
        again = self.sign_in(claims(email='new@example.com', email_verified=False))
        self.assertEqual(again.pk, user.pk)
        again.refresh_from_db()
        self.assertEqual(again.email, 'anna@example.com')

    # --- email domains ---

    def test_domain_restriction(self):
        self.policy(sso_allowed_email_domains=['Example.com'])
        self.assertIsNotNone(self.sign_in(claims(email='a@example.com')))
        with self.assertRaises(SuspiciousOperation):
            self.sign_in(claims(sub='sub-2', email='a@other.com'))
        self.assertEqual(User.objects.count(), 1)

    # --- shared issuer ---

    @override_settings(OIDC_ISSUER=GOOGLE)
    def test_google_needs_domain(self):
        with self.assertRaises(SuspiciousOperation):
            self.sign_in(claims(iss=GOOGLE, email='a@example.com', email_verified=True, hd='example.com'))
        self.assertFalse(User.objects.exists())

    @override_settings(OIDC_ISSUER=GOOGLE)
    def test_google_needs_hd(self):
        self.policy(sso_allowed_email_domains=['example.com'])
        with self.assertRaises(SuspiciousOperation):
            self.sign_in(claims(iss=GOOGLE, email='a@example.com', email_verified=True))
        self.assertFalse(User.objects.exists())
        user = self.sign_in(claims(iss=GOOGLE, email='a@example.com', email_verified=True, hd='example.com'))
        self.assertIsNotNone(user)
        self.assertEqual(UserIdentity.objects.get(user=user).provider, 'google')

    @override_settings(OIDC_ISSUER=GOOGLE)
    def test_google_needs_verified_email(self):
        """Without email_verified the address counts as missing on a shared issuer.

        The domain check then cannot pass, so the sign-in is refused before an
        account is looked for, and nothing is created.
        """
        self.policy(sso_allowed_email_domains=['example.com'])
        with self.assertRaises(SuspiciousOperation):
            self.sign_in(claims(iss=GOOGLE, email='a@example.com', hd='example.com'))
        self.assertFalse(User.objects.exists())
        self.assertFalse(UserIdentity.objects.exists())

    def test_google_unverified_email_normalises_to_empty(self):
        """On a shared issuer an address without email_verified normalises to ''."""
        backend = InkscriptioOIDCBackend()
        normalized = backend._normalize_claims(
            claims(iss=GOOGLE, email='a@example.com', hd='example.com'))
        self.assertEqual(normalized['email'], '')

    # --- tenant, Entra, switch ---

    def test_tid_checked_only_when_expected(self):
        self.assertIsNotNone(self.sign_in(claims(tid='x')))
        with override_settings(OIDC_EXPECTED_TENANT_ID='t1'):
            with self.assertRaises(SuspiciousOperation):
                self.sign_in(claims(sub='sub-2', email='b@example.com', tid='t2'))

    @override_settings(OIDC_ISSUER=ENTRA, OIDC_EXPECTED_TENANT_ID='tenant-1')
    def test_entra_identity_still_matches(self):
        existing = User.objects.create_user('anna@example.com', 'anna@example.com')
        UserIdentity.objects.create(user=existing, provider='entra', issuer=ENTRA, subject='sub-1',
                                    tenant_id='tenant-1')
        user = self.sign_in(claims(iss=ENTRA, tid='tenant-1', groups=['g1']))
        self.assertEqual(user.pk, existing.pk)
        identity = UserIdentity.objects.get()
        self.assertEqual(identity.provider, 'entra')
        self.assertEqual(identity.groups, ['g1'])

    def test_sso_disabled_refuses(self):
        self.policy(sso_enabled=False)
        with self.assertRaises(SuspiciousOperation):
            self.sign_in(claims())
        self.assertFalse(User.objects.exists())

    # --- one-time link permission ---

    def _linkable_local_user(self):
        local = User.objects.create_user('anna', 'anna@example.com', 'pw-local-1234')
        local.profile.sso_link_allowed = True
        local.profile.save(update_fields=['sso_link_allowed'])
        return local

    def test_link_permission_used_once(self):
        local = self._linkable_local_user()
        self.assertEqual(self.sign_in(claims(sub='a')).pk, local.pk)
        self.assertIsNone(self.sign_in(claims(sub='b')))
        self.assertEqual(self.refused_reason(), 'link_not_allowed')
        self.assertEqual(UserIdentity.objects.count(), 1)
        self.assertEqual(UserIdentity.objects.get().subject, 'a')

    def test_link_permission_lost_race(self):
        local = self._linkable_local_user()
        original_update = QuerySet.update
        calls = []

        def update(queryset, **kwargs):
            # Only the conditional update of the link permission loses the race.
            if queryset.model is UserProfile and kwargs == {'sso_link_allowed': False}:
                calls.append(kwargs)
                return 0
            return original_update(queryset, **kwargs)

        with mock.patch.object(QuerySet, 'update', autospec=True, side_effect=update):
            self.assertIsNone(self.sign_in(claims(sub='a')))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.refused_reason(), 'link_not_allowed')
        self.assertFalse(UserIdentity.objects.exists())
        local.profile.refresh_from_db()
        self.assertTrue(local.profile.sso_link_allowed)

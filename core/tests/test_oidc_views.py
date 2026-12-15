"""SSO views, session refresh and logout URL backed by OIDC discovery.

A refused silent refresh ends the session, a provider outage does not (for
at most OIDC_OUTAGE_GRACE_SECONDS), a callback with an unknown state changes
nothing, and the hard deadline bounds clients that only POST.
"""
import logging
import time
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from accounts.models import ApiKey, AuditEvent
from accounts.oidc import (
    ConditionalSessionRefresh,
    InkscriptioOIDCBackend,
    oidc_session_expired,
    past_hard_deadline,
    provider_logout_url,
)
from accounts.oidc_discovery import DiscoveryError, get_provider_metadata
from accounts.oidc_views import InkscriptioAuthenticationRequestView, InkscriptioCallbackView
from core.models import SiteSettings

ISS = 'https://idp.example.com/realms/acme'
META = {
    'issuer': ISS,
    'authorization_endpoint': ISS + '/auth',
    'token_endpoint': ISS + '/token',
    'jwks_uri': ISS + '/certs',
    'userinfo_endpoint': ISS + '/userinfo',
    'end_session_endpoint': ISS + '/logout',
}
OIDC = 'accounts.oidc.InkscriptioOIDCBackend'
MODEL = 'django.contrib.auth.backends.ModelBackend'
FAILED = AuditEvent.EventType.SSO_LOGIN_FAILED


@override_settings(
    OIDC_ISSUER=ISS, OIDC_RP_CLIENT_ID='client', OIDC_RP_CLIENT_SECRET='secret',
    OIDC_EXPECTED_TENANT_ID='',
    OIDC_EMAIL_CLAIM='email', OIDC_GROUPS_CLAIM='groups', OIDC_ALLOW_INSECURE_HTTP=False,
)
class OidcViewsBase(TestCase):
    def setUp(self):
        cache.clear()
        site = SiteSettings.get()
        site.sso_enabled = True
        site.api_enabled = True
        site.email_notifications_enabled = False
        site.save()
        self.meta = dict(META)
        for target in ('accounts.oidc.get_provider_metadata', 'accounts.oidc_views.get_provider_metadata'):
            patcher = mock.patch(target, side_effect=lambda force=False: self.meta)
            self.enterContext(patcher)
        self.user = User.objects.create_user('alice', 'alice@example.com', 'pw-alice-123')
        # Failed sign-ins and bad states are logged on purpose; keep the output clean.
        for name in ('inkscriptio', 'mozilla_django_oidc', 'accounts.oidc_discovery',
                     'django.security', 'django.request'):
            log = logging.getLogger(name)
            self.enterContext(mock.patch.object(log, 'handlers', [logging.NullHandler()]))
            self.enterContext(mock.patch.object(log, 'propagate', False))

    def metadata_raises(self, code='unreachable'):
        def boom(force=False):
            raise DiscoveryError(code)
        for target in ('accounts.oidc.get_provider_metadata', 'accounts.oidc_views.get_provider_metadata'):
            self.enterContext(mock.patch(target, side_effect=boom))

    def sign_in(self, backend=OIDC, user=None, **session_values):
        self.client.force_login(user or self.user, backend=backend)
        session = self.client.session
        for key, value in session_values.items():
            session[key] = value
        session.save()

    def put_state(self, state='s'):
        session = self.client.session
        session['oidc_states'] = {state: {'nonce': 'n', 'code_verifier': None}}
        session.save()

    def signed_in(self):
        return '_auth_user_id' in self.client.session

    def login_url(self):
        return reverse('accounts:login')

    def assert_dashboard_needs_login(self):
        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(self.login_url(), response['Location'])


class AuthenticationRequestViewTest(OidcViewsBase):
    def test_redirects_to_discovered_authorization_endpoint(self):
        response = self.client.get('/oidc/authenticate/')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(META['authorization_endpoint'] + '?'))
        query = parse_qs(urlsplit(response['Location']).query)
        self.assertEqual(query['client_id'], ['client'])
        self.assertIn('code_challenge', query)
        self.assertIn('state', query)

    def test_discovery_down_returns_to_login(self):
        self.metadata_raises()
        response = self.client.get('/oidc/authenticate/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        rows = AuditEvent.objects.filter(event_type=FAILED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().details, {'provider': 'idp.example.com', 'reason': 'discovery_unavailable'})

    def test_html_discovery_answer_is_not_a_500(self):
        # The real discovery code, against a provider that answers HTML.
        for target in ('accounts.oidc.get_provider_metadata', 'accounts.oidc_views.get_provider_metadata'):
            self.enterContext(mock.patch(target, get_provider_metadata))
        html = mock.Mock(status_code=200)
        html.json.side_effect = ValueError('not json')
        with mock.patch('accounts.oidc_discovery.requests.get', return_value=html):
            response = self.client.get('/oidc/authenticate/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())

    def test_rate_limited_per_ip(self):
        self.metadata_raises()
        for _ in range(30):
            self.assertEqual(self.client.get('/oidc/authenticate/', REMOTE_ADDR='203.0.113.5').status_code, 302)
        self.assertEqual(AuditEvent.objects.filter(event_type=FAILED).count(), 30)
        response = self.client.get('/oidc/authenticate/', REMOTE_ADDR='203.0.113.5')
        self.assertEqual(response.status_code, 429)
        self.assertEqual(AuditEvent.objects.filter(event_type=FAILED).count(), 30)
        other = self.client.get('/oidc/authenticate/', REMOTE_ADDR='203.0.113.6')
        self.assertEqual(other.status_code, 302)

    def test_disabled_or_unconfigured_returns_to_login(self):
        site = SiteSettings.get()
        site.sso_enabled = False
        site.save()
        response = self.client.get('/oidc/authenticate/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())

        site.sso_enabled = True
        site.save()
        with self.settings(OIDC_ISSUER=''):
            response = self.client.get('/oidc/authenticate/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())


class CallbackViewTest(OidcViewsBase):
    def backend_returns(self, user=None, reason=None):
        def fake(backend, request, **kwargs):
            if reason:
                request.oidc_failure_reason = reason
            return user
        self.enterContext(mock.patch.object(InkscriptioOIDCBackend, 'authenticate', fake))

    def callback(self, query='code=c&state=s'):
        return self.client.get('/oidc/callback/?' + query)

    def assert_refresh_logs_out(self, reason, **session_values):
        values = {'oidc_validated_at': time.time() - 600, 'oidc_id_token_expiration': time.time() - 10}
        values.update(session_values)
        self.sign_in(**values)
        self.put_state()
        self.backend_returns(None, reason)
        response = self.callback()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())
        self.assert_dashboard_needs_login()

    def test_refused_refresh_logs_out(self):
        self.assert_refresh_logs_out('not_allowed')

    def test_invalid_token_refresh_logs_out(self):
        self.assert_refresh_logs_out('token_invalid')

    def test_outage_keeps_session(self):
        validated = time.time() - 600
        self.sign_in(oidc_validated_at=validated, oidc_id_token_expiration=time.time() - 10,
                     oidc_login_next=reverse('core:dashboard'))
        self.put_state()
        self.backend_returns(None, 'provider_http_error')
        response = self.callback()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('core:dashboard'))
        self.assertTrue(self.signed_in())
        session = self.client.session
        now = time.time()
        self.assertGreater(session['oidc_id_token_expiration'], now + 50)
        self.assertLess(session['oidc_id_token_expiration'], now + 70)
        self.assertEqual(session['oidc_validated_at'], validated)
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)

    def test_outage_grace_is_capped(self):
        self.assert_refresh_logs_out('provider_http_error', oidc_validated_at=time.time() - 3700)

    def test_outage_without_validation_stamp_counts_from_expiration(self):
        """A session from before the upgrade (no oidc_validated_at): the last
        check is derived from the token expiration, as in the middleware."""
        expiration = time.time() - 600
        self.sign_in(oidc_id_token_expiration=expiration)
        self.put_state()
        self.backend_returns(None, 'provider_http_error')
        self.callback()
        self.assertTrue(self.signed_in())
        session = self.client.session
        # The derived time is kept, so retries do not slide the grace forward.
        self.assertAlmostEqual(session['oidc_validated_at'],
                               expiration - settings.OIDC_RENEW_ID_TOKEN_EXPIRY_SECONDS, places=3)
        self.assertGreater(session['oidc_id_token_expiration'], time.time() + 50)

    def test_outage_without_validation_stamp_beyond_grace_logs_out(self):
        self.sign_in(oidc_id_token_expiration=time.time() - 7200)
        self.put_state()
        self.backend_returns(None, 'discovery_unavailable')
        self.callback()
        self.assertFalse(self.signed_in())

    def test_outage_without_any_stamp_logs_out(self):
        self.sign_in()
        self.put_state()
        self.backend_returns(None, 'provider_http_error')
        self.callback()
        self.assertFalse(self.signed_in())

    def test_refresh_for_another_user_logs_out(self):
        other = User.objects.create_user('bob', 'bob@example.com')
        self.sign_in(oidc_validated_at=time.time() - 600, oidc_id_token_expiration=time.time() - 10)
        self.put_state()
        self.backend_returns(other)
        with mock.patch('django.contrib.auth.login') as login:
            response = self.callback()
            login.assert_not_called()
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())
        self.assert_dashboard_needs_login()
        row = AuditEvent.objects.get(event_type=FAILED)
        self.assertEqual(row.details, {'provider': 'idp.example.com', 'reason': 'subject_changed'})
        self.assertEqual(row.user, self.user)

    def test_refresh_without_code_or_error_logs_out(self):
        self.sign_in(oidc_validated_at=time.time() - 600, oidc_id_token_expiration=time.time() - 10)
        self.put_state()
        response = self.callback('state=s')
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())

    def test_refresh_success_stamps_validation(self):
        self.sign_in(oidc_validated_at=time.time() - 600, oidc_id_token_expiration=time.time() - 10)
        self.put_state()
        self.backend_returns(self.user)
        response = self.callback()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.signed_in())
        session = self.client.session
        self.assertEqual(session['_auth_user_id'], str(self.user.pk))
        self.assertGreater(session['oidc_validated_at'], time.time() - 5)
        self.assertGreater(session['oidc_id_token_expiration'], time.time() + 800)

    def test_interactive_success_signs_in_and_stamps_validation(self):
        self.put_state()
        self.backend_returns(self.user)
        response = self.callback()
        self.assertEqual(response.status_code, 302)
        session = self.client.session
        self.assertEqual(session['_auth_user_id'], str(self.user.pk))
        self.assertEqual(session['_auth_user_backend'], OIDC)
        self.assertGreater(session['oidc_validated_at'], time.time() - 5)

    def test_password_session_survives_failed_sso(self):
        self.sign_in(backend=MODEL)
        self.put_state()
        self.backend_returns(None, 'not_allowed')
        response = self.callback()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)

    def test_password_session_survives_provider_error(self):
        self.sign_in(backend=MODEL)
        self.put_state()
        response = self.callback('error=access_denied&state=s')
        self.assertEqual(response['Location'], self.login_url())
        self.assertTrue(self.signed_in())
        self.assertNotIn('s', self.client.session.get('oidc_states', {}))

    def test_unknown_state_keeps_session(self):
        self.sign_in(oidc_validated_at=time.time(), oidc_id_token_expiration=time.time() + 600)
        self.callback('code=x&state=nope')
        self.assertTrue(self.signed_in())

    def test_unknown_state_with_other_states(self):
        self.sign_in(oidc_validated_at=time.time(), oidc_id_token_expiration=time.time() + 600)
        self.put_state('other')
        response = self.callback('code=x&state=nope')
        self.assertEqual(response.status_code, 400)
        self.assertTrue(self.signed_in())

    def test_error_with_unknown_state_keeps_session(self):
        self.sign_in(oidc_validated_at=time.time(), oidc_id_token_expiration=time.time() + 600)
        response = self.callback('error=login_required&state=nope')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        self.assertTrue(self.signed_in())

    def test_error_without_state_keeps_session(self):
        self.sign_in(oidc_validated_at=time.time(), oidc_id_token_expiration=time.time() + 600)
        self.put_state()
        self.callback('error=login_required')
        self.assertTrue(self.signed_in())

    def test_error_with_known_state_logs_out(self):
        self.sign_in(oidc_validated_at=time.time(), oidc_id_token_expiration=time.time() + 600)
        self.put_state()
        response = self.callback('error=login_required&state=s')
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())

    def test_anonymous_failure(self):
        self.put_state()
        self.backend_returns(None, 'not_allowed')
        response = self.callback()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())

    def test_views_and_middleware_construct_offline(self):
        def boom(*args, **kwargs):
            raise AssertionError('network or cache touched')
        offline = mock.Mock(get=boom, set=boom, delete=boom)
        with mock.patch('requests.get', boom), mock.patch('requests.post', boom), \
                mock.patch('accounts.oidc.get_provider_metadata', boom), \
                mock.patch('accounts.oidc_views.get_provider_metadata', boom), \
                mock.patch('accounts.oidc_discovery.cache', offline):
            InkscriptioAuthenticationRequestView()
            InkscriptioCallbackView()
            ConditionalSessionRefresh(lambda request: None)


# The 75 minute cap: refresh interval + outage grace, the floor of the setting.
@override_settings(OIDC_MAX_UNCHECKED_SECONDS=4500)
class SessionRefreshMiddlewareTest(OidcViewsBase):
    def post_key(self, **headers):
        return self.client.post(reverse('core:api_key_create'), {'name': 'k', 'scopes': ['upload']}, **headers)

    def test_due_refresh_redirects_to_discovered_endpoint(self):
        self.sign_in(oidc_validated_at=time.time() - 1000, oidc_id_token_expiration=time.time() - 10)
        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(META['authorization_endpoint'] + '?'))
        self.assertEqual(parse_qs(urlsplit(response['Location']).query)['prompt'], ['none'])

    def test_discovery_down_skips_refresh(self):
        self.metadata_raises()
        self.sign_in(oidc_validated_at=time.time() - 1000, oidc_id_token_expiration=time.time() - 10)
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)

    def test_no_metadata_lookup_when_not_due(self):
        self.sign_in(oidc_validated_at=time.time(), oidc_id_token_expiration=time.time() + 600)
        with mock.patch('accounts.oidc.get_provider_metadata') as lookup:
            self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)
            lookup.assert_not_called()

    def test_api_v1_path_untouched(self):
        self.sign_in(oidc_validated_at=time.time() - 1000, oidc_id_token_expiration=time.time() - 10)
        self.assertEqual(self.client.get('/api/v1/me').status_code, 401)
        self.sign_in(oidc_validated_at=time.time() - 4600, oidc_id_token_expiration=time.time() - 10)
        self.assertEqual(self.client.get('/api/v1/me').status_code, 401)
        self.assertTrue(self.signed_in())

    def test_hard_deadline_blocks_post(self):
        self.sign_in(oidc_validated_at=time.time() - 4600, oidc_id_token_expiration=time.time() + 600)
        response = self.post_key()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(ApiKey.objects.exists())
        self.assert_dashboard_needs_login()
        row = AuditEvent.objects.get(event_type=FAILED)
        self.assertEqual(row.details, {'provider': 'idp.example.com', 'reason': 'session_expired'})
        self.assertEqual(row.user, self.user)

    def test_hard_deadline_htmx(self):
        self.sign_in(oidc_validated_at=time.time() - 4600, oidc_id_token_expiration=time.time() + 600)
        response = self.post_key(HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['HX-Redirect'], self.login_url())
        self.assertFalse(ApiKey.objects.exists())
        self.assertFalse(self.signed_in())

    def test_hard_deadline_get_refreshes_silently(self):
        self.sign_in(oidc_validated_at=time.time() - 5400, oidc_id_token_expiration=time.time() + 600)
        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(META['authorization_endpoint'] + '?'))
        self.assertEqual(parse_qs(urlsplit(response['Location']).query)['prompt'], ['none'])
        self.assertTrue(self.signed_in())
        self.assertFalse(AuditEvent.objects.filter(event_type=FAILED).exists())

    def test_hard_deadline_get_without_discovery_logs_out(self):
        self.metadata_raises()
        self.sign_in(oidc_validated_at=time.time() - 5400, oidc_id_token_expiration=time.time() + 600)
        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())

    def test_hard_deadline_htmx_get_logs_out(self):
        self.sign_in(oidc_validated_at=time.time() - 5400, oidc_id_token_expiration=time.time() + 600)
        response = self.client.get(reverse('core:dashboard'), HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['HX-Redirect'], self.login_url())
        self.assertFalse(self.signed_in())

    def test_hard_deadline_from_expiration_fallback(self):
        # No stamp: validated at expiration - 15 min; expired 61 min ago -> 76 min.
        self.sign_in(oidc_id_token_expiration=time.time() - 3660)
        self.post_key()
        self.assertFalse(ApiKey.objects.exists())
        self.assertFalse(self.signed_in())

    def test_oidc_routes_are_exempt_from_deadline(self):
        self.sign_in(oidc_validated_at=time.time() - 4600, oidc_id_token_expiration=time.time() - 10)
        self.put_state()
        response = self.client.get('/oidc/callback/?error=login_required&state=nope')
        self.assertEqual(response['Location'], self.login_url())
        self.assertTrue(self.signed_in())

    def test_post_inside_deadline_passes(self):
        self.sign_in(oidc_validated_at=time.time() - 1200, oidc_id_token_expiration=time.time() - 10)
        self.post_key()
        self.assertTrue(ApiKey.objects.filter(owner=self.user).exists())

    def test_password_session_has_no_deadline(self):
        self.sign_in(backend=MODEL, oidc_id_token_expiration=time.time() - 9000)
        self.post_key()
        self.assertTrue(ApiKey.objects.filter(owner=self.user).exists())

    def test_legacy_oidc_session_without_stamp(self):
        self.sign_in(oidc_id_token_expiration=time.time() + 300)
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)
        self.post_key()
        self.assertTrue(ApiKey.objects.filter(owner=self.user).exists())

    @override_settings(OIDC_RP_CLIENT_SECRET='')
    def test_unconfigured_sso_has_no_refresh_or_deadline(self):
        self.sign_in(oidc_validated_at=time.time() - 9000, oidc_id_token_expiration=time.time() - 10)
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)
        self.post_key()
        self.assertTrue(ApiKey.objects.filter(owner=self.user).exists())


@override_settings(OIDC_MAX_UNCHECKED_SECONDS=28800)
class DiscoveryOutageGraceTest(OidcViewsBase):
    """A due refresh with discovery unavailable is skipped only inside the
    outage grace (60 min since the last successful check)."""

    def test_inside_grace_served(self):
        self.metadata_raises()
        self.sign_in(oidc_validated_at=time.time() - 1800, oidc_id_token_expiration=time.time() - 900)
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)
        self.assertTrue(self.signed_in())
        self.assertFalse(AuditEvent.objects.filter(event_type=FAILED).exists())

    def assert_ended(self):
        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())
        row = AuditEvent.objects.get(event_type=FAILED)
        self.assertEqual(row.details, {'provider': 'idp.example.com', 'reason': 'discovery_unavailable'})
        self.assertEqual(row.user, self.user)

    def test_beyond_grace_logs_out(self):
        self.metadata_raises()
        self.sign_in(oidc_validated_at=time.time() - 3660, oidc_id_token_expiration=time.time() - 60)
        self.assert_ended()

    def test_stampless_session_beyond_grace_logs_out(self):
        self.metadata_raises()
        # Last check = expiration - 15 min: 46 + 15 = 61 min ago.
        self.sign_in(oidc_id_token_expiration=time.time() - 46 * 60)
        self.assert_ended()

    def test_not_due_does_not_ask_discovery(self):
        self.sign_in(oidc_validated_at=time.time() - 3660, oidc_id_token_expiration=time.time() + 600)
        with mock.patch('accounts.oidc.get_provider_metadata', side_effect=DiscoveryError('unreachable')) as lookup:
            self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 200)
            lookup.assert_not_called()
        self.assertTrue(self.signed_in())


@override_settings(OIDC_MAX_UNCHECKED_SECONDS=28800)
class DefaultUncheckedCapTest(OidcViewsBase):
    """With the default cap (8 h, pinned) a session that never reaches the refresh path
    (POST only, an open recording page) survives a long recording."""

    def post_key(self):
        return self.client.post(reverse('core:api_key_create'), {'name': 'k', 'scopes': ['upload']})

    def test_post_two_hours_after_validation_passes(self):
        self.sign_in(oidc_validated_at=time.time() - 7200, oidc_id_token_expiration=time.time() - 6300)
        self.post_key()
        self.assertTrue(ApiKey.objects.filter(owner=self.user).exists())
        self.assertTrue(self.signed_in())

    def test_post_nine_hours_after_validation_is_refused(self):
        self.sign_in(oidc_validated_at=time.time() - 9 * 3600, oidc_id_token_expiration=time.time() - 8 * 3600)
        response = self.post_key()
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(ApiKey.objects.exists())
        self.assertFalse(self.signed_in())

    def test_outage_grace_is_independent_of_the_cap(self):
        self.sign_in(oidc_validated_at=time.time() - 3700, oidc_id_token_expiration=time.time() - 10)
        self.put_state()

        def fake(backend, request, **kwargs):
            request.oidc_failure_reason = 'provider_http_error'
            return None
        with mock.patch.object(InkscriptioOIDCBackend, 'authenticate', fake):
            response = self.client.get('/oidc/callback/?code=c&state=s')
        self.assertEqual(response['Location'], self.login_url())
        self.assertFalse(self.signed_in())


class LogoutUrlTest(OidcViewsBase):
    def request(self):
        return RequestFactory().get('/')

    def local(self):
        from django.conf import settings
        with translation.override(settings.LANGUAGE_CODE):
            return 'http://testserver' + self.login_url()

    def test_target_is_the_same_in_every_language(self):
        with translation.override('cs'):
            czech = provider_logout_url(self.request())
        with translation.override('en'):
            english = provider_logout_url(self.request())
        self.assertEqual(czech, english)
        with translation.override('cs'):
            self.metadata_raises()
            self.assertEqual(provider_logout_url(self.request()), self.local())

    def test_logout_route_posts_and_redirects(self):
        self.sign_in(oidc_validated_at=time.time(), oidc_id_token_expiration=time.time() + 600)
        response = self.client.post('/oidc/logout/')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(META['end_session_endpoint'] + '?'))
        self.assertFalse(self.signed_in())

    def test_end_session_endpoint_used(self):
        expected = META['end_session_endpoint'] + '?' + urlencode(
            {'post_logout_redirect_uri': self.local(), 'client_id': 'client'})
        self.assertEqual(provider_logout_url(self.request()), expected)

    def test_existing_query_kept(self):
        self.meta['end_session_endpoint'] = ISS + '/logout?tenant=x'
        url = provider_logout_url(self.request())
        self.assertEqual(parse_qs(urlsplit(url).query),
                         {'tenant': ['x'], 'post_logout_redirect_uri': [self.local()], 'client_id': ['client']})

    def test_local_when_not_published(self):
        del self.meta['end_session_endpoint']
        self.assertEqual(provider_logout_url(self.request()), self.local())

    def test_local_when_discovery_down(self):
        self.metadata_raises()
        self.assertEqual(provider_logout_url(self.request()), self.local())

    @override_settings(OIDC_ISSUER='')
    def test_local_when_not_configured(self):
        self.assertEqual(provider_logout_url(self.request()), self.local())


class LoginPageTest(OidcViewsBase):
    def test_button_needs_all_three_settings(self):
        with self.settings(OIDC_RP_CLIENT_SECRET=''):
            self.assertNotContains(self.client.get(self.login_url()), 'oidc/authenticate')
        self.assertContains(self.client.get(self.login_url()), 'oidc/authenticate')


# The 75 minute cap: refresh interval + outage grace, the floor of the setting.
@override_settings(OIDC_MAX_UNCHECKED_SECONDS=4500)
class DeadlineHelpersTest(OidcViewsBase):
    def session(self, **values):
        from django.contrib.sessions.backends.db import SessionStore
        session = SessionStore()
        session.update(values)
        return session

    def test_past_hard_deadline(self):
        now = time.time()
        self.assertTrue(past_hard_deadline(self.session(oidc_validated_at=now - 4600)))
        self.assertFalse(past_hard_deadline(self.session(oidc_validated_at=now - 1200)))
        self.assertTrue(past_hard_deadline(self.session(oidc_id_token_expiration=now - 3660)))
        self.assertFalse(past_hard_deadline(self.session()))
        self.assertTrue(past_hard_deadline(self.session(oidc_validated_at='junk')))

    def test_oidc_session_expired(self):
        old = time.time() - 4600
        self.assertTrue(oidc_session_expired(self.session(_auth_user_backend=OIDC, oidc_validated_at=old)))
        self.assertFalse(oidc_session_expired(self.session(_auth_user_backend=MODEL, oidc_validated_at=old)))
        self.assertFalse(oidc_session_expired(self.session(_auth_user_backend=OIDC, oidc_validated_at=time.time())))
        self.assertFalse(oidc_session_expired(None))
        with self.settings(OIDC_RP_CLIENT_SECRET=''):
            self.assertFalse(oidc_session_expired(self.session(_auth_user_backend=OIDC, oidc_validated_at=old)))

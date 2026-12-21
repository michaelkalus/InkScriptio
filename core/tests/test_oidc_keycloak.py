"""End-to-end OIDC sign-in against a real Keycloak (opt-in).

Skipped unless OIDC_TEST_KEYCLOAK_URL is set, e.g. http://localhost:8081.
Start the provider with docker/keycloak-test/docker-compose.yml (see the
README there). The browser side is driven with requests.Session: the
authentication view, the Keycloak login form, the callback and the pages of
the app behind it.
"""
import os
import re
import threading
import unittest
from contextlib import contextmanager
from html import unescape
from urllib.parse import urlsplit

import requests
from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from accounts.models import AuditEvent, UserIdentity
from accounts.oidc_discovery import get_provider_metadata
from core.models import SiteSettings

KEYCLOAK_URL = (os.environ.get('OIDC_TEST_KEYCLOAK_URL') or '').strip().rstrip('/')
ISSUER = KEYCLOAK_URL + '/realms/inkscriptio-test'
LANGUAGE_PREFIX = re.compile(r'^/(en|cs)/')
FORM_ACTION = re.compile(r'<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"', re.S)
FORM_ACTION_ANY = re.compile(r'<form[^>]*action="([^"]+)"', re.S)


class Browser(requests.Session):
    """requests.Session that sends Secure cookies to http://localhost.

    Keycloak marks its cookies Secure even over plain http. Browsers treat
    localhost as a secure context and send them; requests does not. Cookies
    of earlier responses are unmarked before each request (the jar is copied
    for every request, so a cookie policy on it would not stick).
    """

    LOCAL_COOKIE_DOMAINS = ('localhost', 'localhost.local')

    def prepare_request(self, request):
        for cookie in self.cookies:
            if cookie.domain in self.LOCAL_COOKIE_DOMAINS:
                cookie.secure = False
        return super().prepare_request(request)

    def close(self):
        # urllib3 2 closes the pooled connections only when a pool is garbage
        # collected; close them now so the live server sees the end of each
        # keep-alive connection while the test class is still set up.
        for adapter in self.adapters.values():
            pools = adapter.poolmanager.pools
            for key in pools.keys():
                pools[key].close()
        super().close()


def route(path):
    """Path without the language prefix, so en and cs pages compare equal."""
    return LANGUAGE_PREFIX.sub('/', path)


@unittest.skipUnless(KEYCLOAK_URL, 'set OIDC_TEST_KEYCLOAK_URL to run the Keycloak end-to-end test')
@override_settings(
    OIDC_ISSUER=ISSUER,
    OIDC_RP_CLIENT_ID='inkscriptio',
    OIDC_RP_CLIENT_SECRET='test-secret',
    OIDC_ALLOW_INSECURE_HTTP=True,
    OIDC_EXPECTED_TENANT_ID='',
)
class KeycloakEndToEndTests(StaticLiveServerTestCase):
    port = 8765

    def setUp(self):
        cache.clear()
        site = SiteSettings.get()
        site.sso_enabled = True
        site.sso_auto_create_users = True
        site.sso_allowed_group_ids = []
        site.sso_allowed_email_domains = []
        site.email_notifications_enabled = False
        site.save()
        self.browser = Browser()
        self.addCleanup(self.browser.close)

    @classmethod
    def tearDownClass(cls):
        # A request thread of the live server closes the database connection
        # it shares with the test when its client disconnects; let it finish
        # before the sharing ends ("DatabaseWrapper objects created in a
        # thread can only be used in that same thread").
        for thread in threading.enumerate():
            if thread.name.endswith('(process_request_thread)'):
                thread.join(timeout=5)
        super().tearDownClass()

    # -- helpers -------------------------------------------------------------

    def set_policy(self, groups=None, domains=None):
        site = SiteSettings.get()
        site.sso_allowed_group_ids = list(groups or [])
        site.sso_allowed_email_domains = list(domains or [])
        site.save(update_fields=['sso_allowed_group_ids', 'sso_allowed_email_domains'])

    def sign_in(self, username, password, browser=None):
        """Run the code flow; return the last response (after all redirects)."""
        browser = browser or self.browser
        page = browser.get(self.live_server_url + '/oidc/authenticate/', timeout=30)
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.url.startswith(ISSUER + '/'), page.url)
        match = FORM_ACTION.search(page.text) or FORM_ACTION_ANY.search(page.text)
        self.assertIsNotNone(match, 'no login form on the Keycloak page')
        action = unescape(match.group(1))
        return browser.post(
            action, data={'username': username, 'password': password, 'credentialId': ''},
            timeout=30,
        )

    def assert_on_app(self, response, url_name):
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.url.startswith(self.live_server_url + '/'), response.url)
        self.assertEqual(route(urlsplit(response.url).path), route(reverse(url_name)))

    @contextmanager
    def expect_created(self):
        """The first sign-in creates the account (and logs it)."""
        with self.assertLogs('inkscriptio', level='INFO') as logs:
            yield
        self.assertTrue(any('SSO: created new user' in line for line in logs.output), logs.output)

    @contextmanager
    def expect_refused(self, reason):
        """The access policy refuses the sign-in for the given reason."""
        with self.assertLogs('inkscriptio', level='WARNING') as logs, \
                self.assertLogs('mozilla_django_oidc', level='WARNING'):
            yield
        self.assertTrue(any('refused: %s ' % reason in line for line in logs.output), logs.output)

    def session_store(self):
        key = self.browser.cookies.get('sessionid')
        self.assertTrue(key, 'no Django session cookie')
        return SessionStore(session_key=key)

    # -- tests ---------------------------------------------------------------

    def test_discovery_against_keycloak(self):
        metadata = get_provider_metadata(force=True)
        self.assertEqual(metadata['issuer'], ISSUER)
        for name in ('authorization_endpoint', 'token_endpoint', 'jwks_uri',
                     'userinfo_endpoint', 'end_session_endpoint'):
            self.assertTrue(metadata[name].startswith(ISSUER + '/'), name)
            self.assertEqual(urlsplit(metadata[name]).scheme, 'http', name)

    def test_member_signs_in(self):
        self.set_policy(groups=['transcribers'])
        with self.expect_created():
            response = self.sign_in('anna', 'anna-test-1')
        self.assert_on_app(response, 'core:dashboard')

        identity = UserIdentity.objects.get(issuer=ISSUER, provider='oidc')
        self.assertIn('transcribers', identity.groups)
        self.assertEqual(identity.user.email, 'anna@example.com')
        success = AuditEvent.objects.filter(event_type=AuditEvent.EventType.SSO_LOGIN_SUCCESS)
        self.assertEqual(success.count(), 1)
        self.assertEqual(success.get().details['provider'], 'localhost')

    def test_non_member_refused(self):
        self.set_policy(groups=['transcribers'])
        with self.expect_refused('group_not_allowed'):
            response = self.sign_in('karel', 'karel-test-1')
        self.assert_on_app(response, 'accounts:login')

        self.assertFalse(User.objects.filter(email='karel@other.test').exists())
        failed = AuditEvent.objects.filter(event_type=AuditEvent.EventType.SSO_LOGIN_FAILED)
        self.assertEqual([e.details.get('reason') for e in failed], ['not_allowed'])
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.SSO_LOGIN_SUCCESS).exists())

    def test_domain_restriction(self):
        self.set_policy(domains=['example.com'])
        with self.expect_created():
            self.assert_on_app(self.sign_in('anna', 'anna-test-1'), 'core:dashboard')
        self.assertTrue(User.objects.filter(email='anna@example.com').exists())

        karel = Browser()
        self.addCleanup(karel.close)
        with self.expect_refused('domain_not_allowed'):
            response = self.sign_in('karel', 'karel-test-1', browser=karel)
        self.assert_on_app(response, 'accounts:login')
        self.assertFalse(User.objects.filter(email='karel@other.test').exists())
        failed = AuditEvent.objects.filter(event_type=AuditEvent.EventType.SSO_LOGIN_FAILED)
        self.assertEqual([e.details.get('reason') for e in failed], ['not_allowed'])

    def test_removed_member_is_signed_out(self):
        self.set_policy(groups=['transcribers'])
        with self.expect_created():
            self.assert_on_app(self.sign_in('anna', 'anna-test-1'), 'core:dashboard')

        self.set_policy(groups=['other-group'])
        store = self.session_store()
        store['oidc_id_token_expiration'] = 0
        store.save()

        dashboard = self.live_server_url + reverse('core:dashboard')
        with self.expect_refused('group_not_allowed'):
            response = self.browser.get(dashboard, timeout=30)
        # Bounced through Keycloak (prompt=none) and back to the callback.
        self.assertTrue(any(r.url.startswith(ISSUER + '/') for r in response.history))
        self.assert_on_app(response, 'accounts:login')

        again = self.browser.get(dashboard, allow_redirects=False, timeout=30)
        self.assertEqual(again.status_code, 302)
        self.assertEqual(route(urlsplit(again.headers['Location']).path), route(reverse('accounts:login')))

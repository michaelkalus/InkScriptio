from unittest import mock

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from accounts import oidc_discovery
from accounts.oidc_discovery import (
    DiscoveryError,
    get_provider_metadata,
    issuer_host,
    sso_configured,
)

ISSUER = 'https://idp.example.com/realms/acme'
WELL_KNOWN = ISSUER + '/.well-known/openid-configuration'


def make_doc(**overrides):
    doc = {
        'issuer': ISSUER,
        'authorization_endpoint': ISSUER + '/protocol/openid-connect/auth',
        'token_endpoint': ISSUER + '/protocol/openid-connect/token',
        'jwks_uri': ISSUER + '/protocol/openid-connect/certs',
        'userinfo_endpoint': ISSUER + '/protocol/openid-connect/userinfo',
        'end_session_endpoint': ISSUER + '/protocol/openid-connect/logout',
    }
    doc.update(overrides)
    return doc


def make_response(doc=None, status=200, json_exc=None):
    resp = mock.Mock()
    resp.status_code = status
    if json_exc is not None:
        resp.json.side_effect = json_exc
    else:
        resp.json.return_value = make_doc() if doc is None else doc
    return resp


@override_settings(
    OIDC_ISSUER=ISSUER,
    OIDC_RP_CLIENT_ID='c',
    OIDC_RP_CLIENT_SECRET='s',
    OIDC_ALLOW_INSECURE_HTTP=False,
)
class DiscoveryTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        patcher = mock.patch('accounts.oidc_discovery.requests.get')
        self.get = patcher.start()
        self.addCleanup(patcher.stop)
        self.get.return_value = make_response()
        log = mock.patch('accounts.oidc_discovery.logger')
        log.start()
        self.addCleanup(log.stop)

    def _expire_fresh(self):
        cache.delete(oidc_discovery._key('fresh', ISSUER))

    def test_fetches_well_known_url(self):
        get_provider_metadata()
        self.assertEqual(self.get.call_args.args[0], WELL_KNOWN)
        self.assertEqual(self.get.call_args.kwargs['timeout'], 5)

    def test_result_is_cached_for_an_hour(self):
        get_provider_metadata()
        get_provider_metadata()
        self.assertEqual(self.get.call_count, 1)
        fake = mock.MagicMock()
        fake.get.return_value = None
        with mock.patch('accounts.oidc_discovery.cache', fake):
            get_provider_metadata()
        timeouts = [c.kwargs.get('timeout', c.args[2] if len(c.args) > 2 else None)
                    for c in fake.set.call_args_list]
        self.assertIn(3600, timeouts)

    def test_issuer_trailing_slash_tolerated(self):
        self.get.return_value = make_response(make_doc(issuer=ISSUER + '/'))
        self.assertEqual(get_provider_metadata()['issuer'], ISSUER + '/')

    def test_issuer_mismatch_refused(self):
        self.get.return_value = make_response(make_doc(issuer='https://evil.example.com'))
        with self.assertRaisesMessage(DiscoveryError, 'issuer_mismatch'):
            get_provider_metadata()

    def test_missing_endpoint_refused(self):
        doc = make_doc()
        del doc['jwks_uri']
        self.get.return_value = make_response(doc)
        with self.assertRaisesMessage(DiscoveryError, 'invalid_document'):
            get_provider_metadata()

    def test_http_endpoint_refused(self):
        self.get.return_value = make_response(make_doc(token_endpoint='http://idp.example.com/token'))
        with self.assertRaisesMessage(DiscoveryError, 'insecure_endpoint'):
            get_provider_metadata()

    def test_http_optional_endpoint_refused(self):
        self.get.return_value = make_response(make_doc(userinfo_endpoint='http://idp.example.com/ui'))
        with self.assertRaisesMessage(DiscoveryError, 'insecure_endpoint'):
            get_provider_metadata()

    @override_settings(OIDC_ALLOW_INSECURE_HTTP=True)
    def test_http_allowed_with_flag(self):
        self.get.return_value = make_response(make_doc(token_endpoint='http://idp.example.com/token'))
        self.assertEqual(get_provider_metadata()['token_endpoint'], 'http://idp.example.com/token')

    def test_html_or_array_body_refused(self):
        self.get.return_value = make_response(json_exc=ValueError('no json'))
        with self.assertRaisesMessage(DiscoveryError, 'invalid_document'):
            get_provider_metadata()
        self.get.return_value = make_response([])
        with self.assertRaisesMessage(DiscoveryError, 'invalid_document'):
            get_provider_metadata(force=True)

    def test_redirect_is_not_followed(self):
        self.get.return_value = make_response(status=302)
        with self.assertRaisesMessage(DiscoveryError, 'unreachable'):
            get_provider_metadata()
        self.assertIs(self.get.call_args.kwargs['allow_redirects'], False)

    def test_connection_error(self):
        self.get.side_effect = requests.ConnectionError('boom')
        with self.assertRaisesMessage(DiscoveryError, 'unreachable'):
            get_provider_metadata()

    def test_failure_cached_60s(self):
        self.get.side_effect = requests.ConnectionError('boom')
        with self.assertRaises(DiscoveryError):
            get_provider_metadata()
        with self.assertRaisesMessage(DiscoveryError, 'unreachable'):
            get_provider_metadata()
        self.assertEqual(self.get.call_count, 1)
        fake = mock.MagicMock()
        fake.get.return_value = None
        with mock.patch('accounts.oidc_discovery.cache', fake):
            with self.assertRaises(DiscoveryError):
                get_provider_metadata()
        timeouts = [c.kwargs.get('timeout', c.args[2] if len(c.args) > 2 else None)
                    for c in fake.set.call_args_list]
        self.assertIn(60, timeouts)

    def test_stale_copy_used_when_refresh_fails(self):
        first = get_provider_metadata()
        self._expire_fresh()
        self.get.side_effect = requests.Timeout('slow')
        self.assertEqual(get_provider_metadata(), first)

    def test_cached_failure_does_not_hide_stale_copy(self):
        first = get_provider_metadata()
        self._expire_fresh()
        self.get.side_effect = requests.Timeout('slow')
        get_provider_metadata()
        calls = self.get.call_count
        self.assertEqual(get_provider_metadata(), first)
        self.assertEqual(self.get.call_count, calls)

    def test_stale_copy_not_used_for_bad_document(self):
        get_provider_metadata()
        cases = (
            (make_doc(issuer='https://evil.example.com'), 'issuer_mismatch'),
            ([], 'invalid_document'),
        )
        for bad, code in cases:
            self._expire_fresh()
            cache.delete(oidc_discovery._key('fail', ISSUER))
            self.get.return_value = make_response(bad)
            with self.assertRaisesMessage(DiscoveryError, code):
                get_provider_metadata()

    def test_non_200_falls_back_to_stale_copy(self):
        first = get_provider_metadata()
        self._expire_fresh()
        self.get.return_value = make_response(status=503)
        self.assertEqual(get_provider_metadata(), first)

    def test_cached_invalid_failure_not_bridged_by_stale_copy(self):
        get_provider_metadata()
        self._expire_fresh()
        self.get.return_value = make_response([])
        with self.assertRaisesMessage(DiscoveryError, 'invalid_document'):
            get_provider_metadata()
        calls = self.get.call_count
        with self.assertRaisesMessage(DiscoveryError, 'invalid_document'):
            get_provider_metadata()
        self.assertEqual(self.get.call_count, calls)

    def test_failed_forced_fetch_does_not_cache_a_failure(self):
        self.get.side_effect = requests.ConnectionError('down')
        with self.assertRaisesMessage(DiscoveryError, 'unreachable'):
            get_provider_metadata(force=True)
        self.assertEqual(self.get.call_count, 1)
        self.get.side_effect = None
        self.get.return_value = make_response()
        self.assertEqual(get_provider_metadata()['issuer'], ISSUER)
        self.assertEqual(self.get.call_count, 2)

    def test_force_never_returns_stale_copy(self):
        first = get_provider_metadata()
        self.get.side_effect = requests.ConnectionError('down')
        with self.assertRaisesMessage(DiscoveryError, 'unreachable'):
            get_provider_metadata(force=True)
        self._expire_fresh()
        self.assertEqual(get_provider_metadata(), first)

    def test_errors_do_not_chain_provider_text(self):
        self.get.side_effect = requests.ConnectionError('secret-url')
        with self.assertRaises(DiscoveryError) as ctx:
            get_provider_metadata()
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)
        self.get.side_effect = None
        self.get.return_value = make_response(json_exc=ValueError('secret-body'))
        with self.assertRaises(DiscoveryError) as ctx:
            get_provider_metadata(force=True)
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)

    def test_endpoint_without_host_refused(self):
        self.get.return_value = make_response(make_doc(token_endpoint='https://:443/x'))
        with self.assertRaisesMessage(DiscoveryError, 'invalid_document'):
            get_provider_metadata()

    @override_settings(OIDC_ISSUER='https:///x')
    def test_issuer_without_host_refused_before_fetch(self):
        with self.assertRaises(DiscoveryError):
            get_provider_metadata()
        self.get.assert_not_called()

    def test_stale_copy_lives_24h(self):
        fake = mock.MagicMock()
        fake.get.return_value = None
        with mock.patch('accounts.oidc_discovery.cache', fake):
            get_provider_metadata()
        timeouts = [c.kwargs.get('timeout', c.args[2] if len(c.args) > 2 else None)
                    for c in fake.set.call_args_list]
        self.assertIn(86400, timeouts)

    def test_cached_copy_revalidated_under_current_policy(self):
        self.get.return_value = make_response(make_doc(token_endpoint='http://idp.example.com/token'))
        with override_settings(OIDC_ALLOW_INSECURE_HTTP=True):
            get_provider_metadata()
        calls = self.get.call_count
        with self.assertRaisesMessage(DiscoveryError, 'insecure_endpoint'):
            get_provider_metadata()
        self.assertEqual(self.get.call_count, calls)
        self._expire_fresh()
        self.get.side_effect = requests.ConnectionError('down')
        with self.assertRaisesMessage(DiscoveryError, 'insecure_endpoint'):
            get_provider_metadata()

    @override_settings(OIDC_ISSUER='http://idp.example.com/realms/acme')
    def test_insecure_issuer_refused_before_fetch(self):
        with self.assertRaisesMessage(DiscoveryError, 'insecure_endpoint'):
            get_provider_metadata()
        self.get.assert_not_called()

    def test_authorization_endpoint_with_query_refused(self):
        self.get.return_value = make_response(make_doc(authorization_endpoint=ISSUER + '/auth?x=1'))
        with self.assertRaisesMessage(DiscoveryError, 'invalid_document'):
            get_provider_metadata()

    def test_force_bypasses_caches(self):
        get_provider_metadata()
        get_provider_metadata(force=True)
        self.assertEqual(self.get.call_count, 2)
        self.get.side_effect = requests.ConnectionError('boom')
        self._expire_fresh()
        cache.delete(oidc_discovery._key('stale', ISSUER))
        with self.assertRaises(DiscoveryError):
            get_provider_metadata()
        self.get.side_effect = None
        count = self.get.call_count
        get_provider_metadata(force=True)
        self.assertEqual(self.get.call_count, count + 1)

    @override_settings(OIDC_ISSUER='')
    def test_not_configured(self):
        with self.assertRaisesMessage(DiscoveryError, 'not_configured'):
            get_provider_metadata()
        self.get.assert_not_called()

    def test_sso_configured_and_host(self):
        self.assertTrue(sso_configured())
        self.assertEqual(issuer_host(), 'idp.example.com')
        with override_settings(OIDC_RP_CLIENT_SECRET=''):
            self.assertFalse(sso_configured())
        with override_settings(OIDC_ISSUER=''):
            self.assertEqual(issuer_host(), '')

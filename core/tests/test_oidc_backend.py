"""The OIDC backend resolves its endpoints by discovery, validates the ID token
and gives every failed sign-in a fixed reason code."""
import json
import logging
import time
from datetime import timedelta
from unittest import mock

import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth.models import AnonymousUser, User
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.exceptions import SuspiciousOperation
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from josepy import RS256, JWKRSA, JWS

from accounts.models import AuditEvent, UserIdentity
from accounts.oidc import InkscriptioOIDCBackend
from accounts.oidc_discovery import DiscoveryError
from core.models import SiteSettings

ISS = 'https://idp.example.com/realms/acme'
META = {
    'issuer': ISS,
    'authorization_endpoint': ISS + '/auth',
    'token_endpoint': ISS + '/token',
    'jwks_uri': ISS + '/certs',
    'userinfo_endpoint': ISS + '/userinfo',
}

_KEY = JWKRSA(key=rsa.generate_private_key(public_exponent=65537, key_size=2048))
JWKS = {'keys': [dict(_KEY.public_key().to_partial_json(), kid='k1', alg='RS256', use='sig')]}

PARENT = 'mozilla_django_oidc.auth.OIDCAuthenticationBackend'
FAILED = AuditEvent.EventType.SSO_LOGIN_FAILED
SUCCESS = AuditEvent.EventType.SSO_LOGIN_SUCCESS


def id_token_claims(**overrides):
    claims = {
        'iss': ISS, 'sub': 's', 'aud': 'client', 'exp': int(time.time()) + 300,
        'nonce': 'n', 'email': 'p@x.example', 'given_name': 'Petra',
    }
    claims.update(overrides)
    return claims


def sign(claims):
    jws = JWS.sign(json.dumps(claims).encode('utf-8'), key=_KEY, alg=RS256, kid='k1',
                   protect=frozenset(['alg', 'kid']))
    return jws.to_compact().decode('ascii')


def unsigned_jws():
    """Parses as a compact JWS, but the signature is junk."""
    import base64

    def b64(data):
        return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')
    header = b64(json.dumps({'alg': 'RS256', 'kid': 'k1'}).encode())
    return '%s.%s.%s' % (header, b64(json.dumps(id_token_claims()).encode()), b64(b'junk'))


def response(body, status=200):
    resp = mock.Mock()
    resp.status_code = status
    resp.url = 'https://idp.example.com/x'
    resp.text = 'body: secret-body'
    resp.json.return_value = body
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError('body: secret-body', response=resp)
    else:
        resp.raise_for_status.return_value = None
    return resp


def http_error(status=None, text='body: secret-body'):
    resp = None
    if status is not None:
        resp = mock.Mock()
        resp.status_code = status
    return requests.HTTPError(text, response=resp)


def real_response(content, status=200, content_type='application/json'):
    """A real requests.Response, so .json() fails the way requests fails."""
    resp = requests.Response()
    resp.status_code = status
    resp._content = content
    resp.headers['Content-Type'] = content_type
    resp.url = 'https://idp.example.com/x'
    resp.encoding = 'utf-8'
    return resp


MAINTENANCE = b'<html><body>Down for maintenance secret-body</body></html>'


@override_settings(
    OIDC_ISSUER=ISS, OIDC_RP_CLIENT_ID='client', OIDC_RP_CLIENT_SECRET='secret',
    OIDC_RP_SIGN_ALGO='RS256', OIDC_EXPECTED_TENANT_ID='',
    OIDC_EMAIL_CLAIM='email', OIDC_GROUPS_CLAIM='groups', OIDC_ALLOW_INSECURE_HTTP=False,
)
class OidcBackendTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.sso_enabled = True
        site.sso_auto_create_users = True
        site.sso_allowed_group_ids = []
        site.email_notifications_enabled = False
        site.save()
        self.meta = dict(META)
        patcher = mock.patch('accounts.oidc.get_provider_metadata', side_effect=lambda force=False: self.meta)
        self.metadata = patcher.start()
        self.addCleanup(patcher.stop)
        # Failed sign-ins are logged on purpose; keep the test output clean.
        for name in ('inkscriptio', 'mozilla_django_oidc'):
            log = logging.getLogger(name)
            self.enterContext(mock.patch.object(log, 'handlers', [logging.NullHandler()]))
            self.enterContext(mock.patch.object(log, 'propagate', False))

    # --- helpers ---

    def make_request(self, path='/oidc/callback/?code=c&state=s', user=None):
        request = RequestFactory().get(path)
        SessionMiddleware(lambda r: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        request.user = user or AnonymousUser()
        return request

    def authenticate(self, request=None):
        request = request or self.make_request()
        user = InkscriptioOIDCBackend().authenticate(request, nonce='n', code_verifier='v')
        return user, request

    def flow(self, id_token=None, jwks=None, userinfo=None, token_status=200, request=None):
        """Run the real authenticate() against a faked provider."""
        token_body = {'id_token': id_token if id_token is not None else sign(id_token_claims()),
                      'access_token': 'a'}
        jwks = JWKS if jwks is None else jwks
        userinfo = {'sub': 's', 'email': 'p@x.example'} if userinfo is None else userinfo

        def get(url, **kwargs):
            if url == META['jwks_uri']:
                return response(jwks)
            if url == META['userinfo_endpoint']:
                return response(userinfo)
            raise AssertionError('unexpected GET %s' % url)

        with mock.patch('requests.post', return_value=response(token_body, token_status)), \
                mock.patch('requests.get', side_effect=get):
            return self.authenticate(request)

    def reason(self, request):
        return getattr(request, 'oidc_failure_reason', None)

    def message_texts(self, request):
        return [str(m) for m in get_messages(request)]

    # --- construction and endpoints ---

    def test_constructing_backend_makes_no_calls(self):
        self.metadata.side_effect = AssertionError('metadata read in __init__')
        with mock.patch('requests.get', side_effect=AssertionError('GET')) as get, \
                mock.patch('requests.post', side_effect=AssertionError('POST')) as post:
            InkscriptioOIDCBackend()
        get.assert_not_called()
        post.assert_not_called()
        self.metadata.assert_not_called()

    def test_endpoints_come_from_metadata(self):
        backend = InkscriptioOIDCBackend()
        with mock.patch('requests.post', return_value=response({'id_token': 'x'})) as post:
            backend.get_token({'client_id': 'client', 'client_secret': 'secret', 'code': 'c'})
        self.assertEqual(post.call_args[0][0], META['token_endpoint'])
        self.assertEqual(backend.OIDC_OP_JWKS_ENDPOINT, META['jwks_uri'])
        self.assertEqual(backend.OIDC_OP_USER_ENDPOINT, META['userinfo_endpoint'])

    # --- ID token validation ---

    def test_verify_token_checks_issuer_and_audience(self):
        backend = InkscriptioOIDCBackend()
        bad = (
            id_token_claims(iss='https://evil'),
            id_token_claims(aud='other'),
            id_token_claims(exp=int(time.time()) - 3600),
        )
        for payload in bad:
            with self.subTest(payload=payload):
                with mock.patch(PARENT + '.verify_token', return_value=payload):
                    with self.assertRaises(SuspiciousOperation):
                        backend.verify_token('token', nonce='n')
        good = id_token_claims()
        with mock.patch(PARENT + '.verify_token', return_value=good):
            self.assertEqual(backend.verify_token('token', nonce='n'), good)

    def test_iss_compared_with_document_issuer(self):
        self.meta['issuer'] = ISS + '/'
        payload = id_token_claims(iss=ISS + '/')
        with mock.patch(PARENT + '.verify_token', return_value=payload):
            self.assertEqual(InkscriptioOIDCBackend().verify_token('token', nonce='n'), payload)

    # --- userinfo ---

    def test_userinfo_fills_gaps_only(self):
        userinfo = {'email': 'u@x', 'given_name': 'U', 'sub': 's'}
        with mock.patch('requests.get', return_value=response(userinfo)):
            result = InkscriptioOIDCBackend().get_userinfo('a', 'i', {'sub': 's', 'email': 'p@x'})
        self.assertEqual(result['sub'], 's')
        self.assertEqual(result['email'], 'p@x')
        self.assertEqual(result['given_name'], 'U')

    def test_userinfo_for_another_subject_refused(self):
        user, request = self.flow(userinfo={'sub': 'evil', 'email': 'evil@x.example'})
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'token_invalid')
        self.assertFalse(User.objects.exists())
        self.assertFalse(UserIdentity.objects.exists())
        self.assertEqual(AuditEvent.objects.get(event_type=FAILED).details['reason'], 'token_invalid')

    def test_no_userinfo_endpoint_uses_id_token(self):
        del self.meta['userinfo_endpoint']
        payload = id_token_claims()
        backend = InkscriptioOIDCBackend()
        with mock.patch('requests.get') as get:
            result = backend.get_userinfo('a', 'i', payload)
        get.assert_not_called()
        self.assertEqual(result, payload)
        self.assertIsNot(result, payload)
        self.assertEqual(backend.OIDC_OP_USER_ENDPOINT, '')

    # --- token endpoint authentication ---

    def test_basic_auth_when_post_not_supported(self):
        cases = (
            (['client_secret_basic'], True),
            (['client_secret_post', 'client_secret_basic'], False),
            (None, False),
        )
        for methods, basic in cases:
            with self.subTest(methods=methods):
                self.meta = dict(META)
                if methods is not None:
                    self.meta['token_endpoint_auth_methods_supported'] = methods
                with mock.patch('requests.post', return_value=response({'id_token': 'x'})) as post:
                    InkscriptioOIDCBackend().get_token(
                        {'client_id': 'client', 'client_secret': 'secret', 'code': 'c'})
                kwargs = post.call_args[1]
                if basic:
                    self.assertIsNotNone(kwargs['auth'])
                    self.assertNotIn('client_secret', kwargs['data'])
                else:
                    self.assertIsNone(kwargs['auth'])
                    self.assertEqual(kwargs['data']['client_secret'], 'secret')

    # --- malformed and refused provider answers ---

    def test_malformed_provider_answers(self):
        cases = (
            ('id_token not a JWS', {'id_token': 'not-a-jws'}),
            ('JWKS without keys', {'id_token': unsigned_jws(), 'jwks': {}}),
            ('userinfo is a list', {'userinfo': ['s', 'p@x.example']}),
        )
        for label, kwargs in cases:
            with self.subTest(label):
                user, request = self.flow(**kwargs)
                self.assertIsNone(user)
                self.assertEqual(self.reason(request), 'token_invalid')
        self.assertFalse(User.objects.exists())

    def test_token_endpoint_4xx_is_a_refusal(self):
        for status, reason in ((400, 'token_invalid'), (401, 'token_invalid'), (429, 'provider_http_error'),
                               (503, 'provider_http_error')):
            with self.subTest(status=status):
                user, request = self.flow(token_status=status)
                self.assertIsNone(user)
                self.assertEqual(self.reason(request), reason)

    def test_userinfo_4xx_is_a_refusal(self):
        for status, reason in ((401, 'token_invalid'), (429, 'provider_http_error'),
                               (502, 'provider_http_error')):
            with self.subTest(status=status):
                def get(url, **kwargs):
                    return response(JWKS) if url == META['jwks_uri'] else response({}, status)
                token_body = {'id_token': sign(id_token_claims()), 'access_token': 'a'}
                with mock.patch('requests.post', return_value=response(token_body)), \
                        mock.patch('requests.get', side_effect=get):
                    user, request = self.authenticate()
                self.assertIsNone(user)
                self.assertEqual(self.reason(request), reason)

    def test_token_endpoint_html_answer_is_an_outage(self):
        with mock.patch('requests.post', return_value=real_response(MAINTENANCE, content_type='text/html')), \
                mock.patch('requests.get', side_effect=AssertionError('GET')):
            user, request = self.authenticate()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'provider_http_error')

    def test_userinfo_html_answer_is_an_outage(self):
        def get(url, **kwargs):
            if url == META['jwks_uri']:
                return response(JWKS)
            return real_response(MAINTENANCE, content_type='text/html')
        token_body = {'id_token': sign(id_token_claims()), 'access_token': 'a'}
        with mock.patch('requests.post', return_value=response(token_body)), \
                mock.patch('requests.get', side_effect=get):
            user, request = self.authenticate()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'provider_http_error')
        self.assertFalse(User.objects.exists())

    def test_unclassified_request_exception_is_an_outage(self):
        errors = (requests.exceptions.ChunkedEncodingError('cut'), requests.exceptions.ContentDecodingError('gz'))
        for exc in errors:
            with self.subTest(exc=type(exc).__name__):
                with mock.patch('requests.post', side_effect=exc):
                    user, request = self.authenticate()
                self.assertIsNone(user)
                self.assertEqual(self.reason(request), 'provider_http_error')

    def test_oauth_error_answer_stays_a_refusal(self):
        body = b'{"error": "invalid_grant", "error_description": "Code expired"}'
        with mock.patch('requests.post', return_value=real_response(body, status=400)):
            user, request = self.authenticate()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'token_invalid')

    def test_wrong_audience_logs_the_check_code(self):
        id_token = sign(id_token_claims(aud='other'))
        with self.assertLogs('inkscriptio', level='ERROR') as logs:
            user, request = self.flow(id_token=id_token)
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'token_invalid')
        output = '\n'.join(logs.output)
        self.assertIn('token_invalid', output)
        self.assertIn('check=aud', output)
        for part in id_token.split('.'):
            self.assertNotIn(part, output)
        self.assertNotIn('p@x.example', output)
        self.assertNotIn('other', output)
        self.assertEqual(AuditEvent.objects.get(event_type=FAILED).details,
                         {'provider': 'idp.example.com', 'reason': 'token_invalid'})

    def test_userinfo_subject_mismatch_logs_the_check_code(self):
        with self.assertLogs('inkscriptio', level='ERROR') as logs:
            self.flow(userinfo={'sub': 'evil', 'email': 'evil@x.example'})
        output = '\n'.join(logs.output)
        self.assertIn('check=userinfo', output)
        self.assertNotIn('evil', output)

    def test_library_refusal_text_is_not_logged(self):
        """Only our own checks carry a fixed code; library text stays out."""
        for text in ('JWT Nonce verification failed. secret-claim', 'aud'):
            with self.subTest(text=text):
                with mock.patch(PARENT + '.verify_token', side_effect=SuspiciousOperation(text)), \
                        self.assertLogs('inkscriptio', level='ERROR') as logs:
                    user, request = self.flow()
                output = '\n'.join(logs.output)
                self.assertIsNone(user)
                self.assertIn('SuspiciousOperation', output)
                self.assertNotIn('secret-claim', output)
                self.assertNotIn('check=', output)

    def test_bad_signature_is_token_invalid(self):
        user, request = self.flow(id_token=unsigned_jws())
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'token_invalid')

    # --- success and inactive accounts ---

    def test_last_login_updated_on_success(self):
        user, request = self.flow()
        self.assertIsNotNone(user)
        user.refresh_from_db()
        self.assertGreater(user.last_login, timezone.now() - timedelta(minutes=1))
        self.assertFalse(hasattr(request, 'oidc_failure_reason'))
        event = AuditEvent.objects.get(event_type=SUCCESS)
        self.assertEqual(event.details, {'provider': 'idp.example.com', 'email': 'p@x.example'})
        self.assertFalse(AuditEvent.objects.filter(event_type=FAILED).exists())
        self.assertEqual(len(self.message_texts(request)), 1)

    def test_inactive_user_is_not_a_success(self):
        inactive = User.objects.create_user('gone', 'gone@x.example', 'pw-gone-1234')
        inactive.is_active = False
        inactive.last_login = timezone.now() - timedelta(days=30)
        inactive.save(update_fields=['is_active', 'last_login'])
        before = inactive.last_login
        with mock.patch.object(InkscriptioOIDCBackend, 'get_or_create_user', return_value=inactive):
            user, request = self.flow()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'not_allowed')
        self.assertFalse(AuditEvent.objects.filter(event_type=SUCCESS).exists())
        inactive.refresh_from_db()
        self.assertEqual(inactive.last_login, before)

    # --- reasons ---

    def test_reason_discovery(self):
        self.metadata.side_effect = DiscoveryError('unreachable')
        user, request = self.authenticate()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'discovery_unavailable')
        self.assertEqual(AuditEvent.objects.get(event_type=FAILED).details,
                         {'provider': 'idp.example.com', 'reason': 'discovery_unavailable'})
        self.assertIn('configuration error', self.message_texts(request)[0])

    def test_reason_provider_on_http_and_timeout(self):
        errors = (http_error(502), http_error(429), requests.Timeout('t'), requests.ConnectionError('c'))
        for exc in errors:
            with self.subTest(exc=type(exc).__name__):
                with mock.patch.object(InkscriptioOIDCBackend, 'get_token', side_effect=exc):
                    user, request = self.authenticate()
                self.assertIsNone(user)
                self.assertEqual(self.reason(request), 'provider_http_error')
                self.assertIn('configuration error', self.message_texts(request)[0])

    def test_http_error_without_response_is_token_invalid(self):
        """Without a status code the failure cannot be told apart: fail closed."""
        with mock.patch.object(InkscriptioOIDCBackend, 'get_token', side_effect=http_error()):
            user, request = self.authenticate()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'token_invalid')

    def test_reason_token_invalid(self):
        with mock.patch.object(InkscriptioOIDCBackend, 'get_token',
                               return_value={'id_token': 'x', 'access_token': 'a'}), \
                mock.patch.object(InkscriptioOIDCBackend, 'verify_token',
                                  side_effect=SuspiciousOperation('nonce')):
            user, request = self.authenticate()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'token_invalid')
        self.assertIn('may not have access', self.message_texts(request)[0])

    def test_reason_not_allowed(self):
        with mock.patch.object(InkscriptioOIDCBackend, 'get_or_create_user', return_value=None):
            user, request = self.flow()
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'not_allowed')
        self.assertEqual(AuditEvent.objects.get(event_type=FAILED).details,
                         {'provider': 'idp.example.com', 'reason': 'not_allowed'})
        self.assertIn('may not have access', self.message_texts(request)[0])

    def test_audit_details_have_no_exception_text(self):
        exc = http_error(502)
        with mock.patch.object(InkscriptioOIDCBackend, 'get_token', side_effect=exc), \
                self.assertLogs('inkscriptio', level='ERROR') as logs:
            self.authenticate()
        event = AuditEvent.objects.get(event_type=FAILED)
        self.assertEqual(event.details, {'provider': 'idp.example.com', 'reason': 'provider_http_error'})
        self.assertNotIn('secret-body', '\n'.join(logs.output))
        self.assertIn('HTTPError', '\n'.join(logs.output))

    def test_no_email_address_in_log_lines(self):
        site = SiteSettings.get()
        site.email_notifications_enabled = True
        site.sso_admin_notification_enabled = True
        site.save()
        with override_settings(EMAIL_HOST='smtp.example.com'), \
                mock.patch('core.notifications.send_notification_email.delay', side_effect=RuntimeError('x')), \
                mock.patch('django.db.transaction.on_commit', side_effect=RuntimeError('p@x.example')), \
                self.assertLogs('inkscriptio', level='INFO') as logs:
            user, _ = self.flow()                                            # created
            self.flow(id_token=sign(id_token_claims(given_name='Petra2')))  # updated
            site.sso_allowed_group_ids = ['g-none']
            site.save()
            self.flow()                                                      # refused by policy
            site.sso_allowed_group_ids = []
            site.sso_auto_create_users = False
            site.save()
            self.flow(id_token=sign(id_token_claims(sub='s2', email='q@x.example')),
                      userinfo={'sub': 's2'})                                # auto-create disabled
        output = '\n'.join(logs.output)
        self.assertIsNotNone(user)
        self.assertNotIn('p@x.example', output)
        self.assertNotIn('q@x.example', output)
        self.assertIn('user_id=%s' % user.pk, output)

    def test_password_login_sets_no_reason(self):
        request = self.make_request('/en/accounts/login/')
        user = InkscriptioOIDCBackend().authenticate(request, username='someone', password='pw')
        self.assertIsNone(user)
        self.assertFalse(hasattr(request, 'oidc_failure_reason'))
        self.assertFalse(AuditEvent.objects.exists())
        self.metadata.assert_not_called()

    # --- silent refresh ---

    def test_no_flash_message_on_refresh_failure(self):
        signed_in = User.objects.create_user('anna', 'anna@x.example', 'pw-anna-1234')
        request = self.make_request(user=signed_in)
        with mock.patch.object(InkscriptioOIDCBackend, 'get_token', side_effect=requests.ConnectionError('c')):
            user, request = self.authenticate(request)
        self.assertIsNone(user)
        self.assertEqual(self.reason(request), 'provider_http_error')
        self.assertEqual(self.message_texts(request), [])

    def test_no_flash_message_on_refresh_success(self):
        user, _ = self.flow()
        request = self.make_request(user=user)
        again, request = self.flow(request=request)
        self.assertEqual(again.pk, user.pk)
        self.assertEqual(self.message_texts(request), [])

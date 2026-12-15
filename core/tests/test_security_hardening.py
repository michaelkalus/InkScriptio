"""Regression tests for the pre-release security hardening."""

import socket
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from core.consumers import LiveTranscriptionConsumer
from core.models import LiveSession, SiteSettings
from core.net_guard import UnsafeURLError, assert_public_url
from core.sharepoint import is_sharepoint_url


def _resolves_to(address):
    return patch(
        'core.net_guard.socket.getaddrinfo',
        return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 80))],
    )


class NetGuardTest(TestCase):
    def test_rejects_non_http_schemes(self):
        for url in ('file:///etc/passwd', 'ftp://example.com/a.mp3', 'gopher://example.com/'):
            with self.subTest(url=url), self.assertRaises(UnsafeURLError):
                assert_public_url(url)

    def test_rejects_internal_addresses(self):
        for address in ('127.0.0.1', '10.0.0.5', '172.17.0.2', '192.168.1.10',
                        '169.254.169.254', '0.0.0.0', '100.64.0.1'):
            with self.subTest(address=address), _resolves_to(address):
                with self.assertRaises(UnsafeURLError):
                    assert_public_url('http://recordings.example.com/a.mp3')

    def test_rejects_ipv6_loopback_and_mapped(self):
        for address in ('::1', '::ffff:127.0.0.1', 'fd00::1'):
            with self.subTest(address=address), patch(
                'core.net_guard.socket.getaddrinfo',
                return_value=[(socket.AF_INET6, socket.SOCK_STREAM, 6, '', (address, 80, 0, 0))],
            ):
                with self.assertRaises(UnsafeURLError):
                    assert_public_url('http://recordings.example.com/a.mp3')

    def test_allows_public_address(self):
        with _resolves_to('93.184.216.34'):
            assert_public_url('https://recordings.example.com/a.mp3')

    @override_settings(URL_DOWNLOAD_ALLOW_PRIVATE=True)
    def test_private_addresses_can_be_enabled(self):
        with _resolves_to('192.168.1.10'):
            assert_public_url('http://nas.local/a.mp3')

    def test_redirect_to_internal_address_is_blocked(self):
        """The guard runs for every hop, so a public URL cannot redirect inside."""
        from core.net_guard import guarded_session
        with _resolves_to('127.0.0.1'):
            with self.assertRaises(UnsafeURLError):
                guarded_session().get('http://localhost:11434/api/tags', timeout=1)

    def test_sharepoint_detection_uses_the_host(self):
        self.assertTrue(is_sharepoint_url('https://contoso.sharepoint.com/:v:/s/x'))
        self.assertTrue(is_sharepoint_url('https://1drv.ms/u/abc'))
        self.assertFalse(is_sharepoint_url('http://10.0.0.5/?x=sharepoint.com'))
        self.assertFalse(is_sharepoint_url('https://evil.example/contoso.sharepoint.com'))
        self.assertFalse(is_sharepoint_url('https://sharepoint.com.evil.example/a'))


class OpenRedirectTest(TestCase):
    def setUp(self):
        User.objects.create_user('alice', 'alice@example.com', 'pw-alice-1')

    def _login(self, next_url):
        return self.client.post(
            reverse('accounts:login') + f'?next={next_url}',
            {'username': 'alice', 'password': 'pw-alice-1'},
        )

    def test_external_next_is_ignored(self):
        for target in ('https://evil.example/', '//evil.example/', 'javascript:alert(1)'):
            with self.subTest(target=target):
                self.client.logout()
                response = self._login(target)
                self.assertEqual(response.status_code, 302)
                self.assertNotIn('evil.example', response['Location'])
                self.assertFalse(response['Location'].startswith('javascript'))

    def test_local_next_is_kept(self):
        response = self._login('/en/files/')
        self.assertEqual(response['Location'], '/en/files/')


class SecurityTxtTest(TestCase):
    def test_not_published_without_contact(self):
        self.assertEqual(self.client.get('/.well-known/security.txt').status_code, 404)

    @override_settings(SECURITY_CONTACT='mailto:security@example.com', SITE_URL='https://ink.example.com')
    def test_published_with_configured_contact(self):
        response = self.client.get('/.well-known/security.txt')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Contact: mailto:security@example.com', response.content)
        self.assertIn(b'Canonical: https://ink.example.com/.well-known/security.txt', response.content)


class UploadModelAllowlistTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('bob', 'bob@example.com', 'pw-bob-1')
        self.client.login(username='bob', password='pw-bob-1')
        site = SiteSettings.get()
        site.enabled_cloud_models = ['deepgram-nova3']
        site.save()

    def test_disabled_cloud_model_is_rejected_server_side(self):
        with patch('core.views.MediaFile.objects.create') as create:
            self.client.post(reverse('core:upload'), {
                'url': 'https://recordings.example.com/a.mp3',
                'language': 'cs',
                'processing_strategy': 'cloud_fast',
                'whisper_model': 'openai-whisper',
            })
        create.assert_not_called()

    def test_local_model_cannot_be_smuggled_as_cloud(self):
        with patch('core.views.MediaFile.objects.create') as create:
            self.client.post(reverse('core:upload'), {
                'url': 'https://recordings.example.com/a.mp3',
                'language': 'cs',
                'processing_strategy': 'local_secure',
                'whisper_model': 'openai-whisper',
            })
        create.assert_not_called()


@override_settings(CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}})
class LiveSocketPolicyTest(TransactionTestCase):
    """The WebSocket must enforce secure mode and the model allowlist itself."""

    def setUp(self):
        self.user = User.objects.create_user('carol', 'carol@example.com', 'pw-carol-1')
        site = SiteSettings.get()
        site.live_streaming_enabled = True
        site.save()

    async def _start(self, message):
        communicator = WebsocketCommunicator(LiveTranscriptionConsumer.as_asgi(), '/ws/live-transcription/')
        communicator.scope['user'] = self.user
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.send_json_to(message)
        reply = await communicator.receive_json_from()
        await communicator.disconnect()
        return reply

    def test_cloud_start_denied_in_secure_mode(self):
        site = SiteSettings.get()
        site.secure_mode_transcription = True
        site.save()
        with patch('core.streaming.deepgram_engine.DeepgramStreamingEngine') as engine:
            reply = async_to_sync(self._start)(
                {'type': 'start', 'mode': 'live', 'strategy': 'cloud_fast', 'model': 'deepgram-nova3'})
        self.assertEqual(reply['type'], 'error')
        self.assertIn('secure mode', reply['message'])
        engine.assert_not_called()
        self.assertFalse(LiveSession.objects.filter(owner=self.user).exists())

    def test_default_start_never_selects_cloud(self):
        with patch('core.streaming.deepgram_engine.DeepgramStreamingEngine') as engine:
            reply = async_to_sync(self._start)({'type': 'start', 'mode': 'live'})
        self.assertEqual(reply['type'], 'error')
        engine.assert_not_called()

    def test_model_outside_allowlist_denied(self):
        site = SiteSettings.get()
        site.enabled_live_local_models = ['turbo']
        site.save()
        reply = async_to_sync(self._start)(
            {'type': 'start', 'mode': 'record', 'strategy': 'local_secure', 'model': 'large-v3'})
        self.assertEqual(reply['type'], 'error')
        self.assertFalse(LiveSession.objects.filter(owner=self.user).exists())

    def test_allowed_local_record_session_starts(self):
        reply = async_to_sync(self._start)(
            {'type': 'start', 'mode': 'record', 'strategy': 'local_secure', 'model': 'turbo', 'language': 'cs'})
        self.assertEqual(reply['type'], 'session_started')
        self.assertTrue(LiveSession.objects.filter(owner=self.user, strategy='local_secure').exists())


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
    OIDC_ISSUER='https://idp.example.com', OIDC_RP_CLIENT_ID='client', OIDC_RP_CLIENT_SECRET='secret',
    OIDC_MAX_UNCHECKED_SECONDS=4500,
)
class LiveSocketSsoDeadlineTest(TransactionTestCase):
    """An SSO session past the hard deadline cannot open the live socket."""

    def setUp(self):
        import logging
        log = logging.getLogger('core.consumers')
        self.enterContext(patch.object(log, 'handlers', [logging.NullHandler()]))
        self.enterContext(patch.object(log, 'propagate', False))
        self.user = User.objects.create_user('dave', 'dave@example.com', 'pw-dave-1')
        site = SiteSettings.get()
        site.live_streaming_enabled = True
        site.save()

    def _session(self, backend, validated_at):
        from django.contrib.sessions.backends.db import SessionStore
        session = SessionStore()
        session['_auth_user_id'] = str(self.user.pk)
        session['_auth_user_backend'] = backend
        session['oidc_validated_at'] = validated_at
        session.save()
        return session

    async def _connect(self, session):
        communicator = WebsocketCommunicator(LiveTranscriptionConsumer.as_asgi(), '/ws/live-transcription/')
        communicator.scope['user'] = self.user
        communicator.scope['session'] = session
        connected, code = await communicator.connect()
        if connected:
            await communicator.disconnect()
        return connected, code

    def test_past_deadline_is_closed_like_anonymous(self):
        import time
        session = self._session('accounts.oidc.InkscriptioOIDCBackend', time.time() - 4600)
        connected, code = async_to_sync(self._connect)(session)
        self.assertFalse(connected)
        self.assertEqual(code, 4001)
        self.assertFalse(LiveSession.objects.exists())
        # The consumer does not log the user out.
        self.assertIn('_auth_user_id', session.__class__(session.session_key).load())

    def test_inside_deadline_connects(self):
        import time
        session = self._session('accounts.oidc.InkscriptioOIDCBackend', time.time() - 1200)
        connected, _ = async_to_sync(self._connect)(session)
        self.assertTrue(connected)

    def test_password_session_connects(self):
        import time
        session = self._session('django.contrib.auth.backends.ModelBackend', time.time() - 9000)
        connected, _ = async_to_sync(self._connect)(session)
        self.assertTrue(connected)

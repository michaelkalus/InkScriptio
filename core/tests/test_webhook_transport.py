"""Signal body, signature and the guarded transport for automation webhooks.

The network is faked at two seams of core.automations.webhooks: `_new_socket`
(the TCP socket) and `_tls_context` (the TLS wrapper). DNS is faked with
patch('socket.getaddrinfo'). No test opens a real connection.
"""
import hashlib
import hmac
import json
import logging
import os
import socket
import ssl
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone as dt_timezone
from unittest import mock

from django.test import SimpleTestCase
from django.utils import translation

from core.automations import hosts, webhooks
from core.models import WebhookDelivery

PUBLIC_V4 = '93.184.216.34'
PUBLIC_V4_OTHER = '93.184.216.35'
PUBLIC_V6 = '2606:4700::1111'
PRIVATE_V4 = '10.0.0.5'

# Power Automate shaped URL (as in the Task 2.1 tests): explicit :443, long query
# with its own signature.
PA_PATH = ('/workflows/abc/triggers/manual/paths/invoke?api-version=2016-06-01&sp=%2Ftriggers'
           '%2Fmanual%2Frun&sv=1.0&sig=' + 'S3cr3tS1g' * 20)
PA_URL = 'https://prod-1.westeurope.logic.azure.com:443' + PA_PATH
PATTERNS = ['*.logic.azure.com', 'hook.eu2.make.com']
SECRET = 'signing-secret-value-1234567890'
BODY = b'{"event":"transcription.ready","delivery_id":"d"}'


def addrinfo(*ips):
    out = []
    for ip in ips:
        if ':' in ip:
            out.append((socket.AF_INET6, socket.SOCK_STREAM, 6, '', (ip, 443, 0, 0)))
        else:
            out.append((socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 443)))
    return out


class FakeNet:
    """Records what the transport does at the socket and TLS seams."""

    def __init__(self, response=b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok',
                 connect_error=None, tls_error=None, send_error=None):
        self.response = response
        self.connect_error = connect_error
        self.tls_error = tls_error
        self.send_error = send_error
        self.sockets = []          # FakeRawSocket per socket opened
        self.connects = []         # (family, sockaddr)
        self.server_hostnames = []
        self.sent = b''
        self.read_pos = 0
        self.timeouts = []
        self.closed = 0

    def new_socket(self, family):
        sock = FakeRawSocket(self, family)
        self.sockets.append(sock)
        return sock

    def tls_context(self):
        return FakeContext(self)

    def patches(self):
        return [mock.patch.object(webhooks, '_new_socket', self.new_socket),
                mock.patch.object(webhooks, '_tls_context', self.tls_context)]


class FakeRawSocket:
    def __init__(self, net, family):
        self.net = net
        self.family = family

    def settimeout(self, value):
        self.net.timeouts.append(value)

    def connect(self, sockaddr):
        self.net.connects.append((self.family, sockaddr))
        if self.net.connect_error:
            raise self.net.connect_error

    def close(self):
        self.net.closed += 1


class FakeContext:
    def __init__(self, net):
        self.net = net

    def wrap_socket(self, sock, server_hostname=None, **kwargs):
        self.net.server_hostnames.append(server_hostname)
        if self.net.tls_error:
            raise self.net.tls_error
        return FakeTLSSocket(self.net)


class FakeTLSSocket:
    def __init__(self, net):
        self.net = net

    def settimeout(self, value):
        self.net.timeouts.append(value)

    def sendall(self, data):
        if self.net.send_error:
            raise self.net.send_error
        self.net.sent += data

    def recv(self, n):
        chunk = self.net.response[self.net.read_pos:self.net.read_pos + n]
        self.net.read_pos += len(chunk)
        return chunk

    def close(self):
        self.net.closed += 1


class TransportTestBase(SimpleTestCase):
    def setUp(self):
        self.target = hosts.check_webhook_url(PA_URL, PATTERNS)

    def run_post(self, net, answers=(PUBLIC_V4,), allow_private=False, headers=None,
                 target=None, getaddrinfo=None):
        if getaddrinfo is None:
            getaddrinfo = mock.Mock(return_value=addrinfo(*answers))
        seam_socket, seam_tls = net.patches()
        with mock.patch('socket.getaddrinfo', getaddrinfo), seam_socket, seam_tls:
            result = webhooks.post(
                target or self.target, BODY,
                headers if headers is not None else {'Content-Type': 'application/json'},
                allow_private)
        return result, getaddrinfo

    def request_head(self, net):
        head, _sep, body = net.sent.partition(b'\r\n\r\n')
        return head.decode('ascii').split('\r\n'), body


class SignalTest(SimpleTestCase):
    def make_delivery(self):
        return WebhookDelivery(
            id=uuid.uuid4(), transcription_id=uuid.uuid4(),
            readable_until=datetime(2026, 12, 22, 19, 20, 11, 123456, tzinfo=dt_timezone.utc))

    def test_signal_has_exactly_these_keys(self):
        delivery = self.make_delivery()
        tid = delivery.transcription_id
        automation_id, run_id, summary_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        with translation.override('cs'):
            sig = webhooks.build_signal(delivery, automation_id, run_id, summary_id, False)
        self.assertEqual(set(sig), {'event', 'delivery_id', 'sent_at', 'automation_id', 'run_id',
                                    'transcription', 'summary', 'transcript_incomplete',
                                    'readable_until'})
        self.assertEqual(set(sig['transcription']), {'id', 'path', 'content_path'})
        self.assertEqual(sig['event'], 'transcription.ready')
        self.assertEqual(sig['delivery_id'], str(delivery.id))
        self.assertEqual(sig['automation_id'], str(automation_id))
        self.assertEqual(sig['run_id'], str(run_id))
        self.assertEqual(sig['transcription']['id'], str(tid))
        # Relative, no language prefix (the API is outside i18n_patterns).
        self.assertEqual(sig['transcription']['path'], f'/api/v1/transcriptions/{tid}')
        self.assertEqual(sig['transcription']['content_path'],
                         f'/api/v1/transcriptions/{tid}/content')
        self.assertEqual(sig['summary'], {'id': str(summary_id)})
        self.assertIs(sig['transcript_incomplete'], False)
        self.assertEqual(sig['readable_until'], '2026-12-22T19:20:11Z')
        self.assertRegex(sig['sent_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertNotIn('http', json.dumps(sig))          # no origin, no host name

    def test_summary_null_without_summary(self):
        sig = webhooks.build_signal(self.make_delivery(), uuid.uuid4(), uuid.uuid4(), None, True)
        self.assertIsNone(sig['summary'])
        self.assertIs(sig['transcript_incomplete'], True)

    def test_ping_has_exactly_these_keys(self):
        ping = webhooks.build_ping()
        self.assertEqual(set(ping), {'event', 'delivery_id', 'sent_at'})
        self.assertEqual(ping['event'], 'ping')
        uuid.UUID(ping['delivery_id'])
        self.assertNotEqual(ping['delivery_id'], webhooks.build_ping()['delivery_id'])

    def test_signature_matches_independent_hmac(self):
        ts = 1765826411
        expected = hmac.new(SECRET.encode(), b'1765826411.' + BODY, hashlib.sha256).hexdigest()
        self.assertEqual(webhooks.signature_header(SECRET, BODY, ts), f't={ts},v1={expected}')
        # One changed byte of the body changes the signature.
        self.assertNotEqual(webhooks.signature_header(SECRET, BODY + b' ', ts),
                            f't={ts},v1={expected}')


class TransportTest(TransportTestBase):
    def test_post_sends_body_and_url_unchanged(self):
        net = FakeNet()
        result, _gai = self.run_post(net)
        self.assertEqual(result, webhooks.PostResult(200, '200', False))
        lines, body = self.request_head(net)
        self.assertEqual(lines[0], f'POST {PA_PATH} HTTP/1.1')
        self.assertEqual(body, BODY)
        self.assertIn(f'Content-Length: {len(BODY)}', lines)
        self.assertIn('Connection: close', lines)
        self.assertIn('Content-Type: application/json', lines)
        self.assertEqual(len(net.connects), 1)

    def test_only_port_443_is_dialled(self):
        net = FakeNet()
        # Even a resolver answer carrying another port is dialled on 443.
        gai = mock.Mock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '',
                                       (PUBLIC_V4, 8080))])
        self.run_post(net, getaddrinfo=gai)
        self.assertEqual(net.connects, [(socket.AF_INET, (PUBLIC_V4, 443))])
        self.assertEqual(gai.call_args.args[1], 443)

    def test_private_address_refused(self):
        for ip in (PRIVATE_V4, '127.0.0.1', '169.254.169.254', '::1', 'fd00::1',
                   '::ffff:10.0.0.5', '::ffff:127.0.0.1', '100.64.0.1', '0.0.0.0',
                   # Ranges whose is_global differs between Python patch releases:
                   '2002:5db8:d822::1',        # 6to4 (2002::/16), even of a public IPv4
                   '64:ff9b::a00:5',           # NAT64 well-known prefix (64:ff9b::/96)
                   '64:ff9b:1::5db8:d822',     # NAT64 local-use prefix (64:ff9b:1::/48)
                   '::a00:5',                  # IPv4-compatible (::/96)
                   '2001:0:5db8:d822::1',      # Teredo (2001::/32)
                   '::ffff:0:a00:5',           # SIIT IPv4-translated (::ffff:0:0:0/96)
                   '::5db8:d822:0:1',          # elsewhere in ::/8 (no public address there)
                   '224.0.0.1', '239.1.2.3',   # IPv4 multicast (224.0.0.0/4)
                   'ff0e::1',                  # IPv6 global-scope multicast
                   'ff02::1',                  # IPv6 link-local multicast
                   'fec0::1',                  # deprecated site-local (is_global on 3.11)
                   'fc00::1',                  # unique-local (fc00::/7)
                   'fe80::1'):                 # link-local
            with self.subTest(ip=ip):
                net = FakeNet()
                result, _gai = self.run_post(net, answers=(ip,))
                self.assertEqual(result, webhooks.PostResult(None, 'private_address', False, False))
                self.assertEqual(net.sockets, [])
                self.assertEqual(net.sent, b'')

    def test_mixed_public_and_private_refused(self):
        net = FakeNet()
        result, _gai = self.run_post(net, answers=(PUBLIC_V4, PUBLIC_V6, PRIVATE_V4))
        self.assertEqual(result.code, 'private_address')
        self.assertEqual(net.sockets, [])

    def test_public_v6_and_mapped_public_v4_accepted(self):
        net = FakeNet()
        result, _gai = self.run_post(net, answers=(PUBLIC_V6, '::ffff:93.184.216.34'))
        self.assertEqual(result.code, '200')
        self.assertEqual(net.connects[0][0], socket.AF_INET6)
        self.assertEqual(net.connects[0][1][:2], (PUBLIC_V6, 443))

    def test_private_allowed_when_switch_on(self):
        net = FakeNet()
        result, _gai = self.run_post(net, answers=(PRIVATE_V4,), allow_private=True)
        self.assertEqual(result.code, '200')
        self.assertEqual(net.connects, [(socket.AF_INET, (PRIVATE_V4, 443))])

    def test_connects_to_the_checked_address(self):
        net = FakeNet()
        gai = mock.Mock(side_effect=[addrinfo(PUBLIC_V4), addrinfo(PRIVATE_V4)])
        result, _gai = self.run_post(net, getaddrinfo=gai)
        self.assertEqual(result.code, '200')
        self.assertEqual(gai.call_count, 1)                 # resolved exactly once
        self.assertEqual(gai.call_args.args[0], 'prod-1.westeurope.logic.azure.com.')
        self.assertEqual(net.connects, [(socket.AF_INET, (PUBLIC_V4, 443))])

    def test_next_checked_address_tried_when_first_refuses(self):
        net = FakeNet()
        original_connect = FakeRawSocket.connect

        def connect(sock, sockaddr):
            original_connect(sock, sockaddr)
            if sockaddr[0] == PUBLIC_V4:
                raise ConnectionRefusedError()

        with mock.patch.object(FakeRawSocket, 'connect', connect):
            result, _gai = self.run_post(net, answers=(PUBLIC_V4, PUBLIC_V4_OTHER))
        self.assertEqual(result.code, '200')
        self.assertEqual([c[1][0] for c in net.connects], [PUBLIC_V4, PUBLIC_V4_OTHER])
        self.assertEqual(net.closed, 2)    # the refused raw socket and the TLS socket

    def test_host_header_and_tls_hostname_are_the_canonical_host(self):
        net = FakeNet()
        target = hosts.check_webhook_url(
            'https://PROD-1.WestEurope.Logic.Azure.com:443/x?a=B', PATTERNS)
        self.run_post(net, target=target,
                      headers={'Host': 'evil.example', 'host': 'evil2.example',
                               'Content-Length': '1', 'Connection': 'keep-alive',
                               'Transfer-Encoding': 'chunked'})
        self.assertEqual(net.server_hostnames, ['prod-1.westeurope.logic.azure.com'])
        lines, _body = self.request_head(net)
        self.assertEqual(lines[0], 'POST /x?a=B HTTP/1.1')
        host_lines = [line for line in lines if line.lower().startswith('host:')]
        self.assertEqual(host_lines, ['Host: prod-1.westeurope.logic.azure.com'])
        self.assertEqual([line for line in lines if line.lower().startswith('content-length:')],
                         [f'Content-Length: {len(BODY)}'])
        self.assertEqual([line for line in lines if line.lower().startswith('connection:')],
                         ['Connection: close'])
        self.assertFalse([line for line in lines if line.lower().startswith('transfer-encoding')])

    def test_resolver_gets_the_absolute_name_tls_and_host_header_do_not(self):
        # The trailing root dot keeps a resolver search list from appending a suffix.
        net = FakeNet()
        result, gai = self.run_post(net)
        self.assertEqual(result.code, '200')
        self.assertEqual(gai.call_args.args[0], 'prod-1.westeurope.logic.azure.com.')
        self.assertEqual(net.server_hostnames, ['prod-1.westeurope.logic.azure.com'])
        lines, _body = self.request_head(net)
        self.assertIn('Host: prod-1.westeurope.logic.azure.com', lines)
        self.assertFalse([line for line in lines if line.lower().startswith('host:')
                          and line.endswith('.')])

    def test_tls_context_ignores_sslkeylogfile(self):
        path = os.path.join(tempfile.gettempdir(), f'keylog-test-{uuid.uuid4().hex}.txt')
        try:
            with mock.patch.dict(os.environ, {'SSLKEYLOGFILE': path}):
                ctx = webhooks._tls_context()
            self.assertIsNone(ctx.keylog_filename)
        finally:
            if os.path.exists(path):
                os.remove(path)

    def test_newline_in_target_host_or_header_name_refused(self):
        cases = [
            (hosts.Target('h.example.com\n', '/x'), {}),
            (hosts.Target('prod-1.westeurope.logic.azure.com', '/x\n'), {}),
            (None, {'X-A\n': 'v'}),
            (None, {'X-A': 'v\n'}),
        ]
        for target, headers in cases:
            with self.subTest(target=target, headers=list(headers)):
                net = FakeNet()
                result, gai = self.run_post(net, target=target, headers=headers)
                self.assertEqual(result, webhooks.PostResult(None, 'error', False, False))
                self.assertEqual(net.sent, b'')
                self.assertEqual(net.sockets, [])
                gai.assert_not_called()

    def test_interim_1xx_responses_are_skipped(self):
        net = FakeNet(response=b'HTTP/1.1 103 Early Hints\r\nLink: </a.css>; rel=preload\r\n\r\n'
                               b'HTTP/1.1 100 Continue\r\n\r\n'
                               b'HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nbody')
        result, _gai = self.run_post(net)
        self.assertEqual(result, webhooks.PostResult(200, '200', False))
        self.assertEqual(net.response[net.read_pos:], b'Content-Length: 4\r\n\r\nbody')

    def test_endless_1xx_is_bounded(self):
        # 25-byte interim responses (cap hit mid-line) and 32-byte ones (cap hit exactly
        # at a response boundary).
        for interim in (b'HTTP/1.1 100 Continue\r\n\r\n',
                        b'HTTP/1.1 100 ' + b'x' * 15 + b'\r\n\r\n'):
            with self.subTest(size=len(interim)):
                net = FakeNet(response=interim * 10000)
                result, _gai = self.run_post(net)
                self.assertEqual(result, webhooks.PostResult(None, 'error', False))
                self.assertLessEqual(net.read_pos, webhooks.MAX_RESPONSE_HEAD)

    def test_1xx_then_close_is_error(self):
        result, _gai = self.run_post(FakeNet(response=b'HTTP/1.1 103 Early Hints\r\n\r\n'))
        self.assertEqual(result, webhooks.PostResult(None, 'error', True))

    def test_ipv6_socket_failure_falls_back_to_ipv4(self):
        net = FakeNet()
        original = net.new_socket

        def new_socket(family):
            if family == socket.AF_INET6:
                raise OSError(97, 'Address family not supported by protocol')
            return original(family)

        net.new_socket = new_socket
        result, _gai = self.run_post(net, answers=(PUBLIC_V6, PUBLIC_V4))
        self.assertEqual(result, webhooks.PostResult(200, '200', False))
        self.assertEqual(net.connects, [(socket.AF_INET, (PUBLIC_V4, 443))])

    def test_real_tls_context_verifies_certificate_and_host_name(self):
        ctx = webhooks._tls_context()
        self.assertIsInstance(ctx, ssl.SSLContext)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        self.assertGreaterEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)

    def test_header_injection_refused_nothing_sent(self):
        for headers in ({'X-A': 'v\r\nX-Evil: 1'}, {'X-A\r\nX-Evil': 'v'}, {'X-A': 'caf\u00e9'}):
            with self.subTest(headers=list(headers)):
                net = FakeNet()
                result, _gai = self.run_post(net, headers=headers)
                self.assertEqual(result, webhooks.PostResult(None, 'error', False, False))
                self.assertEqual(net.sent, b'')

    def test_bad_request_target_refused(self):
        for bad in ('/x y', '/x\r\nHost: evil', 'x', ''):
            with self.subTest(bad=bad):
                net = FakeNet()
                result, gai = self.run_post(
                    net, target=hosts.Target('prod-1.westeurope.logic.azure.com', bad))
                self.assertEqual(result.code, 'error')
                self.assertEqual(net.sent, b'')
                gai.assert_not_called()

    def test_deadline_covers_slow_dns(self):
        release = threading.Event()
        started = threading.Event()

        def slow_getaddrinfo(*args, **kwargs):
            started.set()
            release.wait(5)
            return addrinfo(PUBLIC_V4)

        net = FakeNet()
        try:
            with mock.patch.object(webhooks, 'DEADLINE_SECONDS', 0.3):
                began = time.monotonic()
                result, _gai = self.run_post(net, getaddrinfo=slow_getaddrinfo)
                elapsed = time.monotonic() - began
        finally:
            release.set()
            for thread in threading.enumerate():
                if thread.name == webhooks.DNS_THREAD_NAME:
                    thread.join(2)
        self.assertTrue(started.is_set())
        self.assertLess(elapsed, 2)          # gave up at the deadline, did not wait for DNS
        self.assertEqual(result, webhooks.PostResult(None, 'timeout', True, False))
        self.assertEqual(net.sockets, [])
        self.assertEqual(net.sent, b'')
        self.assertFalse([t for t in threading.enumerate() if t.name == webhooks.DNS_THREAD_NAME])

    def test_every_phase_gets_only_the_remaining_budget(self):
        net = FakeNet()
        clock = iter([100.0, 101.0, 103.0, 104.5, 106.0, 107.0, 108.0, 108.5] + [109.0] * 200)
        with mock.patch.object(webhooks.time, 'monotonic', lambda: next(clock)):
            result, _gai = self.run_post(net)
        self.assertEqual(result.code, '200')
        self.assertTrue(net.timeouts)
        self.assertTrue(all(0 < t <= webhooks.DEADLINE_SECONDS for t in net.timeouts), net.timeouts)
        self.assertEqual(net.timeouts, sorted(net.timeouts, reverse=True))
        self.assertLess(net.timeouts[-1], webhooks.DEADLINE_SECONDS - 5)

    def run_with_clock_jump(self, net, jump_in):
        """run_post with a clock at 100.0 that jumps past the deadline inside `jump_in`
        ('context': while the TLS context is built, 'handshake': during wrap_socket)."""
        now = [100.0]
        real_context, real_wrap = net.tls_context, FakeContext.wrap_socket

        def slow_context():
            if jump_in == 'context':
                now[0] = 111.0              # loading trust roots took the rest of the budget
            return real_context()

        def slow_wrap(ctx, sock, server_hostname=None, **kwargs):
            tls = real_wrap(ctx, sock, server_hostname=server_hostname, **kwargs)
            if jump_in == 'handshake':
                now[0] = 111.0
            return tls

        net.tls_context = slow_context
        with mock.patch.object(webhooks.time, 'monotonic', lambda: now[0]), \
                mock.patch.object(FakeContext, 'wrap_socket', slow_wrap):
            result, _gai = self.run_post(net)
        return result

    def test_deadline_passed_while_building_tls_context_is_timeout_without_handshake(self):
        net = FakeNet()
        result = self.run_with_clock_jump(net, 'context')
        self.assertEqual((result.status, result.code, result.retryable), (None, 'timeout', True))
        self.assertEqual(net.server_hostnames, [])         # no handshake started
        self.assertEqual(net.sent, b'')
        self.assertEqual(len(net.connects), 1)              # the TCP connect happened in time

    def test_deadline_passed_before_sending_is_timeout(self):
        # Runs through _exchange: connected, handshake done, then the budget is gone.
        net = FakeNet()
        result = self.run_with_clock_jump(net, 'handshake')
        self.assertEqual((result.status, result.code, result.retryable), (None, 'timeout', True))
        self.assertEqual(net.server_hostnames, ['prod-1.westeurope.logic.azure.com'])
        self.assertEqual(net.sent, b'')

    def test_slow_response_is_timeout(self):
        class SlowTLS(FakeTLSSocket):
            def recv(self, n):
                raise socket.timeout()

        net = FakeNet()
        with mock.patch.object(FakeContext, 'wrap_socket',
                               lambda self, sock, server_hostname=None, **kw: SlowTLS(net)):
            result, _gai = self.run_post(net)
        self.assertEqual(result, webhooks.PostResult(None, 'timeout', True))

    def test_redirect_is_final_failure_one_request_no_body_read(self):
        status_line = b'HTTP/1.1 302 Found\r\n'
        net = FakeNet(response=status_line + b'Location: https://10.0.0.5/steal\r\n'
                                             b'Content-Length: 5\r\n\r\nhello')
        result, gai = self.run_post(net)
        self.assertEqual(result, webhooks.PostResult(302, '302', False))
        self.assertEqual(len(net.connects), 1)
        self.assertEqual(gai.call_count, 1)
        self.assertEqual(net.sent.count(b'POST '), 1)
        self.assertLessEqual(net.read_pos, len(status_line))   # headers and body untouched

    def test_env_proxy_and_netrc_ignored(self):
        net = FakeNet()
        env = {'HTTPS_PROXY': 'http://proxy.example:3128', 'https_proxy': 'http://proxy.example:3128',
               'ALL_PROXY': 'http://proxy.example:3128', 'NETRC': '/nonexistent/netrc',
               'NO_PROXY': ''}
        with mock.patch.dict(os.environ, env), \
                mock.patch('netrc.netrc', side_effect=AssertionError('netrc read')):
            result, gai = self.run_post(net)
        self.assertEqual(result.code, '200')
        self.assertEqual(net.connects, [(socket.AF_INET, (PUBLIC_V4, 443))])
        self.assertEqual(gai.call_args.args[0], 'prod-1.westeurope.logic.azure.com.')
        lines, _body = self.request_head(net)
        self.assertFalse([line for line in lines
                          if line.lower().startswith(('authorization', 'proxy-'))])

    def test_timeout_and_5xx_and_429_retryable_404_not(self):
        cases = {
            b'HTTP/1.1 500 Internal\r\n\r\n': (500, '500', True),
            b'HTTP/1.1 503 Busy\r\n\r\n': (503, '503', True),
            b'HTTP/1.1 429 Slow down\r\n\r\n': (429, '429', True),
            b'HTTP/1.1 404 Not Found\r\n\r\n': (404, '404', False),
            b'HTTP/1.1 400 Bad\r\n\r\n': (400, '400', False),
            b'HTTP/1.1 301 Moved\r\n\r\n': (301, '301', False),
            b'HTTP/1.1 204 No Content\r\n\r\n': (204, '204', False),
            b'HTTP/1.0 202 Accepted\r\n\r\n': (202, '202', False),
            b'garbage\r\n': (None, 'error', False),
            b'': (None, 'error', True),
        }
        for response, expected in cases.items():
            with self.subTest(response=response):
                result, _gai = self.run_post(FakeNet(response=response))
                self.assertEqual(result, webhooks.PostResult(*expected))

    def test_transport_failures_map_to_codes(self):
        cases = [
            (dict(connect_error=socket.timeout()), ('timeout', True, False)),
            (dict(connect_error=ConnectionRefusedError()), ('refused', True, False)),
            (dict(connect_error=OSError('unreachable')), ('refused', True, False)),
            (dict(tls_error=ssl.SSLCertVerificationError('bad cert')), ('tls', False, False)),
            (dict(tls_error=ssl.SSLError('handshake')), ('tls', True, False)),
            (dict(tls_error=socket.timeout()), ('timeout', True, False)),
            (dict(send_error=ConnectionResetError()), ('error', True, True)),
        ]
        for kwargs, (code, retryable, sent) in cases:
            with self.subTest(code=code, kwargs=list(kwargs)):
                result, _gai = self.run_post(FakeNet(**kwargs))
                self.assertEqual(result, webhooks.PostResult(None, code, retryable, sent))

    def test_sent_says_whether_request_bytes_were_written(self):
        not_written = {
            'dns': dict(getaddrinfo=mock.Mock(side_effect=socket.gaierror(-2, 'x'))),
            'private_address': dict(answers=(PRIVATE_V4,)),
            'connect refused': dict(net=FakeNet(connect_error=ConnectionRefusedError())),
            'connect timeout': dict(net=FakeNet(connect_error=socket.timeout())),
            'tls certificate': dict(net=FakeNet(tls_error=ssl.SSLCertVerificationError('x'))),
            'tls': dict(net=FakeNet(tls_error=ssl.SSLError('x'))),
            'bad header': dict(headers={'X-A': 'v\r\n'}),
        }
        for label, kwargs in not_written.items():
            with self.subTest(label=label):
                net = kwargs.pop('net', FakeNet())
                result, _gai = self.run_post(net, **kwargs)
                self.assertIsNone(result.status)
                self.assertIs(result.sent, False)
                self.assertEqual(net.sent, b'')
        written = {
            '200': FakeNet(),
            '500': FakeNet(response=b'HTTP/1.1 500 Internal\r\n\r\n'),
            'closed without answer': FakeNet(response=b''),
            'reset while sending': FakeNet(send_error=ConnectionResetError()),
        }
        for label, net in written.items():
            with self.subTest(label=label):
                result, _gai = self.run_post(net)
                self.assertIs(result.sent, True)

    def test_sent_false_for_timeout_before_the_write_true_for_timeout_after(self):
        self.assertIs(self.run_with_clock_jump(FakeNet(), 'context').sent, False)
        self.assertIs(self.run_with_clock_jump(FakeNet(), 'handshake').sent, False)

        class SlowTLS(FakeTLSSocket):
            def recv(self, n):
                raise socket.timeout()

        net = FakeNet()
        with mock.patch.object(FakeContext, 'wrap_socket',
                               lambda self, sock, server_hostname=None, **kw: SlowTLS(net)):
            result, _gai = self.run_post(net)
        self.assertEqual((result.code, result.sent), ('timeout', True))
        # Deadline reached while waiting for the status line (raised by _remaining).
        now = [100.0]

        class LateTLS(FakeTLSSocket):
            def sendall(self, data):
                super().sendall(data)
                now[0] = 111.0

        net = FakeNet()
        with mock.patch.object(webhooks.time, 'monotonic', lambda: now[0]), \
                mock.patch.object(FakeContext, 'wrap_socket',
                                  lambda self, sock, server_hostname=None, **kw: LateTLS(net)):
            result, _gai = self.run_post(net)
        self.assertEqual((result.code, result.sent), ('timeout', True))
        self.assertNotEqual(net.sent, b'')

    def test_dns_failure(self):
        for gai in (mock.Mock(side_effect=socket.gaierror(-2, 'Name or service not known')),
                    mock.Mock(return_value=[])):
            with self.subTest(gai=gai):
                net = FakeNet()
                result, _gai = self.run_post(net, getaddrinfo=gai)
                self.assertEqual(result, webhooks.PostResult(None, 'dns', True, False))
                self.assertEqual(net.sockets, [])

    def test_never_raises(self):
        net = FakeNet()
        with mock.patch.object(webhooks, '_exchange', side_effect=RuntimeError('boom')):
            result, _gai = self.run_post(net)
        self.assertEqual(result, webhooks.PostResult(None, 'error', False))
        result = webhooks.post(None, BODY, {}, False)
        self.assertEqual(result.code, 'error')


class TransportLoggingTest(TransportTestBase):
    """Every record of every logger, at any level, is captured."""

    def capture(self):
        records = []

        def handle(logger_self, record):
            records.append(record)

        patches = [mock.patch.object(logging.Logger, 'isEnabledFor', lambda self, level: True),
                   mock.patch.object(logging.Logger, 'handle', handle)]
        return records, patches

    def rendered(self, records):
        out = []
        for record in records:
            out.append(record.getMessage())
            out.append(repr(record.args))
            if record.exc_info:
                out.append(logging.Formatter().formatException(record.exc_info))
            if record.exc_text:
                out.append(record.exc_text)
        return '\n'.join(out)

    def assert_clean(self, text):
        self.assertNotIn('sig=', text)
        self.assertNotIn('S3cr3tS1g', text)
        self.assertNotIn('/workflows/abc', text)
        self.assertNotIn('triggers', text)
        self.assertNotIn(SECRET, text)

    def test_url_and_secret_never_logged(self):
        signature = webhooks.signature_header(SECRET, BODY, 1765826411)
        headers = {'Content-Type': 'application/json', 'X-Inkscriptio-Signature': signature}
        root = logging.getLogger()
        old_level = root.level
        root.setLevel(logging.DEBUG)
        scenarios = [
            FakeNet(),
            FakeNet(response=b'HTTP/1.1 302 Found\r\nLocation: https://x/sig=1\r\n\r\n'),
            FakeNet(response=b'HTTP/1.1 500 Oops ' + PA_PATH.encode() + b'\r\n\r\n'),
            FakeNet(connect_error=ConnectionRefusedError(PA_URL)),
            FakeNet(tls_error=ssl.SSLCertVerificationError(PA_URL)),
            FakeNet(send_error=OSError(PA_URL + ' ' + SECRET)),
        ]
        try:
            for net in scenarios:
                records, patches = self.capture()
                with patches[0], patches[1]:
                    self.run_post(net, headers=headers)
                    self.run_post(FakeNet(), answers=(PRIVATE_V4,), headers=headers)
                    self.run_post(FakeNet(), headers=headers, getaddrinfo=mock.Mock(
                        side_effect=socket.gaierror(-2, PA_URL)))
                    with mock.patch.object(webhooks, '_exchange',
                                           side_effect=RuntimeError(PA_URL + SECRET)):
                        self.run_post(FakeNet(), headers=headers)
                text = self.rendered(records)
                self.assert_clean(text)
                self.assertNotIn(signature, text)
            # The failures were logged (class name only), so the capture works.
            self.assertIn('RuntimeError', text)
        finally:
            root.setLevel(old_level)

"""Webhook signal, signature and the one outgoing connection of the code base.

The signal is content free: ids, relative API paths and times only. `post` is
the only function that opens a connection to a user chosen destination, so it
is where server-side request forgery is stopped. It is built directly on
`socket` + `ssl` (HTTP/1.1, `Connection: close`, only the status line is read)
so that every transport rule is visible here and nothing is inherited from the
environment:

- the host is resolved exactly once, in a worker thread the caller stops
  waiting for at the deadline (getaddrinfo cannot be interrupted);
- unless private addresses are allowed, every resolved address must be global
  (IPv4-mapped IPv6 unwrapped first); a mix is refused;
- the TCP connection goes to one of the checked addresses, always port 443;
  TLS uses the host name for SNI and certificate verification;
- the request line carries `target.request_target` unchanged, `Host` is the
  canonical host; no proxy, no .netrc, no redirects, no response body;
- one wall-clock deadline covers DNS, connect, TLS, sending and the status line.

Never raises; logs only a fixed code and an exception class name, never the URL,
headers or exception text.
"""
import hashlib
import hmac
import ipaddress
import logging
import re
import socket
import ssl
import threading
import time
import uuid
from collections import namedtuple
from datetime import timezone as dt_timezone

from django.urls import reverse
from django.utils import timezone

from core.automations import hosts

logger = logging.getLogger(__name__)

EVENT_READY = 'transcription.ready'
EVENT_PING = 'ping'
USER_AGENT = 'Inkscriptio-Webhook'
DEADLINE_SECONDS = 10
PORT = 443
DNS_THREAD_NAME = 'webhook-dns'
MAX_STATUS_LINE = 1024

PostResult = namedtuple('PostResult', ['status', 'code', 'retryable'])

# Headers the transport always sets itself; a caller's value is dropped.
_OWN_HEADERS = {'host', 'content-length', 'connection', 'transfer-encoding'}
_TOKEN_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_STATUS_RE = re.compile(rb'^HTTP/1\.[01] ([1-9][0-9][0-9])(?: [^\r\n]*)?\r?\n$')


class _Refused(Exception):
    """Internal: stop with a fixed result (never leaves this module)."""

    def __init__(self, result):
        super().__init__(result.code)
        self.result = result


# ---------------------------------------------------------------------------
# Signal and signature
# ---------------------------------------------------------------------------

def _iso(value):
    return value.astimezone(dt_timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def build_signal(delivery, automation_id, run_id, summary_id, transcript_incomplete):
    """The body of a real delivery (spec 5.6). A test fixes the exact key set."""
    tid = str(delivery.transcription_id)
    return {
        'event': EVENT_READY,
        'delivery_id': str(delivery.id),
        'sent_at': _iso(timezone.now()),
        'automation_id': str(automation_id),
        'run_id': str(run_id),
        'transcription': {
            'id': tid,
            'path': reverse('api_v1_transcription', kwargs={'pk': tid}),
            'content_path': reverse('api_v1_transcription_content', kwargs={'pk': tid}),
        },
        'summary': {'id': str(summary_id)} if summary_id else None,
        'transcript_incomplete': bool(transcript_incomplete),
        'readable_until': _iso(delivery.readable_until),
    }


def build_ping():
    """The body of a test send: no delivery row, a fresh id."""
    return {'event': EVENT_PING, 'delivery_id': str(uuid.uuid4()), 'sent_at': _iso(timezone.now())}


def signature_header(secret, body, timestamp):
    """`t=<ts>,v1=<hex HMAC-SHA256(secret, b'<ts>.' + body)>`."""
    ts = int(timestamp)
    digest = hmac.new(secret.encode('utf-8'), f'{ts}.'.encode('ascii') + body,
                      hashlib.sha256).hexdigest()
    return f't={ts},v1={digest}'


# ---------------------------------------------------------------------------
# Transport seams (replaced in tests)
# ---------------------------------------------------------------------------

def _new_socket(family):
    return socket.socket(family, socket.SOCK_STREAM)


def _tls_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


# ---------------------------------------------------------------------------
# Transport
# ---------------------------------------------------------------------------

def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise _Refused(PostResult(None, 'timeout', True))
    return left


def _build_request(target, body, headers):
    """The request bytes, or _Refused('error') for anything that could smuggle."""
    bad = PostResult(None, 'error', False)
    host, request_target = target.host, target.request_target
    if not isinstance(host, str) or not hosts._valid_hostname(host):
        raise _Refused(bad)
    if (not isinstance(request_target, str) or not request_target.startswith('/')
            or any(not (32 < ord(ch) < 127) for ch in request_target)):
        raise _Refused(bad)
    if not isinstance(body, bytes):
        raise _Refused(bad)
    lines = [f'POST {request_target} HTTP/1.1', f'Host: {host}']
    for name, value in (headers or {}).items():
        name, value = str(name), str(value)
        if not _TOKEN_RE.match(name) or any(not (32 <= ord(ch) < 127) for ch in value):
            raise _Refused(bad)
        if name.lower() in _OWN_HEADERS:
            continue
        lines.append(f'{name}: {value}')
    lines.append(f'Content-Length: {len(body)}')
    lines.append('Connection: close')
    return ('\r\n'.join(lines) + '\r\n\r\n').encode('ascii') + body


def _resolve(host, deadline):
    """getaddrinfo once, in a daemon thread; give up waiting at the deadline."""
    box = {}
    done = threading.Event()

    def work():
        try:
            box['answer'] = socket.getaddrinfo(host, PORT, socket.AF_UNSPEC, socket.SOCK_STREAM,
                                               socket.IPPROTO_TCP)
        except Exception as exc:  # noqa: BLE001 - reported as a fixed code
            box['error'] = type(exc).__name__
        finally:
            done.set()

    threading.Thread(target=work, name=DNS_THREAD_NAME, daemon=True).start()
    if not done.wait(_remaining(deadline)):
        raise _Refused(PostResult(None, 'timeout', True))
    if 'error' in box or not box.get('answer'):
        raise _Refused(PostResult(None, 'dns', True))
    return box['answer']


def _checked_addresses(answer, allow_private):
    """(family, sockaddr on port 443) for every resolved address, all checked."""
    out, seen = [], set()
    for family, _type, _proto, _canon, sockaddr in answer:
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        raw_ip = str(sockaddr[0]).split('%', 1)[0]
        try:
            ip = ipaddress.ip_address(raw_ip)
        except ValueError:
            raise _Refused(PostResult(None, 'dns', True))
        if ip.version == 6 and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if not allow_private and not ip.is_global:
            raise _Refused(PostResult(None, 'private_address', False))
        if family == socket.AF_INET6:
            dial = (raw_ip, PORT, sockaddr[2], sockaddr[3])
        else:
            dial = (raw_ip, PORT)
        if (family, dial) not in seen:
            seen.add((family, dial))
            out.append((family, dial))
    if not out:
        raise _Refused(PostResult(None, 'dns', True))
    return out


def _close(sock):
    if sock is not None:
        try:
            sock.close()
        except Exception:  # noqa: BLE001
            pass


def _exchange(host, addresses, request, deadline):
    """Connect to a checked address, TLS with the host name, send, read the status line."""
    raw = None
    last = PostResult(None, 'refused', True)
    for family, dial in addresses:
        sock = _new_socket(family)
        try:
            sock.settimeout(_remaining(deadline))
            sock.connect(dial)
        except _Refused:
            _close(sock)
            raise
        except TimeoutError as exc:
            _close(sock)
            _log_failure('timeout', exc)
            last = PostResult(None, 'timeout', True)
            continue
        except OSError as exc:
            _close(sock)
            _log_failure('refused', exc)
            last = PostResult(None, 'refused', True)
            continue
        raw = sock
        break
    if raw is None:
        return last

    conn = None
    try:
        try:
            raw.settimeout(_remaining(deadline))
            conn = _tls_context().wrap_socket(raw, server_hostname=host)
        except TimeoutError as exc:
            _log_failure('timeout', exc)
            return PostResult(None, 'timeout', True)
        except ssl.SSLCertVerificationError as exc:
            _log_failure('tls', exc)
            return PostResult(None, 'tls', False)
        except ssl.SSLError as exc:
            _log_failure('tls', exc)
            return PostResult(None, 'tls', True)
        except OSError as exc:
            _log_failure('error', exc)
            return PostResult(None, 'error', True)

        line = b''
        try:
            conn.settimeout(_remaining(deadline))
            conn.sendall(request)
            # Only the status line, one byte at a time: headers and body stay unread.
            while len(line) < MAX_STATUS_LINE:
                conn.settimeout(_remaining(deadline))
                byte = conn.recv(1)
                if not byte:
                    break
                line += byte
                if byte == b'\n':
                    break
        except TimeoutError as exc:
            _log_failure('timeout', exc)
            return PostResult(None, 'timeout', True)
        except OSError as exc:
            _log_failure('error', exc)
            return PostResult(None, 'error', True)
    finally:
        _close(conn)
        if conn is None:
            _close(raw)

    if not line:
        return PostResult(None, 'error', True)       # closed without an answer
    match = _STATUS_RE.match(line)
    if not match:
        return PostResult(None, 'error', False)
    status = int(match.group(1))
    return PostResult(status, str(status), status == 429 or 500 <= status <= 599)


def _log_failure(code, exc=None):
    if exc is None:
        logger.info('Webhook transport failed: %s', code)
    else:
        logger.info('Webhook transport failed: %s (%s)', code, type(exc).__name__)


def post(target, body, headers, allow_private):
    """POST `body` to `target` (a hosts.Target from check_webhook_url). Never raises."""
    try:
        deadline = time.monotonic() + DEADLINE_SECONDS
        request = _build_request(target, body, headers)
        answer = _resolve(target.host, deadline)
        addresses = _checked_addresses(answer, allow_private)
        _remaining(deadline)
        return _exchange(target.host, addresses, request, deadline)
    except _Refused as refused:
        _log_failure(refused.result.code)
        return refused.result
    except Exception as exc:  # noqa: BLE001 - never raise into the engine
        _log_failure('error', exc)
        return PostResult(None, 'error', False)

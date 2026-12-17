"""Webhook signal, signature and the one outgoing connection of the code base.

The signal is content free: ids, relative API paths and times only. `post` is
the only function that opens a connection to a user chosen destination, so it
is where server-side request forgery is stopped. It is built directly on
`socket` + `ssl` (HTTP/1.1, `Connection: close`, only status lines are read)
so that every transport rule is visible here and nothing is inherited from the
environment:

- the host is resolved exactly once, as an absolute name (trailing dot), in a
  worker thread the caller stops waiting for at the deadline (getaddrinfo
  cannot be interrupted);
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
from django.views.decorators.debug import sensitive_variables
from django.utils import timezone

from core.automations import hosts

logger = logging.getLogger(__name__)

EVENT_READY = 'transcription.ready'
EVENT_PING = 'ping'
USER_AGENT = 'Inkscriptio-Webhook'
DEADLINE_SECONDS = 10
PORT = 443
DNS_THREAD_NAME = 'webhook-dns'
# Byte cap for everything read: the final status line plus any interim 1xx responses.
MAX_RESPONSE_HEAD = 4096

# sent: whether any request byte may have been written. False only when the
# transport knows nothing went out (refused before the write: bad request, DNS,
# address check, connect, TLS, deadline before sendall); True once sendall was
# started, and for anything the transport cannot tell apart (the default).
PostResult = namedtuple('PostResult', ['status', 'code', 'retryable', 'sent'], defaults=(True,))

# Headers the transport always sets itself; a caller's value is dropped.
_OWN_HEADERS = {'host', 'content-length', 'connection', 'transfer-encoding'}
# Always used with fullmatch: `$` with match() would also accept a trailing newline.
_TOKEN_RE = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
_STATUS_RE = re.compile(rb'HTTP/1\.[01] ([1-9][0-9][0-9])(?: [^\r\n]*)?\r?\n')

# IPv6 ranges that embed or translate to an IPv4 address (6to4, NAT64, Teredo).
# Whether ipaddress calls them global differs between Python patch releases, so
# they are refused explicitly when private addresses are off. The whole ::/8
# block is refused too: it holds ::, ::1, IPv4-compatible (::/96), SIIT
# IPv4-translated (::ffff:0:0:0/96) and 64:ff9b::/96, and no public address.
# IPv4-mapped addresses (::ffff:0:0/96) are unwrapped before this check.
_REFUSED_V6 = tuple(ipaddress.ip_network(net) for net in (
    '2002::/16', '64:ff9b::/96', '64:ff9b:1::/48', '2001::/32', '::/8'))
# The IPv6 rule is positive: only global unicast (2000::/3) can pass. is_global
# alone is not enough, e.g. Python 3.11 still calls site-local fec0::/10 global.
_GLOBAL_UNICAST_V6 = ipaddress.ip_network('2000::/3')


class _Refused(Exception):
    """Internal: stop with a fixed result (never leaves this module).

    Raised before the request is written, so the result says sent=False;
    _exchange turns one raised while reading the answer into sent=True.
    """

    def __init__(self, result):
        super().__init__(result.code)
        self.result = result._replace(sent=False)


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


@sensitive_variables('secret')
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
    ctx.keylog_filename = None          # create_default_context honours SSLKEYLOGFILE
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
        if not _TOKEN_RE.fullmatch(name) or any(not (32 <= ord(ch) < 127) for ch in value):
            raise _Refused(bad)
        if name.lower() in _OWN_HEADERS:
            continue
        lines.append(f'{name}: {value}')
    lines.append(f'Content-Length: {len(body)}')
    lines.append('Connection: close')
    return ('\r\n'.join(lines) + '\r\n\r\n').encode('ascii') + body


def _resolve(host, deadline):
    """getaddrinfo once, in a daemon thread; give up waiting at the deadline.

    The absolute name (trailing root dot) is resolved so that a resolver search
    list cannot append a suffix; SNI, certificate check and Host keep `host`.
    """
    box = {}
    done = threading.Event()
    absolute = host + '.'   # _build_request already refused a name with a dot at an end

    def work():
        try:
            box['answer'] = socket.getaddrinfo(absolute, PORT, socket.AF_UNSPEC, socket.SOCK_STREAM,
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


def _public(ip):
    """True only for a global unicast address outside the IPv4-embedding IPv6 ranges.

    IPv6 (already unwrapped from IPv4-mapped) must lie in 2000::/3, outside the
    refused ranges, and pass the generic checks too.
    """
    if not ip.is_global or ip.is_multicast:
        return False
    if ip.version == 6:
        if ip not in _GLOBAL_UNICAST_V6:
            return False
        if any(ip in net for net in _REFUSED_V6):
            return False
    return True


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
        if not allow_private and not _public(ip):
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
    last = PostResult(None, 'refused', True, False)
    for family, dial in addresses:
        sock = None
        try:
            sock = _new_socket(family)      # e.g. no IPv6 on this host: try the next address
            sock.settimeout(_remaining(deadline))
            sock.connect(dial)
        except _Refused:
            _close(sock)
            raise
        except TimeoutError as exc:
            _close(sock)
            _log_failure('timeout', exc)
            last = PostResult(None, 'timeout', True, False)
            continue
        except OSError as exc:
            _close(sock)
            _log_failure('refused', exc)
            last = PostResult(None, 'refused', True, False)
            continue
        raw = sock
        break
    if raw is None:
        return last

    conn = None
    try:
        try:
            # The context first (loading trust roots takes time), then the budget
            # that is really left for the handshake.
            context = _tls_context()
            raw.settimeout(_remaining(deadline))
            conn = context.wrap_socket(raw, server_hostname=host)
        except TimeoutError as exc:
            _log_failure('timeout', exc)
            return PostResult(None, 'timeout', True, False)
        except ssl.SSLCertVerificationError as exc:
            _log_failure('tls', exc)
            return PostResult(None, 'tls', False, False)
        except ssl.SSLError as exc:
            _log_failure('tls', exc)
            return PostResult(None, 'tls', True, False)
        except OSError as exc:
            _log_failure('error', exc)
            return PostResult(None, 'error', True, False)

        written = False
        try:
            conn.settimeout(_remaining(deadline))   # the budget left, right before the write
            written = True
            conn.sendall(request)
            return _read_status(conn, deadline)
        except _Refused as refused:
            if not written:
                raise
            _log_failure(refused.result.code)       # deadline while waiting for the answer
            return refused.result._replace(sent=True)
        except TimeoutError as exc:
            _log_failure('timeout', exc)
            return PostResult(None, 'timeout', True, written)
        except OSError as exc:
            _log_failure('error', exc)
            return PostResult(None, 'error', True, written)
    finally:
        _close(conn)
        if conn is None:
            _close(raw)


def _read_status(conn, deadline):
    """Read up to the final status line, one byte at a time, never a body.

    Interim 1xx responses (status line and their header block) are skipped; one
    byte cap and the call's deadline bound all of it. Headers and body of the
    final response stay unread.
    """
    budget = [MAX_RESPONSE_HEAD]

    def read_line():
        line = b''
        while budget[0] > 0:
            conn.settimeout(_remaining(deadline))
            byte = conn.recv(1)
            if not byte:
                break
            budget[0] -= 1
            line += byte
            if byte == b'\n':
                break
        if not line and budget[0] <= 0:
            return None                              # byte cap reached
        return line

    while True:
        line = read_line()
        if line is None:
            return PostResult(None, 'error', False)
        if not line:
            return PostResult(None, 'error', True)   # closed without an answer
        match = _STATUS_RE.fullmatch(line)
        if not match:
            return PostResult(None, 'error', False)  # garbage or byte cap reached
        status = int(match.group(1))
        if status >= 200:
            return PostResult(status, str(status), status == 429 or 500 <= status <= 599)
        # Interim response: skip its header block up to the empty line.
        while True:
            header = read_line()
            if header is None:
                return PostResult(None, 'error', False)
            if not header:
                return PostResult(None, 'error', True)
            if not header.endswith(b'\n'):
                return PostResult(None, 'error', False)
            if header in (b'\r\n', b'\n'):
                break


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
        return PostResult(None, 'error', False)     # sent unknown: stays True

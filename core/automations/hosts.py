"""Host rules for automation webhooks (pure string handling, no network).

A webhook may only go to a host the admin listed. Patterns are an exact host
or a leading wildcard ("*.logic.azure.com": any depth of sub-domain on a dot
boundary, never the bare domain). Everything is ASCII, lower-case, no IDNA
library: an IDN must be entered as punycode.
"""
import ipaddress
import re
from collections import namedtuple

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

MAX_URL_LENGTH = 2000

Target = namedtuple('Target', ['host', 'request_target'])

# Always used with fullmatch: `$` with match() would also accept a trailing newline.
_LABEL_RE = re.compile(r'[a-z0-9]([a-z0-9-]*[a-z0-9])?')
_HEX_LABEL_RE = re.compile(r'0x[0-9a-f]*')


class WebhookUrlError(Exception):
    """Raised for a rejected webhook URL; `code` is a fixed machine reason."""

    CODES = ('scheme', 'host', 'userinfo', 'port', 'fragment', 'not_allowed', 'too_long')

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _is_ascii(value):
    return all(ord(ch) < 128 for ch in value)


def _valid_hostname(host):
    """True for a plain lower-case ASCII DNS name (no IP literal, no dots at the ends)."""
    if not host or not _is_ascii(host) or len(host) > 253:
        return False
    labels = host.split('.')
    if not all(_LABEL_RE.fullmatch(label) and len(label) <= 63 for label in labels):
        return False
    # An IP literal (also shorthand like 10.1 or hex like 0x7f.0x1) has a numeric
    # last label; resolvers read such names as addresses, and no TLD looks like that.
    if labels[-1].isdigit() or _HEX_LABEL_RE.fullmatch(labels[-1]):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def normalize_pattern(raw):
    """Return the stored form of a host pattern or raise ValidationError."""
    value = (raw or '').strip().lower()
    if not value:
        raise ValidationError(_('Enter a host name.'))
    if not _is_ascii(value):
        raise ValidationError(_('Only ASCII host names are allowed (enter an IDN as punycode).'))
    if any(ch in value for ch in ':/@?#[]\\ \t'):
        raise ValidationError(_('Enter only a host name, without scheme, path, port or user info.'))
    if value.endswith('.'):
        raise ValidationError(_('A trailing dot is not allowed.'))
    rest = value
    if value.startswith('*'):
        if not value.startswith('*.'):
            raise ValidationError(_('A wildcard must be a leading "*." followed by a domain.'))
        rest = value[2:]
        if rest.count('.') < 1:
            raise ValidationError(_('A wildcard needs at least two labels after it.'))
    if '*' in rest:
        raise ValidationError(_('A wildcard is allowed only at the start.'))
    if not _valid_hostname(rest):
        raise ValidationError(_('Not a valid host name (IP addresses are not allowed).'))
    return value


def host_allowed(host, patterns):
    host = (host or '').lower()
    for pattern in patterns or []:
        if pattern.startswith('*.'):
            suffix = pattern[1:]
            if host.endswith(suffix) and len(host) > len(suffix):
                return True
        elif host == pattern:
            return True
    return False


def parse_webhook_url(url):
    """Validate the shape of a webhook URL, without the allowed-host list.

    Returns Target(host, request_target); request_target is the raw path and
    query exactly as typed ("/" when empty). Raises WebhookUrlError(code).
    """
    url = url or ''
    if len(url) > MAX_URL_LENGTH:
        raise WebhookUrlError('too_long')
    if url[:8].lower() != 'https://':
        raise WebhookUrlError('scheme')
    if '#' in url:
        raise WebhookUrlError('fragment')
    if not _is_ascii(url) or any(ord(ch) <= 32 or ord(ch) == 127 for ch in url):
        raise WebhookUrlError('host')
    rest = url[8:]
    cut = len(rest)
    for ch in '/?':
        pos = rest.find(ch)
        if pos != -1:
            cut = min(cut, pos)
    authority, request_target = rest[:cut], rest[cut:]
    if '@' in authority:
        raise WebhookUrlError('userinfo')
    host = authority
    if ':' in authority and not authority.startswith('['):
        host, _sep, port = authority.rpartition(':')
        if port != '443':
            raise WebhookUrlError('port')
    host = host.lower()
    if not _valid_hostname(host):
        raise WebhookUrlError('host')
    if not request_target.startswith('/'):
        request_target = '/' + request_target
    return Target(host=host, request_target=request_target)


def check_webhook_url(url, patterns):
    """Like parse_webhook_url, and the host must match one of the patterns."""
    target = parse_webhook_url(url)
    if not host_allowed(target.host, patterns):
        raise WebhookUrlError('not_allowed')
    return target

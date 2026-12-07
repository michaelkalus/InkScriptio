"""Outbound request guard for user-supplied URLs (SSRF protection).

Users can ask the server to download a recording from a URL. Without a guard an
authenticated user could make the server call internal services (localhost, the
Docker network, cloud metadata endpoints, the LAN). Every hop, including
redirects, is validated: only http/https and only hosts that resolve exclusively
to public IP addresses are allowed.

Set URL_DOWNLOAD_ALLOW_PRIVATE=True to permit private addresses, for example
when recordings are fetched from a NAS on the same network.
"""

import ipaddress
import socket
from urllib.parse import urlparse

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter


class UnsafeURLError(requests.RequestException):
    """The URL points to a destination the server must not contact."""


def _allow_private() -> bool:
    return bool(getattr(settings, 'URL_DOWNLOAD_ALLOW_PRIVATE', False))


def assert_public_url(url: str) -> None:
    """Raise UnsafeURLError unless `url` is http(s) and resolves to public IPs only."""
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        raise UnsafeURLError('Only http and https URLs are supported.')
    host = parsed.hostname
    if not host:
        raise UnsafeURLError('The URL has no host.')
    if _allow_private():
        return

    try:
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, ValueError):
        raise UnsafeURLError('The host name could not be resolved.')

    for info in infos:
        address = info[4][0].split('%', 1)[0]  # strip IPv6 zone id
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            raise UnsafeURLError('The host resolved to an invalid address.')
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise UnsafeURLError(
                'The URL points to a private or internal address, which is not allowed.'
            )


class _GuardedAdapter(HTTPAdapter):
    """Validates the destination of every request, including each redirect hop."""

    def send(self, request, **kwargs):
        assert_public_url(request.url)
        return super().send(request, **kwargs)


def guarded_session() -> requests.Session:
    """A requests session that refuses to contact non-public destinations."""
    session = requests.Session()
    adapter = _GuardedAdapter()
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    session.max_redirects = 5
    return session

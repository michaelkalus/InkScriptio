"""OpenID Connect discovery: fetch, validate and cache the provider document.

Failures carry a fixed code only (never response bodies or exception text).
"""
import hashlib
import logging
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

DISCOVERY_TIMEOUT = 5
FRESH_TTL = 3600
STALE_TTL = 24 * 3600
FAILURE_TTL = 60

REQUIRED_ENDPOINTS = ('authorization_endpoint', 'token_endpoint', 'jwks_uri')
OPTIONAL_ENDPOINTS = ('userinfo_endpoint', 'end_session_endpoint')


class DiscoveryError(Exception):
    """Message is one of: not_configured, unreachable, invalid_document,
    issuer_mismatch, insecure_endpoint."""


def _issuer():
    return (getattr(settings, 'OIDC_ISSUER', '') or '').strip()


def sso_configured():
    return bool(
        _issuer()
        and getattr(settings, 'OIDC_RP_CLIENT_ID', '')
        and getattr(settings, 'OIDC_RP_CLIENT_SECRET', '')
    )


def issuer_host():
    issuer = _issuer()
    return (urlparse(issuer).hostname or '') if issuer else ''


def _key(kind, issuer):
    digest = hashlib.sha256(issuer.encode('utf-8')).hexdigest()[:24]
    return 'oidc:discovery:%s:%s' % (kind, digest)


def _check_url(url, allow_http):
    """Raise insecure_endpoint / invalid_document for an unusable endpoint URL."""
    if not isinstance(url, str) or not url:
        raise DiscoveryError('invalid_document')
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise DiscoveryError('invalid_document')
    if parsed.scheme == 'http' and not allow_http:
        raise DiscoveryError('insecure_endpoint')


def _validate(doc, issuer):
    """Validate a document under the current policy; return it unchanged."""
    allow_http = bool(getattr(settings, 'OIDC_ALLOW_INSECURE_HTTP', False))
    if not isinstance(doc, dict):
        raise DiscoveryError('invalid_document')
    doc_issuer = doc.get('issuer')
    if not isinstance(doc_issuer, str) or not doc_issuer:
        raise DiscoveryError('invalid_document')
    if doc_issuer.rstrip('/') != issuer.rstrip('/'):
        raise DiscoveryError('issuer_mismatch')
    for name in REQUIRED_ENDPOINTS:
        if name not in doc:
            raise DiscoveryError('invalid_document')
    for name in REQUIRED_ENDPOINTS + OPTIONAL_ENDPOINTS:
        if name in doc:
            _check_url(doc[name], allow_http)
    # The library appends "?" to build the authorization URL.
    if urlparse(doc['authorization_endpoint']).query:
        raise DiscoveryError('invalid_document')
    return doc


def _fetch(issuer):
    url = issuer.rstrip('/') + '/.well-known/openid-configuration'
    try:
        resp = requests.get(url, timeout=DISCOVERY_TIMEOUT, allow_redirects=False)
    except requests.RequestException:
        raise DiscoveryError('unreachable') from None
    if resp.status_code != 200:
        raise DiscoveryError('unreachable')
    try:
        return resp.json()
    except ValueError:
        raise DiscoveryError('invalid_document') from None


def get_provider_metadata(force=False):
    issuer = _issuer()
    if not issuer:
        raise DiscoveryError('not_configured')
    allow_http = bool(getattr(settings, 'OIDC_ALLOW_INSECURE_HTTP', False))
    parsed_issuer = urlparse(issuer)
    if parsed_issuer.scheme not in ('http', 'https') or not parsed_issuer.hostname:
        raise DiscoveryError('not_configured')
    if parsed_issuer.scheme != 'https' and not allow_http:
        raise DiscoveryError('insecure_endpoint')

    fresh_key = _key('fresh', issuer)
    stale_key = _key('stale', issuer)
    fail_key = _key('fail', issuer)

    if not force:
        fresh = cache.get(fresh_key)
        if fresh is not None:
            return _validate(fresh, issuer)
        failure = cache.get(fail_key)
        if failure:
            stale = cache.get(stale_key)
            if failure == 'unreachable' and stale is not None:
                return _validate(stale, issuer)
            raise DiscoveryError(failure)

    try:
        doc = _validate(_fetch(issuer), issuer)
    except DiscoveryError as exc:
        code = str(exc)
        logger.warning('OIDC discovery failed: code=%s host=%s', code, issuer_host())
        if not force:
            cache.set(fail_key, code, timeout=FAILURE_TTL)
        if code == 'unreachable' and not force:
            stale = cache.get(stale_key)
            if stale is not None:
                return _validate(stale, issuer)
        raise
    cache.set(fresh_key, doc, timeout=FRESH_TTL)
    cache.set(stale_key, doc, timeout=STALE_TTL)
    cache.delete(fail_key)
    return doc

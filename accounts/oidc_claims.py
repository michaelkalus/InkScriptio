"""Provider-neutral helpers for OpenID Connect claims.

Pure functions: no settings access, no database, no network.
"""
import math
import time
from urllib.parse import urlparse

from django.core.exceptions import SuspiciousOperation

SHARED_ISSUER_HOSTS = frozenset({'accounts.google.com'})

EXP_LEEWAY_SECONDS = 60

# The only messages validate_id_token and merge_claims raise with: fixed
# literals naming the failed check, never token content.
TOKEN_CHECK_CODES = frozenset({'iss', 'aud', 'sub', 'azp', 'exp', 'userinfo'})

_ENTRA_HOST = 'login.microsoftonline.com'


def _host(issuer):
    try:
        return (urlparse(issuer).hostname or '').lower()
    except ValueError:
        return ''


def validate_id_token(payload, issuer, client_id, now=None):
    """Raise SuspiciousOperation (fixed message) when the payload is not
    an ID token issued by `issuer` for `client_id`."""
    if now is None:
        now = time.time()
    if not isinstance(payload, dict):
        raise SuspiciousOperation('iss')
    if not isinstance(client_id, str) or not client_id:
        raise SuspiciousOperation('aud')
    if (not isinstance(issuer, str) or not issuer
            or payload.get('iss') != issuer):
        raise SuspiciousOperation('iss')
    sub = payload.get('sub')
    if not isinstance(sub, str) or not sub:
        raise SuspiciousOperation('sub')
    aud = payload.get('aud')
    if isinstance(aud, list):
        aud_ok = len(aud) == 1 and aud[0] == client_id
    else:
        aud_ok = isinstance(aud, str) and aud == client_id
    if not aud_ok:
        raise SuspiciousOperation('aud')
    if 'azp' in payload and payload['azp'] != client_id:
        raise SuspiciousOperation('azp')
    exp = payload.get('exp')
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        raise SuspiciousOperation('exp')
    try:
        valid = math.isfinite(exp) and exp + EXP_LEEWAY_SECONDS > now
    except OverflowError:
        valid = False
    if not valid:
        raise SuspiciousOperation('exp')


def merge_claims(id_token, userinfo):
    """ID token claims win; userinfo only fills gaps and only when it
    belongs to the same subject. email and email_verified travel as a pair."""
    if not isinstance(userinfo, dict):
        raise SuspiciousOperation('userinfo')
    sub = id_token.get('sub')
    if not isinstance(sub, str) or userinfo.get('sub') != sub:
        raise SuspiciousOperation('userinfo')
    merged = dict(userinfo)
    merged.update(id_token)
    merged.pop('email_verified', None)
    if 'email' in id_token:
        if 'email_verified' in id_token:
            merged['email_verified'] = id_token['email_verified']
    elif 'email' in userinfo:
        if 'email_verified' in userinfo:
            merged['email_verified'] = userinfo['email_verified']
    elif 'email_verified' in id_token:
        merged['email_verified'] = id_token['email_verified']
    return merged


def _plausible_email(value):
    if not isinstance(value, str):
        return ''
    value = value.strip().lower()
    if value.count('@') != 1:
        return ''
    local, domain = value.split('@')
    if not local or '.' not in domain:
        return ''
    if domain.startswith('.') or domain.endswith('.'):
        return ''
    return value


def claim_email(claims, email_claim, *, require_verified=False):
    email = _plausible_email(claims.get(email_claim))
    if not email:
        return email
    if email_claim != 'email':
        # email_verified only vouches for the standard email claim.
        return '' if require_verified else email
    if 'email_verified' not in claims:
        return '' if require_verified else email
    flag = claims['email_verified']
    if isinstance(flag, str):
        flag = {'true': True, 'false': False}.get(flag.strip().lower())
    if flag is True:
        return email
    return ''


def claim_groups(claims, groups_claim):
    value = claims
    for part in groups_claim.split('.'):
        if not isinstance(value, dict) or part not in value:
            return []
        value = value[part]
    if isinstance(value, (list, tuple)):
        return [item for item in value if isinstance(item, str)]
    if isinstance(value, str):
        return [value]
    return []


def email_domain(email):
    if not isinstance(email, str) or email.count('@') != 1:
        return ''
    local, domain = email.split('@')
    if not local:
        return ''
    return domain.strip().lower()


def policy_list(value):
    if not isinstance(value, list):
        return None
    if not all(isinstance(item, str) for item in value):
        return None
    if any(not item.strip() for item in value):
        return None
    return list(value)


def normalize_domains(values):
    out = []
    for value in values:
        domain = str(value).strip().lower().lstrip('@').strip()
        if domain and domain not in out:
            out.append(domain)
    return out


def provider_key(issuer):
    host = _host(issuer)
    if host == _ENTRA_HOST:
        return 'entra'
    if host == 'accounts.google.com':
        return 'google'
    return 'oidc'


def is_shared_issuer(issuer):
    return _host(issuer) in SHARED_ISSUER_HOSTS


def access_refusal(claims, *, issuer, email, groups, allowed_groups,
                   allowed_domains):
    """Return a fixed refusal reason, or None when sign-in is allowed."""
    if allowed_groups is None or allowed_domains is None:
        return 'policy_invalid'
    domains = normalize_domains(allowed_domains)
    if allowed_domains and not domains:
        return 'policy_invalid'
    shared = is_shared_issuer(issuer)
    if shared and not domains:
        return 'shared_issuer_needs_domain'
    if domains and email_domain(email) not in domains:
        return 'domain_not_allowed'
    if shared:
        hd = claims.get('hd')
        if not isinstance(hd, str) or hd.strip().lower() not in domains:
            return 'hd_not_allowed'
    if allowed_groups and not set(allowed_groups) & set(groups):
        return 'group_not_allowed'
    return None

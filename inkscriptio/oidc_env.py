"""Resolve the OpenID Connect provider settings from environment variables.

Pure function, no Django imports, so it can run while settings.py is loading.
"""
from typing import Mapping

AZURE_LOGIN_HOST = 'https://login.microsoftonline.com'
_TRUE = {'1', 'true', 'yes', 'on'}

# How long an SSO session may live without a successful check at the provider.
# Floor: OIDC_RENEW_ID_TOKEN_EXPIRY_SECONDS (900) + OIDC_OUTAGE_GRACE_SECONDS (3600)
# from settings.py; the cap is never shorter than the outage bridge.
MAX_UNCHECKED_DEFAULT = 8 * 3600
MAX_UNCHECKED_FLOOR = 900 + 3600


def _max_unchecked(raw):
    try:
        value = int((raw or '').strip())
    except ValueError:
        return MAX_UNCHECKED_DEFAULT
    return max(value, MAX_UNCHECKED_FLOOR)


def resolve_oidc_env(env: Mapping[str, str]) -> dict:
    def get(name, default=''):
        value = (env.get(name) or '').strip()
        return value or default

    issuer = get('OIDC_ISSUER').rstrip('/')
    tenant = get('AZURE_SSO_TENANT_ID')
    expected_tenant = ''
    if not issuer and tenant:
        # Entra ID shortcut: tenant id alone defines the issuer and the tid check
        issuer = f'{AZURE_LOGIN_HOST}/{tenant}/v2.0'
        expected_tenant = tenant

    return {
        'OIDC_ISSUER': issuer,
        'OIDC_RP_CLIENT_ID': get('OIDC_CLIENT_ID') or get('AZURE_SSO_CLIENT_ID'),
        'OIDC_RP_CLIENT_SECRET': get('OIDC_CLIENT_SECRET') or get('AZURE_SSO_CLIENT_SECRET'),
        'OIDC_RP_SCOPES': get('OIDC_SCOPES', 'openid email profile'),
        'OIDC_RP_SIGN_ALGO': get('OIDC_SIGN_ALGO', 'RS256'),
        'OIDC_GROUPS_CLAIM': get('OIDC_GROUPS_CLAIM', 'groups'),
        'OIDC_EMAIL_CLAIM': get('OIDC_EMAIL_CLAIM', 'email'),
        'OIDC_ALLOW_INSECURE_HTTP': get('OIDC_ALLOW_INSECURE_HTTP').lower() in _TRUE,
        'OIDC_EXPECTED_TENANT_ID': expected_tenant,
        'OIDC_MAX_UNCHECKED_SECONDS': _max_unchecked(env.get('OIDC_MAX_UNCHECKED_SECONDS')),
    }

"""
Single sign-on via any OpenID Connect provider.

Custom backend for mozilla-django-oidc that:
- Resolves the provider endpoints by discovery and validates the ID token
- Finds the account by issuer + subject of the ID token (accounts.UserIdentity),
  never by the email address
- Reads email and groups from the configured claims (OIDC_EMAIL_CLAIM,
  OIDC_GROUPS_CLAIM) and applies the access policy of Site Settings
  (allowed groups, allowed email domains, shared issuer guard)
- Auto-creates Django users on first SSO login (if sso_auto_create_users=True)
- Sets UserProfile.is_sso_user=True and set_unusable_password()
- Logs SSO events to AuditEvent
"""
import logging
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

import requests
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib import auth, messages
from django.contrib.auth import BACKEND_SESSION_KEY, update_session_auth_hash
from django.core.exceptions import SuspiciousOperation
from django.db import transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import resolve_url
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.functional import cached_property
from django.utils.module_loading import import_string
from mozilla_django_oidc.auth import OIDCAuthenticationBackend
from mozilla_django_oidc.middleware import SessionRefresh

from accounts.models import AuditEvent, Organization, UserIdentity
from accounts.oidc_claims import (
    TOKEN_CHECK_CODES,
    access_refusal,
    claim_email,
    claim_groups,
    is_shared_issuer,
    merge_claims,
    policy_list,
    provider_key,
    validate_id_token,
)
from accounts.oidc_discovery import DiscoveryError, get_provider_metadata, issuer_host, sso_configured

logger = logging.getLogger('inkscriptio')

# Fixed reason codes of a failed OIDC sign-in (request.oidc_failure_reason).
REASON_PROVIDER = 'provider_http_error'
REASON_DISCOVERY = 'discovery_unavailable'
REASON_TOKEN = 'token_invalid'
REASON_NOT_ALLOWED = 'not_allowed'
OUTAGE_REASONS = frozenset({REASON_PROVIDER, REASON_DISCOVERY})
# Session ends without a sign-in attempt.
REASON_SUBJECT_CHANGED = 'subject_changed'
REASON_SESSION_EXPIRED = 'session_expired'

# Messages shown on the login page after a failed sign-in.
MESSAGE_CONFIG_ERROR = (
    'SSO sign-in failed due to a configuration error. '
    'Please contact your administrator.'
)
# Generic message - no details about groups/reasons (security)
MESSAGE_NO_ACCESS = (
    'SSO sign-in failed. Your account may not have access '
    'to this application. Please contact your administrator.'
)


def _host(issuer):
    """Host of an issuer URL, for log lines that must not carry personal data."""
    try:
        return urlparse(issuer or '').hostname or ''
    except ValueError:
        return ''


class InkscriptioOIDCBackend(OIDCAuthenticationBackend):
    """OIDC backend for any provider, with group and email domain access control."""

    def _metadata(self):
        """Provider metadata from discovery; points the library endpoints at it."""
        metadata = get_provider_metadata()
        self.OIDC_OP_TOKEN_ENDPOINT = metadata['token_endpoint']
        self.OIDC_OP_JWKS_ENDPOINT = metadata['jwks_uri']
        self.OIDC_OP_USER_ENDPOINT = metadata.get('userinfo_endpoint') or ''
        self._provider_metadata = metadata
        return metadata

    def get_settings(self, attr, *args):
        """Answer OIDC_TOKEN_USE_BASIC_AUTH from the provider metadata.

        HTTP Basic only when the provider supports client_secret_basic but
        not client_secret_post; client_secret_post otherwise.
        """
        if attr == 'OIDC_TOKEN_USE_BASIC_AUTH':
            metadata = getattr(self, '_provider_metadata', None) or {}
            methods = metadata.get('token_endpoint_auth_methods_supported')
            if not isinstance(methods, (list, tuple)):
                return False
            return 'client_secret_basic' in methods and 'client_secret_post' not in methods
        return super().get_settings(attr, *args)

    def get_token(self, payload):
        self._metadata()
        return super().get_token(payload)

    def retrieve_matching_jwk(self, token):
        self._metadata()
        return super().retrieve_matching_jwk(token)

    def verify_token(self, token, **kwargs):
        """Signature and nonce (library), then issuer, audience and expiry."""
        metadata = self._metadata()
        payload = super().verify_token(token, **kwargs)
        try:
            validate_id_token(payload, metadata['issuer'], self.OIDC_RP_CLIENT_ID)
        except SuspiciousOperation as exc:
            self._note_check(exc)
            raise
        return payload

    def get_userinfo(self, access_token, id_token, payload):
        """ID token claims, gaps filled from the userinfo endpoint when there is one.

        Runs inside the library's except SuspiciousOperation (which turns the
        failure into None), so the reason is recorded here first.
        """
        metadata = self._metadata()
        if not metadata.get('userinfo_endpoint'):
            return dict(payload)
        userinfo = super().get_userinfo(access_token, id_token, payload)
        try:
            return merge_claims(payload, userinfo)
        except SuspiciousOperation as exc:
            self._note_check(exc)
            self._set_reason(getattr(self, 'request', None), REASON_TOKEN)
            raise

    def filter_users_by_claims(self, claims):
        """Find the account bound to the issuer + subject of the claims."""
        return self.UserModel.objects.filter(
            identities__issuer=claims.get('iss', ''),
            identities__subject=claims.get('sub', ''),
        )

    def get_or_create_user(self, access_token, id_token, payload):
        """Return the account bound to the identity, binding or creating it when allowed."""
        claims = self._normalize_claims(self.get_userinfo(access_token, id_token, payload))
        if not self.verify_claims(claims):
            raise SuspiciousOperation('Claims verification failed')

        with transaction.atomic():
            identity = (UserIdentity.objects.select_related('user')
                        .filter(issuer=claims['iss'], subject=claims['sub']).first())
            if identity is not None:
                user = identity.user
            else:
                user = self._bind_or_create(claims)
                if user is None:
                    return None
                identity = UserIdentity.objects.create(
                    user=user, provider=provider_key(claims['iss']),
                    issuer=claims['iss'], subject=claims['sub'],
                    email_at_link=self._email(claims),
                )
            self._refresh_identity(identity, claims)
            return self.update_user(user, claims)

    @staticmethod
    def _normalize_claims(claims):
        """Email and groups from the configured claims, in one place.

        claims['email'] is the address of OIDC_EMAIL_CLAIM ('' when missing,
        implausible or unverified; on a shared issuer it must be verified),
        claims['groups'] the list of strings of OIDC_GROUPS_CLAIM.
        """
        claims = dict(claims)
        issuer = claims.get('iss') or ''
        claims['email'] = claim_email(
            claims, getattr(settings, 'OIDC_EMAIL_CLAIM', 'email') or 'email',
            require_verified=is_shared_issuer(issuer),
        )
        claims['groups'] = claim_groups(claims, getattr(settings, 'OIDC_GROUPS_CLAIM', 'groups') or 'groups')
        return claims

    @staticmethod
    def _email(claims):
        return (claims.get('email') or '').strip().lower()

    def _refuse(self, reason, claims, user=None):
        """Record why the identity was not bound. No email address in the details."""
        logger.warning('SSO sign-in refused: %s (issuer=%s)', reason, _host(claims.get('iss')))
        details = {'reason': reason, 'issuer': claims.get('iss', '')}
        if user is not None:
            details['user_id'] = user.pk
        AuditEvent.log(AuditEvent.EventType.SSO_LINK_REFUSED, request=getattr(self, 'request', None), details=details)

    def _bind_or_create(self, claims):
        """Account for an identity seen for the first time, or None.

        An existing account with the same email address is used only when an
        administrator allowed it (UserProfile.sso_link_allowed), and only once.
        """
        email = self._email(claims)
        if not email:
            self._refuse('no_email', claims)
            return None

        candidates = list(self.UserModel.objects.filter(email__iexact=email)[:2])
        if len(candidates) > 1:
            self._refuse('ambiguous_email', claims)
            return None
        if candidates:
            user = candidates[0]
            profile = getattr(user, 'profile', None)
            if not user.is_active or profile is None or not profile.sso_link_allowed:
                self._refuse('link_not_allowed', claims, user)
                return None
            # Consume the permission atomically: of two first sign-ins with
            # different subjects only one may bind the account.
            from core.models import UserProfile
            consumed = (UserProfile.objects.filter(pk=profile.pk, sso_link_allowed=True)
                        .update(sso_link_allowed=False))
            if consumed != 1:
                self._refuse('link_not_allowed', claims, user)
                return None
            profile.sso_link_allowed = False
            profile.is_sso_user = True
            profile.save(update_fields=['sso_link_allowed', 'is_sso_user'])
            # A linked account signs in through SSO only: drop the local password.
            user.set_unusable_password()
            user.save(update_fields=['password'])
            AuditEvent.log(
                AuditEvent.EventType.SSO_IDENTITY_LINKED, request=getattr(self, 'request', None), user=user,
                details={'user_id': user.pk, 'issuer': claims['iss']},
            )
            return user

        if self.UserModel.objects.filter(username__iexact=email).exists():
            self._refuse('username_taken', claims)
            return None
        return self.create_user(claims)

    def _refresh_identity(self, identity, claims):
        """Keep tenant, groups and the organization of the account current."""
        identity.tenant_id = claims.get('tid') or ''
        identity.groups = list(claims.get('groups') or [])
        identity.last_login_at = timezone.now()
        identity.save(update_fields=['tenant_id', 'groups', 'last_login_at'])

        # Accounts linked before passwords were removed still carry a usable hash.
        if identity.user.has_usable_password():
            identity.user.set_unusable_password()
            identity.user.save(update_fields=['password'])
            # A session of this user would see a stale auth hash and end on the
            # next request; keep it (the library skips auth.login() for a refresh).
            request = getattr(self, 'request', None)
            if request is not None and hasattr(request, 'session'):
                update_session_auth_hash(request, identity.user)

        profile = getattr(identity.user, 'profile', None)
        organization = Organization.get_default()
        if profile is not None and profile.organization_id != organization.pk:
            profile.organization = organization
            profile.save(update_fields=['organization'])

    def verify_claims(self, claims):
        """Identity claims, tenant, the SSO switch and the access policy.

        The parent is not called: it only checks that an email key exists,
        which would refuse a known identity whose email is unverified.
        """
        issuer = claims.get('iss')
        if not issuer or not claims.get('sub'):
            logger.warning('SSO sign-in refused: ID token without issuer or subject')
            return False
        expected_tenant = getattr(settings, 'OIDC_EXPECTED_TENANT_ID', '')
        if expected_tenant and claims.get('tid') and claims['tid'] != expected_tenant:
            logger.warning('SSO sign-in refused: ID token of another tenant (issuer=%s)', _host(issuer))
            return False

        from core.models import SiteSettings
        site_settings = SiteSettings.get()
        if not site_settings.sso_enabled:
            logger.warning('SSO sign-in refused: SSO is disabled in Site Settings')
            return False

        # Not normalised here: access_refusal normalises itself and refuses a
        # list that normalises to nothing (['@']) instead of lifting the fence.
        reason = access_refusal(
            claims,
            issuer=issuer,
            email=claims.get('email') or '',
            groups=claims.get('groups') or [],
            allowed_groups=policy_list(site_settings.sso_allowed_group_ids),
            allowed_domains=policy_list(site_settings.sso_allowed_email_domains),
        )
        if reason is not None:
            logger.warning('SSO sign-in refused: %s (issuer=%s)', reason, _host(issuer))
            return False
        return True

    def create_user(self, claims):
        """Create Django user from OIDC claims on first SSO login."""
        from core.models import SiteSettings
        site_settings = SiteSettings.get()

        if not site_settings.sso_auto_create_users:
            logger.warning('SSO auto-create disabled, new user refused (issuer=%s)', _host(claims.get('iss')))
            return None

        email = (claims.get('email') or '').strip().lower()
        if not email:
            return None

        user = self.UserModel.objects.create_user(
            username=email,
            email=email,
            first_name=claims.get('given_name', ''),
            last_name=claims.get('family_name', ''),
        )
        user.set_unusable_password()
        user.save(update_fields=['password'])

        # UserProfile is auto-created by signal - set is_sso_user
        user.refresh_from_db()
        if hasattr(user, 'profile'):
            user.profile.is_sso_user = True
            user.profile.save(update_fields=['is_sso_user'])

        logger.info('SSO: created new user (user_id=%s)', user.pk)

        # Queue welcome email (SSO variant) - after transaction commits
        try:
            if site_settings.email_notifications_enabled and settings.EMAIL_HOST:
                from django.db import transaction
                from core.notifications import send_notification_email
                user_id = user.id
                transaction.on_commit(lambda: send_notification_email.delay('welcome', user_id))
        except Exception as exc:
            logger.error('Failed to queue SSO welcome email (user_id=%s): %s', user.pk, type(exc).__name__)

        # Queue admin notification about new SSO user - after transaction commits
        try:
            if site_settings.email_notifications_enabled and site_settings.sso_admin_notification_enabled and settings.EMAIL_HOST:
                from django.db import transaction
                from core.notifications import notify_admins_sso_registration
                user_id = user.id
                transaction.on_commit(lambda: notify_admins_sso_registration.delay(user_id))
        except Exception as exc:
            logger.error('Failed to queue SSO admin notification (user_id=%s): %s', user.pk, type(exc).__name__)

        return user

    def update_user(self, user, claims):
        """Update user email and name from OIDC claims on each login."""
        changed = []
        email = (claims.get('email') or '').strip().lower()
        given_name = claims.get('given_name', '')
        family_name = claims.get('family_name', '')

        if email and user.email != email:
            user.email = email
            changed.append('email')
        if given_name and user.first_name != given_name:
            user.first_name = given_name
            changed.append('first_name')
        if family_name and user.last_name != family_name:
            user.last_name = family_name
            changed.append('last_name')

        if changed:
            user.save(update_fields=changed)
            logger.info('SSO: updated %s (user_id=%s)', ', '.join(changed), user.pk)

        return user

    def get_user(self, user_id):
        """Return the session user only while the account is active.

        The library returns the user regardless of is_active, so a deactivated
        account kept its running session. Django's ModelBackend refuses it.
        """
        user = super().get_user(user_id)
        if user is None or not user.is_active:
            return None
        return user

    def _note_check(self, exc):
        """Remember which of our own ID token checks failed, for the log.

        Only exceptions of validate_id_token / merge_claims come here, and only
        a known fixed code is kept; library messages are never logged.
        """
        code = exc.args[0] if exc.args else None
        if isinstance(code, str) and code in TOKEN_CHECK_CODES:
            self._check_code = code

    @staticmethod
    def _set_reason(request, reason):
        """Record the failure reason; the first one set wins."""
        if request is not None and not getattr(request, 'oidc_failure_reason', None):
            setattr(request, 'oidc_failure_reason', reason)

    @staticmethod
    def _is_refresh(request):
        user = getattr(request, 'user', None)
        return bool(user is not None and user.is_authenticated)

    def _fail(self, request, reason, exc=None):
        """Record a failed OIDC sign-in: reason, audit row, flash message.

        The log line names the exception class and, when one of our own ID
        token checks failed, its fixed code; never the exception text.
        """
        self._set_reason(request, reason)
        if request is not None:
            reason = request.oidc_failure_reason
        code = getattr(self, '_check_code', None)
        if exc is not None or code:
            parts = [type(exc).__name__] if exc is not None else []
            if code:
                parts.append('check=%s' % code)
            logger.error('SSO sign-in failed: %s (%s)', reason, ', '.join(parts))
        AuditEvent.log(
            AuditEvent.EventType.SSO_LOGIN_FAILED,
            request=request,
            details={'provider': issuer_host(), 'reason': reason},
        )
        if request is not None and not self._is_refresh(request):
            if reason in OUTAGE_REASONS:
                messages.error(request, MESSAGE_CONFIG_ERROR)
            else:
                messages.error(request, MESSAGE_NO_ACCESS)
        return None

    async def aauthenticate(self, request, **kwargs):
        """Django 5.2 calls this for async sign-in. ModelBackend would check a
        password here; run the sync OIDC path instead, which never does."""
        return await sync_to_async(self.authenticate)(request, **kwargs)

    def authenticate(self, request, **kwargs):
        """Library code flow with fixed failure reasons and audit logging."""
        if request is not None and hasattr(request, 'oidc_failure_reason'):
            delattr(request, 'oidc_failure_reason')
        self._check_code = None
        # Only an OIDC attempt counts as an SSO failure (not a password login
        # falling through from ModelBackend). The library passes nonce /
        # code_verifier in kwargs; the code comes in the query string.
        is_oidc_attempt = bool(request is not None and (
            kwargs.get('nonce') or kwargs.get('code_verifier')
            or request.GET.get('code')
        ))

        try:
            user = super().authenticate(request, **kwargs)
        except DiscoveryError as exc:
            return self._fail(request, REASON_DISCOVERY, exc)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            return self._fail(request, REASON_PROVIDER, exc)
        except requests.exceptions.HTTPError as exc:
            status = getattr(getattr(exc, 'response', None), 'status_code', None)
            if isinstance(status, int) and (status == 429 or 500 <= status <= 599):
                # Rate limited or a server error: an outage, not a refusal.
                return self._fail(request, REASON_PROVIDER, exc)
            # The provider refused (invalid_grant, bad secret, 401), or there is
            # no status to tell an outage apart: fail closed.
            return self._fail(request, REASON_TOKEN, exc)
        except requests.exceptions.RequestException as exc:
            # Any other transport failure, and an answer that is not JSON
            # (requests' JSONDecodeError, e.g. a maintenance page with 200):
            # an outage, subject to the grace, not a refusal.
            return self._fail(request, REASON_PROVIDER, exc)
        except SuspiciousOperation as exc:
            return self._fail(request, REASON_TOKEN, exc)
        except Exception as exc:  # noqa: BLE001 - malformed provider answers of any kind
            return self._fail(request, REASON_TOKEN, exc)

        if user is not None and not user.is_active:
            logger.warning('SSO sign-in refused: inactive account (user_id=%s)', user.pk)
            return self._fail(request, REASON_NOT_ALLOWED)

        if user:
            # A silent session refresh re-checks groups but skips auth.login(),
            # so last_login would go stale; the API read gate relies on it.
            type(user).objects.filter(pk=user.pk).update(last_login=timezone.now())
            AuditEvent.log(
                AuditEvent.EventType.SSO_LOGIN_SUCCESS,
                request=request,
                user=user,
                details={'provider': issuer_host(), 'email': user.email},
            )
            if request and not self._is_refresh(request):
                from core.models import SiteSettings
                provider = SiteSettings.get().sso_provider_name
                messages.success(request, f'Signed in via {provider}.')
        elif is_oidc_attempt:
            return self._fail(request, REASON_NOT_ALLOWED)

        return user


def is_oidc_session(session):
    """True when the session was signed in by an OIDC backend."""
    backend = session.get(BACKEND_SESSION_KEY)
    if not backend:
        return False
    try:
        return issubclass(import_string(backend), OIDCAuthenticationBackend)
    except (ImportError, TypeError):
        return False


def last_provider_check(session):
    """Time of the last successful check at the provider, or None.

    oidc_validated_at; a session without the stamp counts from
    oidc_id_token_expiration - OIDC_RENEW_ID_TOKEN_EXPIRY_SECONDS. None when
    neither key is present; 0.0 for an unparsable value (fails closed).
    """
    validated = session.get('oidc_validated_at')
    if validated is None:
        expiration = session.get('oidc_id_token_expiration')
        if expiration is None:
            return None
        try:
            return float(expiration) - settings.OIDC_RENEW_ID_TOKEN_EXPIRY_SECONDS
        except (TypeError, ValueError):
            return 0.0
    try:
        return float(validated)
    except (TypeError, ValueError):
        return 0.0


def past_hard_deadline(session):
    """True when the last successful check at the provider is older than
    OIDC_MAX_UNCHECKED_SECONDS (default 8 h, never below refresh interval +
    outage grace). With neither key the session is not judged here (the
    refresh path handles it).
    """
    validated = last_provider_check(session)
    if validated is None:
        return False
    return time.time() - validated > settings.OIDC_MAX_UNCHECKED_SECONDS


def oidc_session_expired(session):
    """True for an OIDC session past the hard deadline while SSO is configured."""
    if session is None or not sso_configured():
        return False
    return is_oidc_session(session) and past_hard_deadline(session)


def end_session_response(request, reason=REASON_SESSION_EXPIRED):
    """Log out and send the browser to the login page (HX-Redirect for htmx).

    One SSO_LOGIN_FAILED audit row with the fixed reason.
    """
    user = getattr(request, 'user', None)
    AuditEvent.log(
        AuditEvent.EventType.SSO_LOGIN_FAILED,
        request=request,
        user=user if user is not None and user.is_authenticated else None,
        details={'provider': issuer_host(), 'reason': reason},
    )
    auth.logout(request)
    login_url = resolve_url(settings.LOGIN_URL)
    if request.headers.get('HX-Request'):
        response = HttpResponse(status=200)
        response['HX-Redirect'] = login_url
        return response
    return HttpResponseRedirect(login_url)


class ConditionalSessionRefresh(SessionRefresh):
    """Session refresh at the provider, resolved by discovery.

    No-op when SSO is not configured and for the bearer-key API. For a session
    of the OIDC backend it enforces a hard deadline on every method: a session
    without a successful check at the provider for OIDC_MAX_UNCHECKED_SECONDS
    ends (a plain GET is refreshed silently instead). A due
    refresh (GET only, library rules) redirects to the discovered
    authorization endpoint with prompt=none. When discovery is unavailable a
    due refresh is skipped only inside the outage grace
    (OIDC_OUTAGE_GRACE_SECONDS since the last successful check); beyond it the
    session ends with the reason 'discovery_unavailable'.
    """

    @cached_property
    def oidc_route_paths(self):
        return {reverse(name) for name in (
            'oidc_authentication_init', 'oidc_authentication_callback', 'oidc_logout')}

    def process_request(self, request):
        if not sso_configured():
            return None
        if request.path.startswith('/api/v1/') or request.path == '/mcp':
            # Bearer-key API and MCP endpoint: a stale browser session cookie must
            # not turn a JSON response into a redirect to the identity provider.
            return None
        if not is_oidc_session(request.session):
            return None
        if request.path not in self.oidc_route_paths and past_hard_deadline(request.session):
            return self._past_deadline(request)
        if not self.is_refreshable_url(request):
            return None
        try:
            expiration = float(request.session.get('oidc_id_token_expiration', 0))
        except (TypeError, ValueError):
            expiration = 0
        if expiration > time.time():
            return None
        try:
            metadata = get_provider_metadata()
        except DiscoveryError:
            validated = last_provider_check(request.session)
            if validated is not None and time.time() - validated < settings.OIDC_OUTAGE_GRACE_SECONDS:
                # Inside the outage grace: retried on the next request.
                return None
            logger.info('SSO session past the outage grace without discovery, signed out')
            return end_session_response(request, REASON_DISCOVERY)
        return self._refresh(request, metadata)

    def _refresh(self, request, metadata):
        # Shared instance, but the value is identical for every request.
        self.OIDC_OP_AUTHORIZATION_ENDPOINT = metadata['authorization_endpoint']
        return super().process_request(request)

    def _past_deadline(self, request):
        """A plain GET is refreshed silently; anything else ends the session.

        The callback ends the session on a refusal and on an outage beyond the
        grace. A POST is never replayed: the user signs in again.
        """
        if self.is_refreshable_url(request) and not request.headers.get('HX-Request'):
            try:
                metadata = get_provider_metadata()
            except DiscoveryError:
                metadata = None
            if metadata is not None:
                # The library refreshes only an expired token: force it.
                request.session['oidc_id_token_expiration'] = 0
                return self._refresh(request, metadata)
        logger.info('SSO session past the refresh deadline, signed out')
        return end_session_response(request)


def provider_logout_url(request):
    """RP-initiated logout URL of the provider, or the local login page.

    Uses end_session_endpoint from discovery when published, with
    post_logout_redirect_uri and client_id appended. Never returns None.
    """
    # Providers match the URI exactly: the same language prefix for everybody.
    with translation.override(settings.LANGUAGE_CODE):
        local = request.build_absolute_uri(reverse(settings.LOGOUT_REDIRECT_URL))
    if not sso_configured():
        return local
    try:
        metadata = get_provider_metadata()
    except DiscoveryError:
        return local
    endpoint = metadata.get('end_session_endpoint')
    if not endpoint:
        return local
    parts = urlsplit(endpoint)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k not in ('post_logout_redirect_uri', 'client_id')]
    query += [('post_logout_redirect_uri', local), ('client_id', settings.OIDC_RP_CLIENT_ID)]
    return urlunsplit(parts._replace(query=urlencode(query)))

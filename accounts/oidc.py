"""
Azure AD SSO via OpenID Connect.

Custom backend for mozilla-django-oidc that:
- Finds the account by issuer + subject of the ID token (accounts.UserIdentity),
  never by the email address
- Verifies Azure AD group membership against SiteSettings.sso_allowed_group_ids
- Auto-creates Django users on first SSO login (if sso_auto_create_users=True)
- Sets UserProfile.is_sso_user=True and set_unusable_password()
- Logs SSO events to AuditEvent
"""
import logging
from urllib.parse import urlencode

import requests
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.core.exceptions import SuspiciousOperation
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from mozilla_django_oidc.auth import OIDCAuthenticationBackend
from mozilla_django_oidc.middleware import SessionRefresh

from accounts.models import AuditEvent, Organization, UserIdentity

logger = logging.getLogger('inkscriptio')

# Claims that identify the account: always taken from the verified ID token.
IDENTITY_CLAIMS = ('iss', 'sub', 'tid')


class InkscriptioOIDCBackend(OIDCAuthenticationBackend):
    """Custom OIDC backend for Azure AD with group-based access control."""

    def get_userinfo(self, access_token, id_token, payload):
        """Merge userinfo endpoint claims with ID token payload.

        Azure AD does not include the 'groups' claim in the userinfo endpoint
        response — it is only present in the ID token. mozilla-django-oidc uses
        userinfo endpoint claims for verify_claims(), so we must merge them here.
        """
        userinfo = super().get_userinfo(access_token, id_token, payload)
        # Pull claims from ID token that are absent from userinfo (e.g. 'groups')
        for key, value in payload.items():
            if key not in userinfo:
                userinfo[key] = value
        # The ID token is signature-checked, the userinfo response is not.
        for key in IDENTITY_CLAIMS:
            if key in payload:
                userinfo[key] = payload[key]
        return userinfo

    def filter_users_by_claims(self, claims):
        """Find the account bound to the issuer + subject of the claims."""
        return self.UserModel.objects.filter(
            identities__issuer=claims.get('iss', ''),
            identities__subject=claims.get('sub', ''),
        )

    def get_or_create_user(self, access_token, id_token, payload):
        """Return the account bound to the identity, binding or creating it when allowed."""
        claims = self.get_userinfo(access_token, id_token, payload)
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
                    user=user, issuer=claims['iss'], subject=claims['sub'],
                    email_at_link=self._email(claims),
                )
            self._refresh_identity(identity, claims)
            return self.update_user(user, claims)

    @staticmethod
    def _email(claims):
        return (claims.get('email') or '').strip().lower()

    def _refuse(self, reason, claims, user=None):
        """Record why the identity was not bound. No email address in the details."""
        logger.warning('SSO sign-in refused: %s (issuer=%s)', reason, claims.get('iss'))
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
        groups = claims.get('groups')
        identity.tenant_id = claims.get('tid') or ''
        identity.groups = list(groups) if isinstance(groups, (list, tuple)) else []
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
        """Verify the identity claims and membership in an allowed Azure AD group."""
        verified = super().verify_claims(claims)
        if not verified:
            return False

        if not claims.get('iss') or not claims.get('sub'):
            logger.warning("SSO login denied: ID token without issuer or subject")
            return False
        expected_tenant = getattr(settings, 'OIDC_EXPECTED_TENANT_ID', '')
        if expected_tenant and claims.get('tid') and claims['tid'] != expected_tenant:
            logger.warning("SSO login denied: ID token of another tenant")
            return False

        from core.models import SiteSettings
        site_settings = SiteSettings.get()
        if not site_settings.sso_enabled:
            logger.warning("SSO login denied: SSO is disabled in Site Settings")
            return False
        allowed_groups = site_settings.sso_allowed_group_ids

        # Empty list = allow all users from tenant (dev/testing)
        if not allowed_groups:
            return True

        user_groups = claims.get('groups', [])
        if not set(user_groups) & set(allowed_groups):
            email = claims.get('email', 'unknown')
            logger.warning(f"SSO login denied for {email}: not in allowed groups")
            return False

        return True

    def create_user(self, claims):
        """Create Django user from OIDC claims on first SSO login."""
        from core.models import SiteSettings
        site_settings = SiteSettings.get()

        if not site_settings.sso_auto_create_users:
            logger.warning(f"SSO auto-create disabled, denying new user: {claims.get('email')}")
            return None

        email = claims.get('email', '').strip().lower()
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

        # UserProfile is auto-created by signal — set is_sso_user
        user.refresh_from_db()
        if hasattr(user, 'profile'):
            user.profile.is_sso_user = True
            user.profile.save(update_fields=['is_sso_user'])

        logger.info(f"SSO: created new user {email}")

        # Queue welcome email (SSO variant) — after transaction commits
        try:
            if site_settings.email_notifications_enabled and settings.EMAIL_HOST:
                from django.db import transaction
                from core.notifications import send_notification_email
                user_id = user.id
                transaction.on_commit(lambda: send_notification_email.delay('welcome', user_id))
        except Exception as e:
            logger.error(f"Failed to queue SSO welcome email for {email}: {e}")

        # Queue admin notification about new SSO user — after transaction commits
        try:
            if site_settings.email_notifications_enabled and site_settings.sso_admin_notification_enabled and settings.EMAIL_HOST:
                from django.db import transaction
                from core.notifications import notify_admins_sso_registration
                user_id = user.id
                transaction.on_commit(lambda: notify_admins_sso_registration.delay(user_id))
        except Exception as e:
            logger.error(f"Failed to queue SSO admin notification for {email}: {e}")

        return user

    def update_user(self, user, claims):
        """Update user email and name from OIDC claims on each login."""
        changed = []
        email = claims.get('email', '').strip().lower()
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
            logger.info(f"SSO: updated {', '.join(changed)} for {user.username}")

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

    async def aauthenticate(self, request, **kwargs):
        """Django 5.2 calls this for async sign-in. ModelBackend would check a
        password here; run the sync OIDC path instead, which never does."""
        return await sync_to_async(self.authenticate)(request, **kwargs)

    def authenticate(self, request, **kwargs):
        """Override to add audit logging."""
        try:
            user = super().authenticate(request, **kwargs)
        except requests.exceptions.HTTPError as e:
            logger.error(f"SSO authentication failed due to HTTP error (misconfiguration?): {e}")
            if request:
                messages.error(
                    request,
                    'SSO sign-in failed due to a configuration error. '
                    'Please contact your administrator.',
                )
            AuditEvent.log(
                AuditEvent.EventType.SSO_LOGIN_FAILED,
                request=request,
                details={'provider': 'azure_ad', 'error': str(e)},
            )
            return None

        if user:
            # A silent session refresh re-checks groups but skips auth.login(),
            # so last_login would go stale; the API read gate relies on it.
            type(user).objects.filter(pk=user.pk).update(last_login=timezone.now())
            AuditEvent.log(
                AuditEvent.EventType.SSO_LOGIN_SUCCESS,
                request=request,
                user=user,
                details={'provider': 'azure_ad', 'email': user.email},
            )
            if request:
                from core.models import SiteSettings
                provider = SiteSettings.get().sso_provider_name
                messages.success(request, f'Signed in via {provider}.')
        else:
            # Only log SSO failure if this was actually an OIDC auth attempt
            # (not a password login falling through from ModelBackend).
            # mozilla-django-oidc passes nonce/code_verifier in kwargs (not code).
            is_oidc_attempt = request and (
                kwargs.get('nonce') or kwargs.get('code_verifier')
                or request.GET.get('code')
            )
            if is_oidc_attempt:
                AuditEvent.log(
                    AuditEvent.EventType.SSO_LOGIN_FAILED,
                    request=request,
                    details={'provider': 'azure_ad'},
                )
                # Generic message — no details about groups/reasons (security)
                messages.error(
                    request,
                    'SSO sign-in failed. Your account may not have access '
                    'to this application. Please contact your administrator.',
                )

        return user


class ConditionalSessionRefresh(SessionRefresh):
    """SessionRefresh middleware that's a no-op when OIDC is not configured."""

    def process_request(self, request):
        if not getattr(settings, 'OIDC_RP_CLIENT_ID', ''):
            return None
        if request.path.startswith('/api/v1/') or request.path == '/mcp':
            # Bearer-key API and MCP endpoint: a stale browser session cookie must
            # not turn a JSON response into a redirect to the identity provider.
            return None
        return super().process_request(request)


def provider_logout_url(request):
    """Build Azure AD logout URL for single sign-out."""
    import os
    tenant = os.getenv('AZURE_SSO_TENANT_ID', '')
    if not tenant:
        return None
    post_logout = request.build_absolute_uri(reverse(settings.LOGOUT_REDIRECT_URL))
    return (
        f'https://login.microsoftonline.com/{tenant}/oauth2/v2.0/logout'
        f'?{urlencode({"post_logout_redirect_uri": post_logout})}'
    )

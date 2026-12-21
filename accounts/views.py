from django.utils.http import url_has_allowed_host_and_scheme
import secrets
import logging
from django.shortcuts import redirect, render
from django.contrib.auth import logout as auth_logout, authenticate, login as auth_login
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponseBadRequest
from django.conf import settings
from django_ratelimit.decorators import ratelimit

from core.sharepoint import (
    is_azure_ad_configured,
    get_authorization_url,
    exchange_code_for_token,
)
from django.utils.translation import gettext as _
from core.utils import log_security_event, get_client_ip
from accounts.models import AuditEvent
from accounts.oidc_discovery import sso_configured

logger = logging.getLogger(__name__)


def _safe_next_url(request, candidate, default):
    """Return `candidate` only if it stays on this host; otherwise `default`.

    Prevents open redirects through the `next` parameter or Referer header.
    """
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return default


@ratelimit(key='ip', rate=getattr(settings, 'RATELIMIT_LOGIN_RATE', '5/m'), method='POST', block=True)
def login(request):
    """Custom login view with rate limiting."""
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is not None:
            auth_login(request, user)
            log_security_event(
                'LOGIN_SUCCESS',
                f'User "{username}" logged in successfully',
                request,
                level='INFO'
            )
            # Audit log
            AuditEvent.log(
                AuditEvent.EventType.LOGIN_SUCCESS,
                request=request,
                user=user,
            )
            return redirect(_safe_next_url(request, request.GET.get('next'), settings.LOGIN_REDIRECT_URL))
        else:
            log_security_event(
                'LOGIN_FAILED',
                f'Failed login attempt for username "{username}"',
                request,
                level='WARNING'
            )
            # Audit log (no user, just username); the backend already wrote
            # its own row when it refused an SSO-linked account
            if not getattr(request, 'sso_password_refused', False):
                AuditEvent.log(
                    AuditEvent.EventType.LOGIN_FAILED,
                    request=request,
                    username=username,
                )
            messages.error(request, _('Invalid username or password.'))

    # SSO context
    from core.models import SiteSettings
    site_settings = SiteSettings.get()
    context = {
        'sso_enabled': site_settings.sso_enabled and sso_configured(),
        'sso_provider_name': site_settings.sso_provider_name,
    }
    return render(request, 'accounts/login.html', context)


def logout(request):
    """Handle logout - POST logs out, GET redirects to login."""
    if request.method == 'POST':
        # Log before logout (while user is still available)
        if request.user.is_authenticated:
            AuditEvent.log(
                AuditEvent.EventType.LOGOUT,
                request=request,
                user=request.user,
            )
        auth_logout(request)
        messages.success(request, _('You have been logged out.'))
    return redirect('accounts:login')


@ratelimit(key='user', rate='10/h', method='GET', block=True)
@login_required
def microsoft_login(request):
    """
    Initiate Microsoft OAuth2 flow for SharePoint access.
    Stores the return URL in session to redirect back after auth.
    """
    if not is_azure_ad_configured():
        messages.error(request, _('Microsoft integration is not configured.'))
        return redirect('core:upload')

    # Store return URL (where to go after successful auth)
    return_url = request.GET.get('next', request.META.get('HTTP_REFERER', '/upload/'))
    request.session['microsoft_auth_return_url'] = _safe_next_url(request, return_url, '/upload/')

    # Generate state for CSRF protection
    state = secrets.token_urlsafe(32)
    request.session['microsoft_auth_state'] = state

    # Redirect to Microsoft login
    auth_url = get_authorization_url(state)
    return redirect(auth_url)


@ratelimit(key='user', rate='10/h', method='GET', block=True)
@login_required
def microsoft_callback(request):
    """
    Handle OAuth2 callback from Microsoft.
    Exchange code for tokens and store in session.
    """
    # Check for errors from Microsoft
    error = request.GET.get('error')
    if error:
        error_description = request.GET.get('error_description', 'Unknown error')
        messages.error(request, _('Microsoft login failed: %(error)s') % {'error': error_description})
        return redirect('core:upload')

    # Verify state (CSRF protection)
    state = request.GET.get('state')
    expected_state = request.session.pop('microsoft_auth_state', None)

    if not state or state != expected_state:
        return HttpResponseBadRequest('Invalid state parameter')

    # Get authorization code
    code = request.GET.get('code')
    if not code:
        messages.error(request, _('No authorization code received.'))
        return redirect('core:upload')

    # Exchange code for tokens
    token_result = exchange_code_for_token(code)

    if not token_result['success']:
        messages.error(request, _('Failed to get access token: %(error)s') % {'error': token_result['error']})
        return redirect('core:upload')

    # Store tokens in session (encrypted by Django session backend)
    request.session['microsoft_access_token'] = token_result['access_token']
    request.session['microsoft_refresh_token'] = token_result.get('refresh_token')
    request.session['microsoft_token_expires'] = token_result.get('expires_in', 3600)

    messages.success(request, _('Successfully connected to Microsoft. You can now download SharePoint files.'))

    # Redirect back to original page
    return_url = request.session.pop('microsoft_auth_return_url', '/upload/')
    return redirect(_safe_next_url(request, return_url, '/upload/'))


@login_required
def microsoft_disconnect(request):
    """Remove Microsoft tokens from session."""
    request.session.pop('microsoft_access_token', None)
    request.session.pop('microsoft_refresh_token', None)
    request.session.pop('microsoft_token_expires', None)
    messages.info(request, _('Disconnected from Microsoft.'))
    return redirect(request.META.get('HTTP_REFERER', '/upload/'))


@ratelimit(key='ip', rate='5/m', method='GET', block=True)
def demo_login(request, token):
    """Auto-login via signed demo link."""
    from django.core.signing import TimestampSigner, BadSignature, SignatureExpired
    from core.models import SiteSettings

    site_settings = SiteSettings.get()
    signer = TimestampSigner(salt='demo-login')

    # Validate token
    try:
        data = signer.unsign(token, max_age=None)
        parts = data.split(':')
        if len(parts) != 3:
            raise BadSignature('Invalid token format')
        user_pk, max_age_str, nonce = parts
        max_age = int(max_age_str)
        # Re-verify with actual max_age
        signer.unsign(token, max_age=max_age)
    except SignatureExpired:
        log_security_event('DEMO_LOGIN_EXPIRED', 'Expired demo link used', request, level='WARNING')
        AuditEvent.log(AuditEvent.EventType.DEMO_LOGIN_FAILED, request=request, details={
            'reason': 'expired', 'token_prefix': token[:8],
        })
        return render(request, 'core/demo_link_invalid.html', status=403)
    except (BadSignature, ValueError, OverflowError):
        log_security_event('DEMO_LOGIN_INVALID', 'Invalid demo link used', request, level='WARNING')
        AuditEvent.log(AuditEvent.EventType.DEMO_LOGIN_FAILED, request=request, details={
            'reason': 'invalid_signature', 'token_prefix': token[:8],
        })
        return render(request, 'core/demo_link_invalid.html', status=403)

    # Load and verify user
    from django.contrib.auth.models import User
    try:
        user = User.objects.get(pk=user_pk, is_active=True)
    except User.DoesNotExist:
        AuditEvent.log(AuditEvent.EventType.DEMO_LOGIN_FAILED, request=request, details={
            'reason': 'user_not_found', 'token_prefix': token[:8],
        })
        return render(request, 'core/demo_link_invalid.html', status=403)

    # Verify this is the configured demo user
    if not site_settings.demo_user or site_settings.demo_user.pk != user.pk:
        AuditEvent.log(AuditEvent.EventType.DEMO_LOGIN_FAILED, request=request, details={
            'reason': 'user_mismatch', 'token_prefix': token[:8],
        })
        return render(request, 'core/demo_link_invalid.html', status=403)

    # Verify nonce matches current active link
    if not site_settings.demo_link_nonce or nonce != site_settings.demo_link_nonce:
        AuditEvent.log(AuditEvent.EventType.DEMO_LOGIN_FAILED, request=request, details={
            'reason': 'revoked', 'token_prefix': token[:8],
        })
        return render(request, 'core/demo_link_invalid.html', status=403)

    # An account linked to SSO signs in through SSO only
    from accounts.backends import has_sso_identity
    if has_sso_identity(user):
        AuditEvent.log(AuditEvent.EventType.DEMO_LOGIN_FAILED, request=request, details={
            'reason': 'sso_account', 'token_prefix': token[:8],
        })
        return render(request, 'core/demo_link_invalid.html', status=403)

    # Login and audit
    auth_login(request, user, backend='accounts.backends.PasswordBackend')
    log_security_event('DEMO_LOGIN_SUCCESS', f'Demo login as "{user.username}"', request, level='INFO')
    AuditEvent.log(AuditEvent.EventType.DEMO_LOGIN, request=request, user=user, details={
        'token_prefix': token[:8], 'demo_username': user.username,
    })
    return redirect(settings.LOGIN_REDIRECT_URL)

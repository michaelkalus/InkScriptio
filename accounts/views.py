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

logger = logging.getLogger(__name__)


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
            next_url = request.GET.get('next', settings.LOGIN_REDIRECT_URL)
            return redirect(next_url)
        else:
            log_security_event(
                'LOGIN_FAILED',
                f'Failed login attempt for username "{username}"',
                request,
                level='WARNING'
            )
            # Audit log (no user, just username)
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
        'sso_enabled': site_settings.sso_enabled and bool(getattr(settings, 'OIDC_RP_CLIENT_ID', '')),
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
    request.session['microsoft_auth_return_url'] = return_url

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
    return redirect(return_url)


@login_required
def microsoft_disconnect(request):
    """Remove Microsoft tokens from session."""
    request.session.pop('microsoft_access_token', None)
    request.session.pop('microsoft_refresh_token', None)
    request.session.pop('microsoft_token_expires', None)
    messages.info(request, _('Disconnected from Microsoft.'))
    return redirect(request.META.get('HTTP_REFERER', '/upload/'))

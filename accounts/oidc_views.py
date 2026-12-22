"""OIDC authentication request and callback views backed by discovery.

The callback decides before the library runs whether it answers an
interactive sign-in or a silent session refresh. A refused refresh ends the
session, a provider outage keeps it for at most OIDC_OUTAGE_GRACE_SECONDS
since the last successful check, a failed interactive attempt leaves an
existing session alone, and a callback with an unknown state changes nothing.
"""
import time

from django.conf import settings
from django.contrib import auth, messages
from django.http import HttpResponseRedirect
from django.shortcuts import redirect, resolve_url
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit
from mozilla_django_oidc.views import OIDCAuthenticationCallbackView, OIDCAuthenticationRequestView

from accounts.models import AuditEvent
from accounts.oidc import (
    MESSAGE_CONFIG_ERROR,
    OUTAGE_REASONS,
    REASON_DISCOVERY,
    REASON_SUBJECT_CHANGED,
    is_oidc_session,
    last_provider_check,
)
from accounts.oidc_discovery import DiscoveryError, get_provider_metadata, issuer_host, sso_configured

INTERACTIVE = 'interactive'
REFRESH = 'refresh'


class InkscriptioAuthenticationRequestView(OIDCAuthenticationRequestView):
    """Start the code flow at the authorization endpoint from discovery."""

    # Per client IP, so anonymous hits during an outage cannot flood the audit table.
    @method_decorator(ratelimit(key='ip', rate='30/m', method='GET', block=True))
    def get(self, request):
        from core.models import SiteSettings
        if not sso_configured() or not SiteSettings.get().sso_enabled:
            return redirect('accounts:login')
        try:
            metadata = get_provider_metadata()
        except DiscoveryError:
            messages.error(request, MESSAGE_CONFIG_ERROR)
            AuditEvent.log(
                AuditEvent.EventType.SSO_LOGIN_FAILED,
                request=request,
                details={'provider': issuer_host(), 'reason': REASON_DISCOVERY},
            )
            return redirect('accounts:login')
        self.OIDC_OP_AUTH_ENDPOINT = metadata['authorization_endpoint']
        return super().get(request)


class InkscriptioCallbackView(OIDCAuthenticationCallbackView):
    """Callback that tells interactive sign-in and silent refresh apart."""

    # None until a callback with a known state reaches the library.
    callback_kind = None
    prior_user = None

    @property
    def failure_url(self):
        return resolve_url(settings.OIDC_LOGIN_REDIRECT_URL_FAILURE)

    def get(self, request):
        # Read before the library replaces request.session with a fresh copy.
        user = request.user
        is_refresh = bool(user.is_authenticated and is_oidc_session(request.session))
        prior_user = user if user.is_authenticated else None

        state = request.GET.get('state')
        states = request.session.get('oidc_states')
        known_state = bool(state) and isinstance(states, dict) and state in states

        if not known_state:
            if request.GET.get('error'):
                # The library would log any signed-in user out here, so a
                # crafted link could sign people out. Change nothing.
                return HttpResponseRedirect(self.failure_url)
            # Library behaviour (redirect or 400); nobody is logged out.
            return super().get(request)

        if request.GET.get('error'):
            if is_refresh:
                # The provider wants the user to sign in again: log out.
                return super().get(request)
            # A failed interactive attempt leaves the existing session alone;
            # the state is spent so it cannot be replayed.
            del request.session['oidc_states'][state]
            request.session.modified = True
            return HttpResponseRedirect(self.failure_url)

        self.callback_kind = REFRESH if is_refresh else INTERACTIVE
        self.prior_user = prior_user
        return super().get(request)

    def login_success(self):
        if self.callback_kind == REFRESH and self.user.pk != self.prior_user.pk:
            # The provider session now belongs to somebody else.
            AuditEvent.log(
                AuditEvent.EventType.SSO_LOGIN_FAILED,
                request=self.request,
                user=self.prior_user,
                details={'provider': issuer_host(), 'reason': REASON_SUBJECT_CHANGED},
            )
            auth.logout(self.request)
            return HttpResponseRedirect(self.failure_url)
        response = super().login_success()
        self.request.session['oidc_validated_at'] = time.time()
        return response

    def login_failure(self):
        if self.callback_kind != REFRESH:
            return HttpResponseRedirect(self.failure_url)
        session = self.request.session
        reason = getattr(self.request, 'oidc_failure_reason', None)
        if reason in OUTAGE_REASONS:
            # Same rule as the middleware: a session without the stamp counts
            # from its token expiration.
            validated = last_provider_check(session)
            if validated is None:
                validated = 0
            if time.time() - validated < settings.OIDC_OUTAGE_GRACE_SECONDS:
                # Retry in a minute. oidc_validated_at is never moved on
                # failure; a derived value is stored as it is, so moving the
                # expiration below cannot slide the grace forward.
                session['oidc_validated_at'] = validated
                session['oidc_id_token_expiration'] = time.time() + 60
                return HttpResponseRedirect(self.success_url)
        auth.logout(self.request)
        return HttpResponseRedirect(self.failure_url)

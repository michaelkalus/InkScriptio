"""Bearer API-key authentication for the device API."""
import logging
from datetime import timedelta
from functools import wraps

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.utils.translation import gettext_lazy
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables
from django_ratelimit.core import is_ratelimited

from accounts.models import ApiKey, AuditEvent

security_logger = logging.getLogger('security')

TOKEN_MAX_LENGTH = 128
LAST_USED_THROTTLE_SECONDS = 60
FAILED_AUTH_RATE = '30/m'


def _unauthorized(message: str) -> JsonResponse:
    return JsonResponse({'error': message}, status=401)


def api_key_required(view_func):
    """Authenticate via `Authorization: Bearer ink_…`.

    On success sets request.user (key owner) and request.api_key.
    All failure responses are JSON. The presented token is never logged.
    """
    @wraps(view_func)
    @sensitive_variables('header', 'parts')
    def wrapper(request, *args, **kwargs):
        header = request.META.get('HTTP_AUTHORIZATION', '')
        parts = header.split()
        if (
            len(parts) != 2
            or parts[0] != 'Bearer'
            or len(parts[1]) > TOKEN_MAX_LENGTH
            or not parts[1].startswith(ApiKey.KEY_PREFIX)
        ):
            return _unauthorized('missing or invalid authorization header')

        key_hash = ApiKey.hash_key(parts[1])
        api_key = (
            ApiKey.objects.select_related('owner')
            .filter(key_hash=key_hash, is_active=True, owner__is_active=True)
            .first()
        )
        if api_key is None:
            # IP-based limit against DB-lookup / log amplification from invalid keys
            limited = is_ratelimited(
                request, group='api_failed_auth', key='ip',
                rate=FAILED_AUTH_RATE, increment=True,
            )
            if limited:
                response = JsonResponse({'error': 'rate limited'}, status=429)
                response['Retry-After'] = '60'
                return response
            AuditEvent.log(
                AuditEvent.EventType.API_AUTH_FAILED,
                request=request,
                details={'path': request.path},
            )
            security_logger.warning(
                'API auth failed: invalid key, path=%s', request.path)
            return _unauthorized('invalid api key')

        now = timezone.now()
        cutoff = now - timedelta(seconds=LAST_USED_THROTTLE_SECONDS)
        ApiKey.objects.filter(
            Q(last_used_at__isnull=True) | Q(last_used_at__lt=cutoff),
            pk=api_key.pk,
        ).update(last_used_at=now)

        request.user = api_key.owner
        request.api_key = api_key
        return view_func(request, *args, **kwargs)

    return wrapper


def sign_in_expired(user, site) -> bool:
    """True when the user's last web sign-in is older than the SiteSettings limit.

    Bounds how long API reads (the `read` scope), the `automation` scope and
    outgoing automation steps outlive the owner's access: a person removed
    from the SSO group can no longer sign in, so these stop too.
    """
    days = site.api_read_sign_in_max_age_days
    if not days:
        return False
    if user.last_login is None:
        return True
    return user.last_login < timezone.now() - timedelta(days=days)


SIGN_IN_REASON = gettext_lazy(
    'Not delivered: sign in to the web application to allow outgoing steps again.')


def outward_blocked(owner, site) -> bool:
    """True when the owner's web sign-in is too old for content to leave."""
    return sign_in_expired(owner, site)


# Scopes that read transcription content: secure mode and the sign-in age apply.
CONTENT_READ_SCOPES = ('read', 'automation')


def automation_reads_allowed(site) -> bool:
    """Lock-down for `automation` keys: one admin switch cuts every one off."""
    return bool(site.automations_enabled and site.webhooks_enabled())


def api_v1_endpoint(scope=None, methods=('GET',)):
    """Decorator for /api/v1/ views.

    `scope` is None (any key), one scope or a tuple of accepted scopes; the
    first accepted scope the key holds is its effective scope, stored as
    request.api_scope (None when the view takes any key).

    Order: method (405) -> master switch (403) -> Bearer auth (401) ->
    scope (403 `insufficient scope`, `required` = the first accepted scope) ->
    for `automation` the lock-down (403 `automation disabled`) -> secure mode
    for `read` and `automation` (403) -> stale web sign-in for `read` and
    `automation` (403 `sign in again`). Rate limiting stays a separate
    @ratelimit on each view (applied inside this decorator).
    """
    accepted = (scope,) if isinstance(scope, str) else tuple(scope or ())

    def decorator(view_func):
        @csrf_exempt
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if request.method not in methods:
                response = JsonResponse({'error': 'method not allowed'}, status=405)
                response['Allow'] = ', '.join(methods)
                return response
            from core.models import SiteSettings
            if not SiteSettings.get().api_enabled:
                return JsonResponse({'error': 'api disabled'}, status=403)
            return authed_with_scope(request, *args, **kwargs)

        def checked(request, *args, **kwargs):
            request.api_scope = None
            if accepted:
                effective = request.api_key.effective_scope(accepted)
                if effective is None:
                    return JsonResponse(
                        {'error': 'insufficient scope', 'required': accepted[0]},
                        status=403)
                request.api_scope = effective
                if effective in CONTENT_READ_SCOPES:
                    from core.models import SiteSettings
                    # The settings are loaded before the secure-mode check only
                    # for the automation lock-down; a `read` key keeps the order
                    # of work it always had (secure mode, then the settings).
                    site = None
                    if effective == 'automation':
                        site = SiteSettings.get()
                        if not automation_reads_allowed(site):
                            return JsonResponse({'error': 'automation disabled'}, status=403)
                    if request.user.profile.is_summarization_secure:
                        return JsonResponse({'error': 'secure mode'}, status=403)
                    if sign_in_expired(request.user, site or SiteSettings.get()):
                        return JsonResponse({'error': 'sign in again'}, status=403)
            return view_func(request, *args, **kwargs)

        authed_with_scope = api_key_required(checked)
        return wrapper
    return decorator

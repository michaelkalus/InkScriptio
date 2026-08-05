"""Bearer API-key authentication for the device API."""
import logging
from datetime import timedelta
from functools import wraps

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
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
                return JsonResponse({'error': 'rate limited'}, status=429)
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

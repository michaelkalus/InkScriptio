"""Read endpoints of API v1 (stubs, replaced in later tasks)."""
from django.http import JsonResponse
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_v1_endpoint
from core.models import SiteSettings


@api_v1_endpoint()
@ratelimit(key='user', rate='30/m', block=True)
def me(request):
    user = request.user
    site = SiteSettings.get()
    return JsonResponse({
        'user': {
            'username': user.get_username(),
            'name': user.get_full_name().strip() or user.get_username(),
        },
        'key': {
            'name': request.api_key.name,
            'prefix': request.api_key.key_prefix,
            'scopes': list(request.api_key.scopes or []),
        },
        'sharing_enabled': bool(site.sharing_enabled),
        'read_blocked_by_secure_mode': bool(user.profile.is_summarization_secure),
    })


@api_v1_endpoint(scope='read')
@ratelimit(key='user', rate='120/m', block=True)
def transcription_list(request):
    return JsonResponse({})

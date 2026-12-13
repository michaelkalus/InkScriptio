"""Read endpoints of API v1 (stubs, replaced in later tasks)."""
from django.http import JsonResponse
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_v1_endpoint


@api_v1_endpoint()
@ratelimit(key='user', rate='30/m', block=True)
def me(request):
    return JsonResponse({})


@api_v1_endpoint(scope='read')
@ratelimit(key='user', rate='120/m', block=True)
def transcription_list(request):
    return JsonResponse({})

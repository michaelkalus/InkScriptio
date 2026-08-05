"""Device API endpoints (Bearer-token JSON API, outside i18n).

Contract consumed by ai-noter-device firmware — field names job_id,
status, transcript and the status enum queued/processing/done/error
are fixed. All responses (including errors) are English JSON.
"""
import logging

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_key_required
from core.models import Transcription

logger = logging.getLogger(__name__)

STATUS_MAP = {
    Transcription.Status.PENDING: 'queued',
    Transcription.Status.DOWNLOADING: 'queued',
    Transcription.Status.PROCESSING: 'processing',
    Transcription.Status.COMPLETED: 'done',
    Transcription.Status.FAILED: 'error',
    Transcription.Status.CANCELLED: 'error',
}


def _method_not_allowed() -> JsonResponse:
    return JsonResponse({'error': 'method not allowed'}, status=405)


@csrf_exempt
@api_key_required
@ratelimit(key='user', rate='30/m', block=True)
def ping(request):
    if request.method != 'GET':
        return _method_not_allowed()
    return JsonResponse({'status': 'ok'})

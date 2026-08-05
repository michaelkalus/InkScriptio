"""Device API endpoints (Bearer-token JSON API, outside i18n).

Contract consumed by ai-noter-device firmware — field names job_id,
status, transcript and the status enum queued/processing/done/error
are fixed. All responses (including errors) are English JSON.
"""
import logging
import uuid as uuid_module

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_key_required
from core.models import AIToolResult, Transcription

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


@csrf_exempt
@api_key_required
@ratelimit(key='user', rate='120/m', block=True)
def recording_status(request, job_id):
    if request.method != 'GET':
        return _method_not_allowed()
    try:
        job_uuid = uuid_module.UUID(job_id)
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'not found'}, status=404)

    transcription = Transcription.objects.filter(
        pk=job_uuid, owner=request.user).first()
    if transcription is None:
        return JsonResponse({'error': 'not found'}, status=404)

    api_status = STATUS_MAP.get(transcription.status, 'processing')
    payload = {'status': api_status}

    if api_status == 'done':
        payload['transcript'] = transcription.text
        summary = (
            transcription.ai_results
            .filter(tool_type=AIToolResult.ToolType.SUMMARY)
            .order_by('-created_at')
        )
        for result in summary:
            if result.result.get('status') == 'completed':
                payload['summary'] = result.result.get('text', '')
                break
    elif api_status == 'error':
        payload['error'] = transcription.error_message or 'transcription cancelled'

    return JsonResponse(payload)

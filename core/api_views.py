"""Device API endpoints (Bearer-token JSON API, outside i18n).

Contract consumed by ai-noter-device firmware — field names job_id,
status, transcript and the status enum queued/processing/done/error
are fixed. All responses (including errors) are English JSON.
"""
import hashlib
import json
import logging
import re
import uuid as uuid_module
from urllib.parse import quote

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_key_required
from accounts.models import AuditEvent
from core import languages as transcription_languages
from core.models import AIToolResult, MediaFile, SiteSettings, Transcription
from core.tasks import transcribe_audio
from core.utils import validate_content_is_media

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


SUPPORTED_FORMATS = ['text', 'segments', 'txt', 'srt', 'vtt']


def _api_segments(transcription) -> list:
    """Stored segments -> API schema. Missing end / speaker are null, never
    inferred from neighbouring segments."""
    result = []
    for segment in transcription.segments or []:
        end = segment.get('end')
        result.append({
            'start': float(segment.get('start') or 0),
            'end': float(end) if end is not None else None,
            'speaker': segment.get('speaker') or None,
            'text': (segment.get('text') or '').strip(),
        })
    return result


def _apply_output_format(payload: dict, transcription, fmt: str, request) -> None:
    """Enrich a 'done' payload per ?format=. 'text' leaves it untouched."""
    if fmt == 'segments':
        segments = _api_segments(transcription)
        duration = transcription.display_duration
        payload.update({
            'language': transcription.language,
            'duration_s': float(duration) if duration is not None else None,
            'diarization': any(s['speaker'] for s in segments),
            'segments': segments,
        })
    elif fmt in ('txt', 'srt', 'vtt'):
        from core.export_utils import (
            generate_transcription_srt, generate_transcription_txt,
            generate_transcription_vtt,
        )
        if fmt == 'txt':
            # Same generator and request host as the UI TXT export -> byte-identical.
            payload['transcript'] = generate_transcription_txt(transcription, request=request)
        elif fmt == 'srt':
            payload['transcript'] = generate_transcription_srt(transcription)
        else:
            payload['transcript'] = generate_transcription_vtt(transcription)


def _job_status_payload(transcription) -> dict:
    """Device-facing status payload for a job. Single source of truth.

    Contract invariant: whenever status == 'done', the 'transcript' key is
    present in the SAME payload. complete() persists status + text + segments in
    one atomic UPDATE, so a COMPLETED row always carries its final text (empty
    only for a genuinely silent recording). Building every response here
    guarantees the invariant holds for ALL paths that can report 'done' -
    including the idempotent re-upload path, which previously returned 'done'
    with no 'transcript' and made the device store an empty file, then stop
    polling. done+'' is a valid FINAL state (silent clip); done without the key
    is never emitted, so the device can trust 'done' == "text is here".
    """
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
        # AI Act art. 50: the notice travels as metadata next to the content.
        # Only present when the admin has the notice switched on.
        site_settings = SiteSettings.get()
        disclosure = {}
        transcript_notice = site_settings.get_ai_disclosure('transcription')
        if transcript_notice:
            disclosure['transcript'] = transcript_notice
        if 'summary' in payload:
            summary_notice = site_settings.get_ai_disclosure('summary')
            if summary_notice:
                disclosure['summary'] = summary_notice
        if disclosure:
            payload['ai_disclosure'] = disclosure
    elif api_status == 'error':
        payload['error'] = transcription.error_message or (
            'cancelled' if transcription.status == Transcription.Status.CANCELLED
            else 'transcription failed')
    return payload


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
    fmt = request.GET.get('format') or 'text'
    if fmt not in SUPPORTED_FORMATS:
        return JsonResponse(
            {'error': 'unsupported format', 'supported': SUPPORTED_FORMATS},
            status=400)
    site_settings = SiteSettings.get()
    if not site_settings.is_api_format_allowed(fmt):
        # AI Act switch: formats without room for the AI notice as metadata are off.
        return JsonResponse(
            {'error': 'format disabled',
             'supported': [f for f in SUPPORTED_FORMATS
                           if site_settings.is_api_format_allowed(f)]},
            status=400)
    try:
        job_uuid = uuid_module.UUID(job_id)
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'not found'}, status=404)

    transcription = Transcription.objects.owned_by(request.user).filter(pk=job_uuid).first()
    if transcription is None:
        return JsonResponse({'error': 'not found'}, status=404)

    payload = _job_status_payload(transcription)
    if payload['status'] == 'done':
        _apply_output_format(payload, transcription, fmt, request)
    return JsonResponse(payload)


_META_STRIP = re.compile(r'[\x00-\x1f\x7f/\\]')


def _sanitize_meta_value(value, max_len: int) -> str:
    """Meta values are untrusted: strip control chars and path separators, truncate."""
    if not isinstance(value, str):
        return ''
    return _META_STRIP.sub('', value)[:max_len].strip()


_TRUTHY = {'true', '1', 'yes', 'on'}
_FALSY = {'false', '0', 'no', 'off'}


def _parse_meta_bool(value, default: bool) -> bool:
    """Coerce an untrusted meta value to bool. Missing key -> default.

    Firmware may send a real JSON bool, or a string ("true"/"1"). An
    unrecognized non-null value falls back to default rather than erroring.
    """
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in _TRUTHY:
            return True
        if lowered in _FALSY:
            return False
    return default


def _parse_meta(request) -> dict:
    """Best-effort parse of the 'meta' multipart part. Never raises."""
    raw = request.POST.get('meta')
    if raw is None and 'meta' in request.FILES:
        try:
            raw = request.FILES['meta'].read().decode('utf-8', errors='replace')
        except Exception:
            raw = None
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _build_upload_key(device_id: str, recording_id: str, namespace: str = '') -> str:
    """Idempotency key: percent-encoded device_id + ':' + percent-encoded recording_id.

    Percent-encoding can expand each sanitized value well beyond its original
    length (punctuation/space -> 3x, multi-byte UTF-8 -> up to 12x), which can
    overflow Transcription.api_upload_key's max_length=150. Fall back to a
    deterministic fixed-length digest in that case — idempotency semantics
    (same inputs -> same key) are preserved.

    namespace prefixes the key (e.g. 'note') so notes and recordings with the
    same device_id/recording_id never collide. Recordings use the empty
    namespace, so their key format is unchanged from before namespacing.
    """
    if not device_id or not recording_id:
        return ''
    key = quote(device_id, safe='') + ':' + quote(recording_id, safe='')
    if namespace:
        key = namespace + ':' + key
    if len(key) > 150:
        key = 'sha256:' + hashlib.sha256(key.encode()).hexdigest()
    return key


MAX_META_TAGS = 10


def _attach_tags(transcription, meta: dict, api_key) -> None:
    """Attach meta-supplied tags plus an auto-tag from the API key name.

    The auto-tag pairs every upload with the device/app that sent it (one
    key per device), so recordings are filterable in the existing tag UI
    with no firmware support. Meta tags are best-effort untrusted input —
    invalid entries are skipped, never an error.
    """
    from core.models import Tag

    raw = meta.get('tags')
    if isinstance(raw, str):
        raw = raw.split(',')
    if not isinstance(raw, list):
        raw = []

    names = [api_key.name] + [t for t in raw if isinstance(t, str)][:MAX_META_TAGS]
    for name in names:
        name = _META_STRIP.sub('', name).strip().lower()[:50]
        if not name:
            continue
        tag, _created = Tag.objects.get_or_create(
            name=name, owner=transcription.owner)
        transcription.tags.add(tag)


def _existing_job_response(transcription) -> JsonResponse:
    """Idempotent re-upload response for an already-known job.

    Uses the shared status payload so a re-upload of a job that already finished
    reports 'done' WITH its transcript in the same response - never 'done' with
    the transcript missing (which made the device store an empty file).
    """
    payload = {'job_id': str(transcription.id)}
    payload.update(_job_status_payload(transcription))
    return JsonResponse(payload, status=200)


def _handle_device_upload(request, endpoint_kind: str) -> JsonResponse:
    """Shared upload core for /recordings and /notes.

    endpoint_kind: 'recording' | 'note'. Notes are ephemeral unless meta.save is
    strictly True; notes use the 'note:' idempotency namespace; ephemeral notes
    get no tags and a generated filename (title ignored).
    """
    if request.method != 'POST':
        return _method_not_allowed()

    max_bytes = settings.API_MAX_UPLOAD_MB * 1024 * 1024

    # Early Content-Length rejection is an optimization only —
    # the authoritative check is audio.size below.
    content_length = request.META.get('CONTENT_LENGTH')
    if content_length:
        try:
            if int(content_length) > max_bytes + 1024 * 1024:  # multipart overhead slack
                return JsonResponse({'error': 'file too large'}, status=413)
        except ValueError:
            pass

    audio = request.FILES.get('audio')
    if audio is None or audio.size == 0:
        return JsonResponse({'error': 'missing audio part'}, status=400)
    if audio.size > max_bytes:
        return JsonResponse({'error': 'file too large'}, status=413)

    head = audio.read(4096)
    audio.seek(0)
    validation = validate_content_is_media(head)
    if not validation['valid']:
        return JsonResponse({'error': validation['error']}, status=400)

    meta = _parse_meta(request)
    device_id = _sanitize_meta_value(meta.get('device_id'), 64)
    recording_id = _sanitize_meta_value(meta.get('recording_id'), 64)
    title = _sanitize_meta_value(meta.get('title'), 200)
    language = meta.get('language')
    if not isinstance(language, str) or not transcription_languages.is_enabled(language):
        language = transcription_languages.default_code()

    is_note = endpoint_kind == 'note'
    save = (meta.get('save') is True)
    is_ephemeral = is_note and not save
    namespace = 'note' if is_note else ''

    api_upload_key = _build_upload_key(device_id, recording_id, namespace=namespace)
    if api_upload_key:
        existing = Transcription.objects.owned_by(request.user).filter(
            api_upload_key=api_upload_key).first()
        if existing is not None:
            return _existing_job_response(existing)

    # Ephemeral notes ignore title (no user content in short-lived metadata).
    if is_ephemeral:
        filename = '{}_{}.wav'.format(
            device_id or 'note', timezone.now().strftime('%Y%m%d_%H%M%S'))
    else:
        filename = title or '{}_{}.wav'.format(
            device_id or 'api-upload', timezone.now().strftime('%Y%m%d_%H%M%S'))

    media_file = MediaFile.objects.create(
        owner=request.user,
        file=audio,
        original_filename=filename[:255],
        mime_type=validation['mime_type'],
        file_size=audio.size,
        source=MediaFile.Source.API,
    )

    profile = request.user.profile
    # Ephemeral notes are purged wholesale after processing, so per-upload
    # notify/delete flags apply only to persistent uploads (recordings +
    # saved notes). Explicit meta flag wins; absent -> user profile default.
    if is_ephemeral:
        notify_on_completion = False
        delete_after = False
    else:
        notify_on_completion = _parse_meta_bool(
            meta.get('notify_on_completion'), profile.email_notifications)
        delete_after = _parse_meta_bool(
            meta.get('delete_after_transcription'),
            profile.delete_file_after_transcription)
    if not transcription_languages.model_supports(profile.effective_default_model, language):
        return JsonResponse({
            'error': f'The default model does not support the language "{language}"',
        }, status=400)
    try:
        with transaction.atomic():
            transcription = Transcription.objects.create(
                media_file=media_file,
                owner=request.user,
                language=language,
                whisper_model=profile.effective_default_model,
                processing_strategy=profile.effective_default_strategy,
                status=Transcription.Status.PENDING,
                notify_on_completion=notify_on_completion,
                delete_file_after_transcription=delete_after,
                api_upload_key=api_upload_key,
                is_ephemeral=is_ephemeral,
            )
    except IntegrityError:
        # Concurrent idempotent retry lost the race — return the winner's job.
        media_file.delete()
        existing = Transcription.objects.owned_by(request.user).filter(
            api_upload_key=api_upload_key).first()
        if existing is not None:
            return _existing_job_response(existing)
        raise

    # Tags only for non-ephemeral uploads (recordings + saved notes).
    if not is_ephemeral:
        _attach_tags(transcription, meta, request.api_key)

    task = transcribe_audio.delay(str(transcription.id))
    transcription.celery_task_id = task.id
    transcription.save(update_fields=['celery_task_id'])

    AuditEvent.log(
        AuditEvent.EventType.API_UPLOAD,
        request=request,
        user=request.user,
        details={
            'transcription_id': str(transcription.id),
            'device_id': device_id,
            'file_size': audio.size,
            'api_key_prefix': request.api_key.key_prefix,
            'kind': endpoint_kind,
        },
    )
    logger.info(
        'API %s upload: %s (user=%s, device=%s, %d bytes)',
        endpoint_kind, filename, request.user.username, device_id or '-', audio.size)

    return JsonResponse(
        {'job_id': str(transcription.id), 'status': 'queued'}, status=201)


@csrf_exempt
@api_key_required
@ratelimit(key='user', rate='20/h', method='POST', block=True)
def upload_recording(request):
    return _handle_device_upload(request, 'recording')


@csrf_exempt
@api_key_required
@ratelimit(key='user', rate='20/h', method='POST', block=True)
def upload_note(request):
    return _handle_device_upload(request, 'note')

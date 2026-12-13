"""Read endpoints of API v1 (stubs, replaced in later tasks)."""
import datetime
import json
import uuid
from functools import lru_cache
from pathlib import Path

from django.http import JsonResponse
from django.utils import timezone
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_v1_endpoint, read_sign_in_expired
from accounts.models import AuditEvent
from core import access, sharing
from core.api_v1 import jobs, payloads
from core.models import Share, SiteSettings, Transcription


@lru_cache(maxsize=1)
def _openapi_spec():
    return json.loads(Path(__file__).with_name('openapi.json').read_text(encoding='utf-8'))


@api_v1_endpoint()
@ratelimit(key='user', rate='30/m', block=True)
def openapi(request):
    return JsonResponse(_openapi_spec())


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
        'read_blocked_by_sign_in_age': read_sign_in_expired(user, site),
    })


PAGE_SIZE_DEFAULT = 20
# Keeps day arithmetic and time zone conversion away from date.min / date.max.
DATE_MIN = datetime.date(1970, 1, 1)
DATE_MAX = datetime.date(9998, 12, 31)
PAGE_SIZE_MAX = 100
PAGE_MAX = 10000
OFFSET_MAX = 10 ** 9
STATUS_BACK = {
    'queued': [Transcription.Status.PENDING, Transcription.Status.DOWNLOADING],
    'processing': [Transcription.Status.PROCESSING],
    'done': [Transcription.Status.COMPLETED],
    'error': [Transcription.Status.FAILED, Transcription.Status.CANCELLED],
}


class BadParam(Exception):
    pass


def _bad(detail):
    return JsonResponse({'error': 'bad request', 'detail': detail}, status=400)


def _int_param(params, name, default, low, high=None):
    raw = params.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise BadParam(f'{name} must be an integer')
    if value < low or (high is not None and value > high):
        raise BadParam(f'{name} out of range')
    return value


def _date_param(params, name):
    raw = params.get(name)
    if raw is None:
        return None
    try:
        day = datetime.date.fromisoformat(raw)
    except (ValueError, TypeError):
        raise BadParam(f'{name} must be an ISO date (YYYY-MM-DD)')
    if not DATE_MIN <= day <= DATE_MAX:
        raise BadParam(f'{name} must be between {DATE_MIN} and {DATE_MAX}')
    return day


def _day_start(day):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


def _filtered(request, params=None):
    """Authorized queryset narrowed by the list filters. Raises BadParam.

    params defaults to the query string; search passes its JSON body (no status there).
    """
    user = request.user
    if params is None:
        params = request.GET
        status = params.get('status')
    else:
        status = None
    scope = params.get('scope', 'all')
    if scope not in ('all', 'own', 'shared'):
        raise BadParam('scope must be all, own or shared')
    if status is not None and status not in STATUS_BACK:
        raise BadParam('status must be queued, processing, done or error')
    date_from = _date_param(params, 'from')
    date_to = _date_param(params, 'to')

    qs = access.api_readable(user)
    if scope == 'own':
        qs = qs.filter(owner=user)
    elif scope == 'shared':
        qs = qs.exclude(owner=user)
    tag = params.get('tag')
    if tag is not None and not isinstance(tag, str):
        raise BadParam('tag must be a string')
    if tag:
        qs = qs.filter(owner=user, tags__name=tag, tags__owner=user)
    if status:
        qs = qs.filter(status__in=STATUS_BACK[status])
    if date_from:
        qs = qs.filter(created_at__gte=_day_start(date_from))
    if date_to:
        qs = qs.filter(created_at__lt=_day_start(date_to + datetime.timedelta(days=1)))
    return qs


@api_v1_endpoint(scope='read')
@ratelimit(key='user', rate='120/m', block=True)
def transcription_list(request):
    try:
        qs = _filtered(request)
        page = _int_param(request.GET, 'page', 1, 1, PAGE_MAX)
        page_size = _int_param(request.GET, 'page_size', PAGE_SIZE_DEFAULT, 1, PAGE_SIZE_MAX)
        sort = request.GET.get('sort', '-created_at')
        if sort not in ('-created_at', 'created_at'):
            raise BadParam('sort must be -created_at or created_at')
    except BadParam as exc:
        return _bad(str(exc))

    tiebreak = '-id' if sort.startswith('-') else 'id'
    qs = payloads.with_item_relations(qs).order_by(sort, tiebreak)
    total = qs.count()
    start = (page - 1) * page_size
    rows = list(qs[start:start + page_size])
    visible = access.api_summary_visible_ids(request.user, [t.pk for t in rows])
    return JsonResponse({
        'items': [payloads.item(t, request.user, t.pk in visible) for t in rows],
        'page': page,
        'page_size': page_size,
        'total': total,
        'next_page': page + 1 if start + page_size < total else None,
    })


def _audit_read(request, t, endpoint, **extra):
    """API_READ audit row: ids and parameters only, never content."""
    user = request.user
    details = {
        'transcription_id': str(t.pk),
        'endpoint': endpoint,
        'api_key_prefix': request.api_key.key_prefix,
        **extra,
    }
    if t.owner_id != user.pk:
        details['share_ids'] = [
            str(share_id) for share_id in Share.objects.usable_by(user).filter(
                transcription=t, allow_export=True).values_list('pk', flat=True)]
    AuditEvent.log(AuditEvent.EventType.API_READ, request=request, user=user, details=details)


def _readable_or_none(request, pk, with_relations=False):
    """Transcription the caller may read, or None (404 for malformed too)."""
    try:
        pk = uuid.UUID(pk)
    except ValueError:
        return None
    qs = access.api_readable(request.user)
    if with_relations:
        qs = payloads.with_item_relations(qs)
    return qs.filter(pk=pk).first()


@api_v1_endpoint(scope='read')
@ratelimit(key='user', rate='120/m', block=True)
def transcription_detail(request, pk):
    user = request.user
    t = _readable_or_none(request, pk, with_relations=True)
    if t is None:
        return JsonResponse({'error': 'not found'}, status=404)

    own = t.owner_id == user.pk
    summary_visible = bool(access.api_summary_visible_ids(user, [t.pk]))
    data = payloads.item(t, user, summary_visible)
    result = payloads.latest_usable_summary(t) if summary_visible else None
    data['summary'] = None if result is None else {
        'text': result.result.get('text', ''),
        'created_at': result.created_at.isoformat(),
        'template': result.template.name if own and result.template_id else None,
    }
    disclosure = jobs.ai_disclosure_for(result is not None) if data['status'] == 'done' else {}
    if disclosure:
        data['ai_disclosure'] = disclosure
    if t.status == Transcription.Status.FAILED:
        data['error'] = 'failed'
    elif t.status == Transcription.Status.CANCELLED:
        data['error'] = 'cancelled'

    _audit_read(request, t, 'detail')
    return JsonResponse(data)


CONTENT_CHAR_BUDGET = 60000
SEGMENT_LIMIT_DEFAULT = 200
SEGMENT_LIMIT_MAX = 1000
EXPORT_FORMATS = ('txt', 'srt', 'vtt')


def _supported_formats(t, user, site):
    allowed = sharing.export_formats(access.get_access(user, t), site)
    return ['segments', 'text'] + [
        fmt for fmt in EXPORT_FORMATS if fmt in allowed and site.is_api_format_allowed(fmt)]


@api_v1_endpoint(scope='read')
@ratelimit(key='user', rate='120/m', block=True)
def transcription_content(request, pk):
    user = request.user
    t = _readable_or_none(request, pk)
    if t is None:
        return JsonResponse({'error': 'not found'}, status=404)
    params = request.GET
    fmt = params.get('format') or 'segments'
    try:
        offset = _int_param(params, 'offset', 0, 0, OFFSET_MAX)
        revision = _int_param(params, 'revision', None, 0)
        limit = None
        if fmt not in EXPORT_FORMATS:
            limit_max = CONTENT_CHAR_BUDGET if fmt == 'text' else SEGMENT_LIMIT_MAX
            limit_default = CONTENT_CHAR_BUDGET if fmt == 'text' else SEGMENT_LIMIT_DEFAULT
            limit = _int_param(params, 'limit', limit_default, 1, limit_max)
    except BadParam as exc:
        return _bad(str(exc))

    if revision is not None and revision != t.revision:
        return JsonResponse(
            {'error': 'revision changed', 'revision': t.revision}, status=409)
    api_status = jobs.STATUS_MAP.get(t.status, 'processing')
    if api_status != 'done':
        return JsonResponse({'error': 'not ready', 'status': api_status}, status=409)

    site = SiteSettings.get()
    supported = _supported_formats(t, user, site)
    if fmt not in jobs.SUPPORTED_FORMATS:
        return JsonResponse({'error': 'unsupported format', 'supported': supported}, status=400)
    if fmt not in supported:
        return JsonResponse({'error': 'format disabled', 'supported': supported}, status=400)

    if fmt == 'segments':
        all_segments = jobs.api_segments(t)
        total = len(all_segments)
        page, chars = [], 0
        index = offset
        while index < total and len(page) < limit:
            segment = all_segments[index]
            size = len(segment['text'])
            if page and chars + size > CONTENT_CHAR_BUDGET:
                break
            page.append({'index': index, **segment})
            chars += size
            index += 1
        data = {
            'segments': page,
            'offset': offset,
            'limit': limit,
            'total': total,
            'next_offset': index if index < total else None,
            'revision': t.revision,
        }
    elif fmt == 'text':
        full = t.text or ''
        end = offset + limit
        data = {
            'text': full[offset:end],
            'offset': offset,
            'limit': limit,
            'total': len(full),
            'next_offset': end if end < len(full) else None,
            'revision': t.revision,
        }
    else:
        from core import export_utils
        if fmt == 'txt':
            transcript = export_utils.generate_transcription_txt(t, request=request)
        elif fmt == 'srt':
            transcript = export_utils.generate_transcription_srt(t)
        else:
            transcript = export_utils.generate_transcription_vtt(t)
        data = {'transcript': transcript, 'format': fmt, 'revision': t.revision}
        if t.owner_id != user.pk:
            t.access = access.get_access(user, t)
            sharing.log_export(request, t, format=fmt, via='api')

    disclosure = jobs.ai_disclosure_for(False)
    if disclosure:
        data['ai_disclosure'] = disclosure
    _audit_read(request, t, 'content', format=fmt, offset=offset)
    return JsonResponse(data)

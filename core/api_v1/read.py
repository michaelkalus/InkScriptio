"""Read endpoints of API v1 (stubs, replaced in later tasks)."""
import datetime
import uuid

from django.http import JsonResponse
from django.utils import timezone
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_v1_endpoint
from accounts.models import AuditEvent
from core import access
from core.api_v1 import jobs, payloads
from core.models import Share, SiteSettings, Transcription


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


PAGE_SIZE_DEFAULT = 20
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
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise BadParam(f'{name} must be an ISO date (YYYY-MM-DD)')


def _day_start(day):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


def _filtered(request):
    """Authorized queryset narrowed by the list filters. Raises BadParam."""
    user = request.user
    params = request.GET
    scope = params.get('scope', 'all')
    if scope not in ('all', 'own', 'shared'):
        raise BadParam('scope must be all, own or shared')
    status = params.get('status')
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


@api_v1_endpoint(scope='read')
@ratelimit(key='user', rate='120/m', block=True)
def transcription_detail(request, pk):
    not_found = JsonResponse({'error': 'not found'}, status=404)
    try:
        pk = uuid.UUID(pk)
    except ValueError:
        return not_found
    user = request.user
    t = payloads.with_item_relations(access.api_readable(user)).filter(pk=pk).first()
    if t is None:
        return not_found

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

    details = {
        'transcription_id': str(t.pk),
        'endpoint': 'detail',
        'api_key_prefix': request.api_key.key_prefix,
    }
    if not own:
        details['share_ids'] = [
            str(share_id) for share_id in Share.objects.usable_by(user).filter(
                transcription=t, allow_export=True).values_list('pk', flat=True)]
    AuditEvent.log(AuditEvent.EventType.API_READ, request=request, user=user, details=details)
    return JsonResponse(data)

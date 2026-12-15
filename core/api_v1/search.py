"""POST /api/v1/search: server-side search over the transcriptions the caller may read."""
import json
import re

from django.db.models import OuterRef, Q, Subquery, TextField
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast
from django.http import JsonResponse
from django_ratelimit.decorators import ratelimit

from accounts.api_auth import api_v1_endpoint
from accounts.models import AuditEvent
from core import access
from core.api_v1 import jobs, payloads
from core.api_v1.read import PAGE_MAX, BadParam, _bad, _filtered
from core.models import AIToolResult
from core.summaries import UNFINISHED_SUMMARY_STATUSES

Q_MIN, Q_MAX = 2, 200
LIMIT_DEFAULT, LIMIT_MAX = 10, 50
SNIPPET_CHARS = 200
MATCHES_SHOWN = 3
# Newest candidates scanned per request; older ones are cut and the response says truncated.
SEARCH_CANDIDATE_CAP = 500
# Large per-row JSON the search never reads.
DEFERRED_FIELDS = ('live_segments', 'chunk_results', 'diarization_result',
                   'processing_notes', 'failed_chunks')


def _int_field(body, name, default, low, high):
    value = body.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise BadParam(f'{name} must be an integer')
    if value < low or value > high:
        raise BadParam(f'{name} out of range')
    return value


def _decode(raw):
    """JSON object from the request body bytes (REST view only). Raises BadParam."""
    try:
        body = json.loads(raw or b'')
    except (ValueError, UnicodeDecodeError):
        raise BadParam('body must be valid JSON')
    if not isinstance(body, dict):
        raise BadParam('body must be a JSON object')
    return body


def _validate(body):
    q = body.get('q')
    if not isinstance(q, str):
        raise BadParam('q must be a string')
    q = q.strip()
    if len(q) < Q_MIN or len(q) > Q_MAX:
        raise BadParam(f'q must be {Q_MIN} to {Q_MAX} characters')
    limit = _int_field(body, 'limit', LIMIT_DEFAULT, 1, LIMIT_MAX)
    page = _int_field(body, 'page', 1, 1, PAGE_MAX)
    return q, limit, page


def snippet(text, needle_cf):
    """Up to SNIPPET_CHARS around the first casefolded hit, ellipsis at cut ends."""
    at = max(text.casefold().find(needle_cf), 0)
    start = max(at - (SNIPPET_CHARS - len(needle_cf)) // 2, 0)
    end = min(start + SNIPPET_CHARS, len(text))
    start = max(min(start, end - SNIPPET_CHARS), 0)
    out = text[start:end]
    return ('…' if start > 0 else '') + out + ('…' if end < len(text) else '')


def _matches(t, q_cf, summary_visible):
    """(matches, count): matching segments first, then speaker, title, summary."""
    found = []
    count = 0
    for index, segment in enumerate(t.segments or []):
        if not isinstance(segment, dict):
            continue
        text = segment.get('text') or ''
        if q_cf in text.casefold():
            count += 1
            found.append({
                'field': 'segment', 'segment_index': index,
                'start': segment.get('start'), 'end': segment.get('end'),
                'speaker': segment.get('speaker'), 'snippet': snippet(text, q_cf)})
    for speaker in payloads.speakers_in_order(t.segments):
        if q_cf in speaker.casefold():
            count += 1
            found.append({'field': 'speaker', 'speaker': speaker})
    for title in (t.title, t.display_filename):
        if title and q_cf in title.casefold():
            count += 1
            found.append({'field': 'title', 'snippet': snippet(title, q_cf)})
            break
    if summary_visible:
        result = payloads.latest_usable_summary(t)
        text = (result.result or {}).get('text', '') if result else ''
        if isinstance(text, str) and q_cf in text.casefold():
            count += 1
            found.append({'field': 'summary', 'snippet': snippet(text, q_cf)})
    if not count and t.text and q_cf in t.text.casefold():
        # text-only hit: no segments, or a phrase spanning a segment boundary
        count = 1
        found.append({'field': 'text', 'snippet': snippet(t.text, q_cf)})
    return found, count


def search_data(request, body, via='api'):
    """Search payload for the caller. Raises BadParam."""
    user = request.user
    q, limit, page = _validate(body)
    qs = _filtered(request, body)

    # Summary hits stay in SQL: only the newest usable summary counts (as in
    # payloads.latest_usable_summary) and only where the caller may see it.
    latest_summary_text = (
        AIToolResult.objects.filter(
            transcription=OuterRef('pk'), tool_type=AIToolResult.ToolType.SUMMARY)
        .filter(Q(result__status__isnull=True)
                | ~Q(result__status__in=UNFINISHED_SUMMARY_STATUSES))
        .order_by('-created_at')
        .annotate(summary_text=KeyTextTransform('text', 'result'))
        .values('summary_text')[:1])
    summary_hit = Q(latest_summary_text__icontains=q) & access.api_summary_visible_q(user)

    # Segment text is in Transcription.text; from segments only speaker values are
    # searched (a plain cast would match JSON keys and numbers on every row).
    # SQLite stores non-ASCII inside JSON escaped (dev/test only); PostgreSQL jsonb is fine.
    # (?:[^"\\]|\\.)* walks over escaped quotes inside the speaker value.
    speaker_re = r'"speaker": "(?:[^"\\]|\\.)*' + re.escape(q)
    # alias(), not annotate(): filter only, never loaded into the rows.
    candidates = qs.alias(
        segments_text=Cast('segments', TextField()),
        latest_summary_text=Subquery(latest_summary_text),
    ).filter(
        Q(text__icontains=q) | Q(segments_text__iregex=speaker_re) | Q(title__icontains=q)
        | Q(media_file__original_filename__icontains=q)
        | Q(original_filename_snapshot__icontains=q)
        | summary_hit)
    # No distinct(): every filter is a pk__in, a forward FK or the (name, owner)-unique tag join.
    window = (payloads.with_item_relations(candidates).defer(*DEFERRED_FIELDS)
              .order_by('-created_at', 'id')[:SEARCH_CANDIDATE_CAP + 1])
    rows = []
    truncated = False
    for t in window.iterator(chunk_size=100):
        if len(rows) == SEARCH_CANDIDATE_CAP:
            truncated = True
            break
        rows.append(t)

    summary_visible = access.api_summary_visible_ids(user, [t.pk for t in rows]) if rows else set()
    q_cf = q.casefold()
    hits = []
    for t in rows:
        found, count = _matches(t, q_cf, t.pk in summary_visible)
        if count:
            hits.append((t, found, count))
    hits.sort(key=lambda h: (-h[2], -h[0].created_at.timestamp(), str(h[0].pk)))

    total = len(hits)
    start = (page - 1) * limit
    chunk = hits[start:start + limit]
    visible = access.api_summary_visible_ids(user, [h[0].pk for h in chunk]) if chunk else set()
    items = []
    summary_shown = False
    for t, found, count in chunk:
        data = payloads.item(t, user, t.pk in visible)
        data['match_count'] = count
        data['matches'] = found[:MATCHES_SHOWN]
        summary_shown = summary_shown or any(m['field'] == 'summary' for m in data['matches'])
        items.append(data)

    response = {
        'items': items, 'page': page, 'limit': limit, 'total': total,
        'next_page': page + 1 if start + limit < total else None,
        'truncated': truncated,
    }
    disclosure = jobs.ai_disclosure_for(summary_shown)
    if disclosure:
        response['ai_disclosure'] = disclosure
    details = {
        'api_key_prefix': request.api_key.key_prefix,
        'results': total,
        'query_length': len(q),
        'shared_transcription_ids': [str(t.pk) for t, _f, _c in chunk if t.owner_id != user.pk],
    }
    if via != 'api':
        details['via'] = via
    AuditEvent.log(AuditEvent.EventType.API_SEARCH, request=request, user=user, details=details)
    return response


@api_v1_endpoint(scope='read', methods=('POST',))
@ratelimit(key='user', rate='30/m', block=True)
def search(request):
    try:
        return JsonResponse(search_data(request, _decode(request.body)))
    except BadParam as exc:
        return _bad(str(exc))

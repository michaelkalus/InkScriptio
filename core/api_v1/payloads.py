"""Item payload of the read API (list, detail, search share it)."""
from django.db.models import Prefetch

from core.api_v1.jobs import STATUS_MAP
from core.models import AIToolResult


def with_item_relations(queryset):
    """Select/prefetch everything item() touches, so a page costs a fixed number of queries."""
    return queryset.select_related('owner', 'media_file').prefetch_related(
        'tags',
        Prefetch(
            'ai_results',
            queryset=AIToolResult.objects.filter(
                tool_type=AIToolResult.ToolType.SUMMARY).order_by('-created_at'),
            to_attr='summary_results'))


def latest_usable_summary(transcription):
    """Newest finished summary (AIToolResult) or None; uses the prefetch when present."""
    from core.views import is_usable_summary  # lazy: views is heavy

    results = getattr(transcription, 'summary_results', None)
    if results is None:
        results = transcription.ai_results.filter(
            tool_type=AIToolResult.ToolType.SUMMARY).order_by('-created_at')
    for result in results:
        if is_usable_summary(result):
            return result
    return None


def speakers_in_order(segments):
    seen = []
    for segment in segments or []:
        name = segment.get('speaker') if isinstance(segment, dict) else None
        if name and name not in seen:
            seen.append(name)
    return seen


def owner_name(owner):
    return owner.get_full_name().strip() or owner.get_username()


def item(t, user, summary_visible):
    """One transcription for the API. Caller guarantees t is readable by user."""
    own = t.owner_id == user.pk
    duration = t.display_duration
    return {
        'id': str(t.pk),
        'title': t.title or t.display_filename,
        'status': STATUS_MAP.get(t.status, 'processing'),
        'created_at': t.created_at.isoformat(),
        'completed_at': t.completed_at.isoformat() if t.completed_at else None,
        'duration_s': float(duration) if duration is not None else None,
        'language': t.language,
        'access': 'owner' if own else 'shared',
        'owner': None if own else owner_name(t.owner),
        'tags': [tag.name for tag in t.tags.all()] if own else [],
        'speakers': speakers_in_order(t.segments),
        'has_summary': bool(summary_visible and latest_usable_summary(t) is not None),
        'segments': len(t.segments or []),
        'characters': len(t.text or ''),
        'revision': t.revision,
    }

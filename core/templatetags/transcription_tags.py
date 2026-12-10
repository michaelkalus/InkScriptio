import os
from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.utils.translation import get_language, gettext as _

from core import languages as transcription_languages

register = template.Library()


@register.filter
def model_label(key):
    """Human label for a model key such as 'nvidia-parakeet'."""
    from core.models import Transcription
    return dict(Transcription.WhisperModel.choices).get(key, key)


@register.filter
def strategy_label(key):
    """Human label for a strategy key such as 'local_secure'."""
    from core.models import Transcription
    return dict(Transcription.Strategy.choices).get(key, key)


@register.simple_tag
def upload_max_bytes():
    """Largest file the upload queue sends, in bytes (0 = no check in the browser)."""
    return max(int(getattr(settings, 'UPLOAD_MAX_FILE_MB', 500)), 0) * 1024 * 1024


@register.simple_tag
def static_exists(path):
    """Check if a file exists in the static directory."""
    return finders.find(path) is not None


@register.filter
def format_time(seconds):
    """Convert seconds (float or int) to MM:SS or HH:MM:SS format."""
    if seconds is None:
        return "00:00"

    try:
        total_seconds = int(float(seconds))
    except (ValueError, TypeError):
        return "00:00"

    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60

    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


@register.filter
def format_duration(seconds):
    """Convert seconds to human-readable duration (e.g., '45min', '1h 20m')."""
    if seconds is None:
        return _("--:--")

    try:
        total_seconds = int(float(seconds))
    except (ValueError, TypeError):
        return _("--:--")

    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60

    if hours > 0:
        if minutes > 0:
            return f"{hours}h {minutes}m"
        return f"{hours}h"
    if minutes == 0:
        return _("%(seconds)d s") % {"seconds": total_seconds % 60}
    return f"{minutes}min"


@register.filter
def format_processing_time(seconds):
    """Format processing duration (e.g., '12.4s' or '1m 15s')."""
    if seconds is None:
        return ""
    
    try:
        val = float(seconds)
    except (ValueError, TypeError):
        return ""

    if val < 60:
        return f"{val:.1f}s"
    
    minutes = int(val // 60)
    secs = int(val % 60)
    return f"{minutes}m {secs}s"


@register.filter
def mod(value, arg):
    """Return value modulo arg."""
    try:
        return int(value) % int(arg)
    except (ValueError, TypeError):
        return 0


@register.filter
def div(value, arg):
    """Return integer division of value by arg."""
    try:
        return int(value) // int(arg)
    except (ValueError, TypeError, ZeroDivisionError):
        return 0


@register.filter
def duration_format(seconds):
    """Format seconds as MM:SS or HH:MM:SS."""
    if seconds is None:
        return _("unknown")
    try:
        seconds = int(seconds)
    except (ValueError, TypeError):
        return _("unknown")
    if seconds < 3600:
        return f"{seconds // 60}:{seconds % 60:02d}"
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hours}:{minutes:02d}:{secs:02d}"


# Days before deletion from which the expiry hint is highlighted
RETENTION_WARNING_DAYS = 7


def _retention_days(request, owner=None):
    """Effective retention per kind, cached on the request.

    Retention follows the owner of the data: for a transcription shared with
    the current user pass its owner, otherwise the current user is used.
    """
    user = owner if owner is not None else request.user
    cache = getattr(request, '_retention_days', None)
    if cache is None:
        cache = request._retention_days = {}
    if user.pk not in cache:
        from core.models import SiteSettings
        profile = user.profile
        cache[user.pk] = {
            'files': profile.effective_retention_files_days,
            'transcriptions': profile.effective_retention_transcriptions_days,
            'summaries': SiteSettings.get().default_retention_summaries_days,
        }
    return cache[user.pk]


def _expiry(expires):
    from django.utils import timezone
    days_left = max((expires - timezone.now()).days, 0)
    return {'date': expires, 'days_left': days_left, 'soon': days_left <= RETENTION_WARNING_DAYS}


@register.simple_tag(takes_context=True)
def retention_expiry(context, created_at, kind, owner=None):
    """When an item created at `created_at` will be removed by retention.

    `kind` is 'files' or 'transcriptions'. Uses the effective retention of
    `owner` (default: the current user; cached on the request). Returns None when nothing is deleted,
    else {'date', 'days_left', 'soon'}. Cleanup runs daily, so actual deletion
    happens on the first run after `date`.
    """
    from datetime import timedelta

    request = context.get('request')
    if request is None or created_at is None or not request.user.is_authenticated:
        return None
    days = _retention_days(request, owner).get(kind)
    if days is None:
        return None
    return _expiry(created_at + timedelta(days=days))


@register.simple_tag(takes_context=True)
def summary_retention_expiry(context, summary, transcription, owner=None):
    """Summary goes away by its own (global) retention or with its transcription (CASCADE),
    whichever comes first. Same return shape as retention_expiry."""
    from datetime import timedelta

    request = context.get('request')
    if request is None or not request.user.is_authenticated:
        return None
    days = _retention_days(request, owner)
    candidates = []
    if days['summaries'] is not None:
        candidates.append(summary.created_at + timedelta(days=days['summaries']))
    if days['transcriptions'] is not None:
        candidates.append(transcription.created_at + timedelta(days=days['transcriptions']))
    if not candidates:
        return None
    return _expiry(min(candidates))


@register.simple_tag
def transcription_languages_enabled():
    """(code, name) pairs of the transcription languages enabled in Site Settings."""
    return transcription_languages.enabled_choices()


@register.simple_tag
def transcription_language_default():
    """Language preselected in forms: the interface language when it is offered."""
    return transcription_languages.default_code(preferred=get_language())


@register.filter
def chunk_error_text(value):
    """Display text for the error of a failed chunk entry.

    Only the fixed, known reason is translated. Anything else (exception text
    stored by the chunked paths, or a non-string value in old data) is shown
    as plain text and never passed through gettext.
    """
    from core.tasks import NEMO_EMPTY_CHUNK_ERROR

    if value is None:
        return ''
    if isinstance(value, str) and value == NEMO_EMPTY_CHUNK_ERROR:
        return _(value)
    return str(value)


@register.filter
def chunk_retry_in_flight(chunk):
    """True when a retry of this failed-chunk entry was requested recently."""
    from core.models import Transcription
    return Transcription.chunk_retry_in_flight(chunk)


@register.filter
def relative_day(value):
    """'today 22:01', 'yesterday 21:19', else '7. 12.' (with the year when not this year)."""
    if not value:
        return ''
    from django.utils import timezone
    from django.utils.formats import date_format

    local = timezone.localtime(value) if timezone.is_aware(value) else value
    today = timezone.localdate()
    days = (today - local.date()).days
    time_part = local.strftime('%H:%M')
    if days == 0:
        return _('today %(time)s') % {'time': time_part}
    if days == 1:
        return _('yesterday %(time)s') % {'time': time_part}
    czech = (get_language() or '').startswith('cs')
    if local.year == today.year:
        return date_format(local, 'j. n.' if czech else 'M j')
    return date_format(local, 'j. n. Y' if czech else 'M j, Y')

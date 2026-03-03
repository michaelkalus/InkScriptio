import os
from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.utils.translation import gettext as _

register = template.Library()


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

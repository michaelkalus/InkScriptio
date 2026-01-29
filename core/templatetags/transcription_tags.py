from django import template

register = template.Library()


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
        return "--:--"

    try:
        total_seconds = int(float(seconds))
    except (ValueError, TypeError):
        return "--:--"

    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60

    if hours > 0:
        if minutes > 0:
            return f"{hours}h {minutes}m"
        return f"{hours}h"
    return f"{minutes}min"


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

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

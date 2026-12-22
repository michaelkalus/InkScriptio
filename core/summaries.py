"""Small helpers about AI summary results (no heavy imports, usable from API code)."""

# Summary result statuses that mean "not a usable summary yet".
UNFINISHED_SUMMARY_STATUSES = ('queued', 'processing', 'failed', 'error')
_UNFINISHED_SUMMARY_STATUSES = UNFINISHED_SUMMARY_STATUSES


def is_usable_summary(summary):
    """A summary that finished and has something to show (badge, excerpt and tab)."""
    return summary.result.get('status') not in _UNFINISHED_SUMMARY_STATUSES

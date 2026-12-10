"""Sidebar of the settings pages: groups, items and per-user counts."""
from django.urls import reverse
from django.utils.translation import gettext as _

from .models import SummaryTemplate


def _counts(user):
    """Item counts shown in the sidebar; None hides the badge."""
    counts = {
        'automations': user.automations.count(),
        'templates': SummaryTemplate.objects.filter(owner=user).count(),
        'api_keys': user.api_keys.filter(is_active=True).count(),
    }
    return {key: (value or None) for key, value in counts.items()}


def settings_context(request, section):
    """Context for templates extending core/settings/base.html.

    section is one of: general, transcription, privacy, automations,
    templates, api_keys.
    """
    counts = _counts(request.user)
    groups = (
        (_('Personal'), (
            ('general', _('General'), 'core:user_settings'),
            ('transcription', _('Transcription'), 'core:settings_transcription'),
            ('privacy', _('Privacy & data'), 'core:settings_privacy'),
        )),
        (_('Tools'), (
            ('automations', _('Automations'), 'core:automation_list'),
            ('templates', _('Summary templates'), 'core:template_list'),
        )),
        (_('Developers'), (
            ('api_keys', _('API keys'), 'core:settings_api_keys'),
        )),
    )
    nav = []
    current_label = ''
    for group_label, items in groups:
        group_items = []
        for key, label, url_name in items:
            group_items.append({
                'key': key,
                'label': label,
                'url': reverse(url_name),
                'count': counts.get(key),
                'current': key == section,
            })
            if key == section:
                current_label = label
        nav.append({'label': group_label, 'items': group_items})
    return {
        'settings_section': section,
        'settings_section_label': current_label,
        'settings_nav': nav,
        'settings_nav_counts': counts,
    }

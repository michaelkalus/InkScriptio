"""Sidebar of the settings pages: groups, items and per-user counts."""
from django.urls import reverse
from django.utils.translation import gettext as _

from .models import SiteSettings, SummaryTemplate


def _counts(user):
    """Item counts shown in the sidebar; None hides the badge."""
    counts = {
        'automations': user.automations.count(),
        'webhooks': user.webhook_endpoints.count(),
        'templates': SummaryTemplate.objects.filter(owner=user).count(),
        'api_keys': user.api_keys.filter(is_active=True).count(),
    }
    return {key: (value or None) for key, value in counts.items()}


def settings_context(request, section):
    """Context for templates extending core/settings/base.html.

    section is one of: general, transcription, privacy, automations,
    webhooks, templates, api_keys. The webhook endpoints item is listed when
    the organization allows webhooks, when the user has endpoints (to delete
    them) or on its own page.
    """
    counts = _counts(request.user)
    show_webhooks = (section == 'webhooks' or bool(counts.get('webhooks'))
                     or SiteSettings.get().webhooks_enabled())
    tools = [('automations', _('Automations'), 'core:automation_list')]
    if show_webhooks:
        tools.append(('webhooks', _('Webhook endpoints'), 'core:webhook_endpoints'))
    tools.append(('templates', _('Summary templates'), 'core:template_list'))
    groups = (
        (_('Personal'), (
            ('general', _('General'), 'core:user_settings'),
            ('transcription', _('Transcription'), 'core:settings_transcription'),
            ('privacy', _('Privacy & data'), 'core:settings_privacy'),
        )),
        (_('Tools'), tuple(tools)),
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

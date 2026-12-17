"""Save-time validation of a user automation (editor in Settings -> Automations)."""
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.translation import gettext as _

from core.automations.actions import REGISTRY
from core.models import Automation, MediaFile, SiteSettings, SummaryTemplate, WebhookEndpoint
from core.utils import normalize_tag_name

MAX_CONDITION_TAGS = 20


def normalize_tag_names(names):
    """Same normalization as the upload form (core.utils.normalize_tag_name), no empties or duplicates."""
    result = []
    for name in names or []:
        name = normalize_tag_name(name)
        if name and name not in result:
            result.append(name)
    return result


def _ancestors(automation):
    """Yield the automation and its trigger ancestors (cycle safe)."""
    seen = set()
    node = automation
    while node is not None and node.pk not in seen:
        seen.add(node.pk)
        yield node
        if node.trigger_type != Automation.Trigger.AUTOMATION_COMPLETED:
            break
        node = node.trigger_automation


def would_create_loop(instance, trigger_automation):
    """True when making ``instance`` triggered by ``trigger_automation`` closes a cycle."""
    if instance is None or instance.pk is None or trigger_automation is None:
        return False
    return any(node.pk == instance.pk for node in _ancestors(trigger_automation))


def _chain_depth(trigger_automation):
    """Depth a new dependent of ``trigger_automation`` would have (root = 0)."""
    return sum(1 for _node in _ancestors(trigger_automation))


def _dependents_height(instance):
    """Longest chain of automations hanging below ``instance`` (0 = none)."""
    if instance is None or instance.pk is None:
        return 0
    seen = {instance.pk}
    level = [instance.pk]
    height = 0
    while level:
        children = list(Automation.objects.filter(
            trigger_type=Automation.Trigger.AUTOMATION_COMPLETED,
            trigger_automation_id__in=level).exclude(pk__in=seen).values_list('pk', flat=True))
        if not children:
            break
        seen.update(children)
        level = children
        height += 1
    return height


def has_reachable_summary(steps, trigger_automation):
    """A create_summary among ``steps`` (the earlier steps) or in the source chain."""
    if any(step.get('action_type') == 'create_summary' for step in steps):
        return True
    if trigger_automation is None:
        return False
    for node in _ancestors(trigger_automation):
        if node.steps.filter(action_type='create_summary').exists():
            return True
    return False


def _unavailable_new_step_error(action, owner, site_settings, posted_count, existing_count):
    """Translated error for a NEW step whose action is not available, else ''.

    The editor locks such an action (it cannot be picked) but keeps a step the
    automation already has, so saving an unchanged automation stays possible.
    This is the same rule for the server: more steps of the action than the
    stored automation holds means a new one.
    """
    if action.key == 'create_summary':
        return ''  # no channel lock; the cloud mode lock is separate
    reason = action.availability(owner, site_settings)
    if reason and posted_count > existing_count:
        return _('This action is not available: %(reason)s') % {'reason': reason}
    return ''


def validate_automation(owner, data, instance=None):
    """Return cleaned data or raise ValidationError({field: message})."""
    errors = {}
    cleaned = {}

    name = (data.get('name') or '').replace('\x00', '').strip()
    if not name:
        errors['name'] = _('Please enter a name.')
    elif len(name) > 100:
        errors['name'] = _('The name can have at most 100 characters.')
    cleaned['name'] = name

    if instance is None and Automation.objects.filter(owner=owner).count() >= Automation.MAX_PER_USER:
        errors['__all__'] = _('You can have at most %(count)d automations.') % {
            'count': Automation.MAX_PER_USER}

    trigger_type = data.get('trigger_type')
    trigger_automation = None
    if trigger_type not in Automation.Trigger.values:
        errors['trigger_type'] = _('Choose what starts the automation.')
    elif trigger_type == Automation.Trigger.AUTOMATION_COMPLETED:
        trigger_id = data.get('trigger_automation_id')
        if trigger_id:
            try:
                trigger_automation = Automation.objects.filter(owner=owner, pk=trigger_id).first()
            except ValidationError:  # malformed UUID
                trigger_automation = None
        if trigger_automation is None:
            errors['trigger_automation'] = _('Choose the automation that starts this one.')
        elif instance is not None and trigger_automation.pk == instance.pk:
            errors['trigger_automation'] = _('An automation cannot start itself.')
            trigger_automation = None
        elif would_create_loop(instance, trigger_automation):
            errors['trigger_automation'] = _(
                'This choice would create a loop of automations starting each other.')
            trigger_automation = None
        elif (_chain_depth(trigger_automation) + _dependents_height(instance)
                > Automation.MAX_DEPTH):
            errors['trigger_automation'] = _(
                'This chain would be too deep: automations can be chained at most '
                '%(count)d levels.') % {'count': Automation.MAX_DEPTH}
            trigger_automation = None
    cleaned['trigger_type'] = trigger_type
    cleaned['trigger_automation'] = trigger_automation

    cleaned['tag_names'] = normalize_tag_names(data.get('tag_names'))
    if len(cleaned['tag_names']) > MAX_CONDITION_TAGS:
        errors['tags'] = _('An automation can have at most %(count)d tags.') % {
            'count': MAX_CONDITION_TAGS}
    tag_mode = data.get('tag_mode') or Automation.TagMode.ANY
    if tag_mode not in Automation.TagMode.values:
        errors['tag_mode'] = _('Invalid tag match mode.')
    cleaned['tag_mode'] = tag_mode

    sources = []
    for source in data.get('sources') or []:
        if source not in MediaFile.Source.values:
            errors['sources'] = _('Invalid source.')
        elif source not in sources:
            sources.append(source)
    cleaned['sources'] = sources

    steps_in = data.get('steps') or []
    steps = []
    if not steps_in:
        errors['steps'] = _('Add at least one action.')
    elif len(steps_in) > Automation.MAX_STEPS:
        errors['steps'] = _('An automation can have at most %(count)d actions.') % {
            'count': Automation.MAX_STEPS}
    else:
        site_settings = SiteSettings.get()
        existing_counts = {}
        if instance is not None and instance.pk is not None:
            for existing_type in instance.steps.values_list('action_type', flat=True):
                existing_counts[existing_type] = existing_counts.get(existing_type, 0) + 1
        posted_counts = {}
        allowed_templates = SummaryTemplate.objects.filter(Q(is_global=True) | Q(owner=owner))
        for index, step in enumerate(steps_in):
            key = f'steps-{index}'
            action = REGISTRY.get(step.get('action_type'))
            if action is None:
                errors[key] = _('Choose a valid action.')
                continue
            posted_counts[action.key] = posted_counts.get(action.key, 0) + 1
            unavailable = _unavailable_new_step_error(
                action, owner, site_settings, posted_counts[action.key],
                existing_counts.get(action.key, 0))
            if unavailable:
                errors[key] = unavailable
                continue
            template = None
            if action.key == 'create_summary':
                template_id = step.get('summary_template_id')
                if template_id:
                    try:
                        template = allowed_templates.filter(pk=template_id).first()
                    except ValidationError:
                        template = None
                if template is None:
                    errors[key] = _('Choose a summary template.')
                    continue
            endpoint = None
            if action.key == 'send_webhook':
                endpoint_id = step.get('webhook_endpoint_id')
                if endpoint_id:
                    try:
                        endpoint = WebhookEndpoint.objects.filter(
                            owner=owner, pk=endpoint_id).first()
                    except ValidationError:  # malformed UUID
                        endpoint = None
                if endpoint is None:
                    errors[key] = _('Choose a webhook endpoint.')
                    continue
            try:
                config = action.validate_config(step)
            except ValidationError as exc:
                errors[key] = exc.messages[0]
                continue
            if action.key == 'send_email' and not has_reachable_summary(steps, trigger_automation):
                errors[key] = _(
                    'Sending by email needs a summary: add a "Create summary" action before it.')
                continue
            steps.append({'action_type': action.key, 'summary_template': template,
                          'webhook_endpoint': endpoint, 'config': config})
    cleaned['steps'] = steps

    if errors:
        raise ValidationError(errors)
    return cleaned

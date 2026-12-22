"""Settings -> Automations: list, editor, toggle and delete of user automations."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from accounts.models import AuditEvent
from .automations.actions import REGISTRY, get_action
from .automations.validation import validate_automation
from .models import (
    Automation, AutomationRun, AutomationStep, MediaFile, SiteSettings, SummaryTemplate, Tag,
    WebhookEndpoint,
)
from .settings_nav import settings_context

RECENT_RUNS = 10


# -- helpers -----------------------------------------------------------------

def delete_orphan_tags(tags):
    """Delete tags that were only kept alive by an automation condition."""
    for tag in tags:
        if Tag.objects.filter(pk=tag.pk).exists() and tag.is_orphan():
            tag.delete()


def _source_labels():
    labels = dict(MediaFile.Source.choices)
    labels[MediaFile.Source.API] = _('Device / API')
    return labels


def describe_automation(automation):
    """One-line description parts: {'start': str, 'steps': [str]} (template joins with arrows)."""
    if automation.trigger_type == Automation.Trigger.AUTOMATION_COMPLETED:
        if automation.trigger_automation is not None:
            start = _('After "%(name)s" completed') % {'name': automation.trigger_automation.name}
        else:
            start = _('After a deleted automation')
    else:
        start = _('Transcription completed')

    conditions = []
    if automation.condition_tag_required:
        names = ', '.join(tag.name for tag in automation.condition_tags.all())
        if automation.condition_tag_mode == Automation.TagMode.ALL:
            conditions.append(_('all tags: %(tags)s') % {'tags': names})
        else:
            conditions.append(_('tag: %(tags)s') % {'tags': names})
    if automation.condition_sources:
        labels = _source_labels()
        conditions.append(_('source: %(sources)s') % {
            'sources': ', '.join(str(labels.get(s, s)) for s in automation.condition_sources)})
    if conditions:
        start = ', '.join([start] + conditions)

    steps = []
    for step in automation.steps.all():
        if step.action_type == 'create_summary':
            template_name = step.summary_template.name if step.summary_template else _('template deleted')
            steps.append(_('Summary (%(template)s)') % {'template': template_name})
        elif step.action_type == 'send_email':
            steps.append(_('Email'))
        elif step.action_type == 'send_notification':
            steps.append(_('Notification'))
        elif step.action_type == 'send_webhook':
            if step.webhook_endpoint is not None:
                steps.append(_('Webhook (%(host)s)') % {'host': step.webhook_endpoint.host})
            else:
                steps.append(_('Webhook (endpoint deleted)'))
        else:
            steps.append(_('Unknown action'))
    return {'start': start, 'steps': steps}


def run_rows(runs):
    """Display rows for run history. Only fixed fields leave step_results."""
    rows = []
    for run in runs:
        error = ''
        action_label = ''
        notes = []
        for entry in run.step_results or []:
            if entry.get('action_type') == 'send_webhook' and entry.get('status') == 'done':
                notes.append(_('Webhook signal delivered'))
        if run.status == AutomationRun.Status.FAILED:
            for entry in run.step_results or []:
                if entry.get('status') == 'failed':
                    error = str(entry.get('error') or '')[:300]
                    action = REGISTRY.get(entry.get('action_type'))
                    action_label = action.label if action else ''
                    break
            if not error:
                error = _('The run failed.')
        rows.append({
            'status': run.status,
            'status_label': run.get_status_display(),
            'started_at': run.started_at,
            'transcription': run.transcription,
            'error': error,
            'action_label': action_label,
            'incomplete_note': _incomplete_note(run),
            'notes': notes,
        })
    return rows


def _incomplete_note(run):
    if not run.transcript_incomplete:
        return ''
    if run.transcript_total_chunks and run.transcript_failed_chunks is not None:
        return _('Ran on an incomplete transcript (%(failed)s of %(total)s parts failed)') % {
            'failed': run.transcript_failed_chunks, 'total': run.transcript_total_chunks}
    return _('Ran on an incomplete transcript')


def _lock_owner_automations(owner):
    """Owner-level lock: the owner's user row, then their automation rows.

    The editor save, the enable toggle, webhook endpoint create and webhook
    endpoint delete all take it, so the loop check sees a stable graph, the
    endpoint limit cannot be raced and an endpoint cannot vanish while a step
    referencing it is saved or its automation is enabled. The user row is locked
    first so the lock also holds for an owner without automations.

    FOR NO KEY UPDATE (no_key=True): these locks still exclude each other, but
    not the FOR KEY SHARE lock an insert referencing the row takes (AuditEvent,
    auditlog entry, run or step rows), so such inserts are not blocked.
    """
    from django.contrib.auth.models import User
    list(User.objects.select_for_update(no_key=True).filter(pk=owner.pk)
         .values_list('pk', flat=True))
    list(Automation.objects.select_for_update(no_key=True).filter(owner=owner)
         .values_list('pk', flat=True))


def _parse_post(post):
    """Map POST to (validation data, form state). Only known keys are read."""
    steps_data = []
    steps_state = []
    for index in range(Automation.MAX_STEPS):
        action_type = (post.get(f'steps-{index}-action_type') or '').strip()
        template_id = (post.get(f'steps-{index}-summary_template') or '').strip()
        mode = (post.get(f'steps-{index}-mode') or '').strip() or 'auto'
        endpoint_id = (post.get(f'steps-{index}-webhook_endpoint') or '').strip()
        if not action_type and not template_id and not endpoint_id and mode == 'auto':
            continue  # gaps, removed cards and completely empty cards
        steps_state.append({'action_type': action_type, 'summary_template': template_id,
                            'mode': mode, 'webhook_endpoint': endpoint_id})
        config = {'mode': mode} if action_type == 'create_summary' else {}
        steps_data.append({'action_type': action_type,
                           'summary_template_id': template_id or None,
                           'webhook_endpoint_id': endpoint_id or None, 'config': config})

    tags_raw = post.get('tags', '')
    data = {
        'name': post.get('name', ''),
        'trigger_type': post.get('trigger_type', ''),
        'trigger_automation_id': post.get('trigger_automation') or None,
        'tag_names': tags_raw.split(','),
        'tag_mode': post.get('tag_mode', Automation.TagMode.ANY),
        'sources': post.getlist('sources'),
        'steps': steps_data,
    }
    state = {
        'name': data['name'],
        'enabled': bool(post.get('enabled')),
        'trigger_type': data['trigger_type'] or Automation.Trigger.TRANSCRIPTION_COMPLETED,
        'trigger_automation': data['trigger_automation_id'] or '',
        'tags': tags_raw,
        'tag_mode': data['tag_mode'],
        'sources': data['sources'],
        'steps': steps_state,
    }
    return data, state


def _state_from_instance(automation):
    if automation is None:
        return {
            'name': '', 'enabled': True,
            'trigger_type': Automation.Trigger.TRANSCRIPTION_COMPLETED,
            'trigger_automation': '', 'tags': '', 'tag_mode': Automation.TagMode.ANY,
            'sources': [],
            'steps': [{'action_type': 'create_summary', 'summary_template': '', 'mode': 'auto',
                       'webhook_endpoint': ''}],
        }
    return {
        'name': automation.name,
        'enabled': automation.enabled,
        'trigger_type': automation.trigger_type,
        'trigger_automation': str(automation.trigger_automation_id or ''),
        'tags': ', '.join(automation.condition_tags.values_list('name', flat=True)),
        'tag_mode': automation.condition_tag_mode,
        'sources': list(automation.condition_sources or []),
        'steps': [
            {'action_type': step.action_type,
             'summary_template': str(step.summary_template_id or ''),
             'mode': (step.config or {}).get('mode', 'auto'),
             'webhook_endpoint': str(step.webhook_endpoint_id or '')}
            for step in automation.steps.all()
        ],
    }


def _save(owner, instance, cleaned, wants_enabled):
    automation = instance or Automation(owner=owner)
    old_tags = list(automation.condition_tags.all()) if instance is not None else []

    automation.name = cleaned['name']
    automation.trigger_type = cleaned['trigger_type']
    automation.trigger_automation = cleaned['trigger_automation']
    automation.condition_tag_mode = cleaned['tag_mode']
    automation.condition_sources = cleaned['sources']
    automation.condition_tag_required = bool(cleaned['tag_names'])
    automation.save()

    tags = [Tag.objects.get_or_create(name=name, owner=owner)[0] for name in cleaned['tag_names']]
    automation.condition_tags.set(tags)

    automation.steps.all().delete()
    # Individual saves (at most MAX_STEPS) so django-auditlog records a CREATE per step.
    for order, step in enumerate(cleaned['steps']):
        AutomationStep.objects.create(
            automation=automation, order=order, action_type=step['action_type'],
            summary_template=step['summary_template'],
            webhook_endpoint=step.get('webhook_endpoint'), config=step['config'])

    enabled = bool(wants_enabled) and not automation.get_invalid_reason()
    if automation.enabled != enabled:
        automation.enabled = enabled
        automation.save(update_fields=['enabled', 'updated_at'])

    kept = {tag.pk for tag in tags}
    delete_orphan_tags([tag for tag in old_tags if tag.pk not in kept])
    return automation


def _editor_context(request, instance, state, errors, site):
    user = request.user
    summary_action = get_action('create_summary')
    email_action = get_action('send_email')
    cloud_reason = summary_action.cloud_unavailable_reason(user, site)
    email_reason = email_action.availability(user, site)
    notification_reason = get_action('send_notification').availability(user, site)
    webhook_reason = get_action('send_webhook').availability(user, site)

    errors = errors or {}
    steps_json = []
    for index, step in enumerate(state['steps']):
        steps_json.append({
            **step,
            'initial_action': step['action_type'],
            'initial_mode': step['mode'],
            'error': ' '.join(errors.get(f'steps-{index}', [])),
        })

    trigger_choices = Automation.objects.filter(owner=user)
    if instance is not None:
        trigger_choices = trigger_choices.exclude(pk=instance.pk)

    action_labels = {key: str(action.label) for key, action in REGISTRY.items()}
    runs = []
    if instance is not None:
        runs = run_rows(instance.runs.select_related(
            'transcription', 'transcription__media_file')[:RECENT_RUNS])

    labels = _source_labels()
    return {
        'automation': instance,
        'state': state,
        'errors': {('general' if key == '__all__' else key): ' '.join(value)
                   for key, value in errors.items()},
        'site': site,
        'trigger_choices': trigger_choices,
        'templates': SummaryTemplate.objects.filter(Q(is_global=True) | Q(owner=user)),
        'source_choices': [(value, labels[value]) for value in MediaFile.Source.values],
        'tag_modes': Automation.TagMode.choices,
        'cloud_reason': cloud_reason,
        'email_reason': email_reason,
        'notification_reason': notification_reason,
        'webhook_reason': webhook_reason,
        'webhook_endpoints': WebhookEndpoint.objects.filter(owner=user),
        'secure_mode': user.profile.is_summarization_secure,
        'action_labels': action_labels,
        'invalid_reason': instance.get_invalid_reason() if instance is not None else '',
        'editor_data': {
            'steps': steps_json,
            'max_steps': Automation.MAX_STEPS,
            'trigger_type': state['trigger_type'],
            'cloud_locked': bool(cloud_reason),
            'email_locked': bool(email_reason),
            'notification_locked': bool(notification_reason),
            'webhook_locked': bool(webhook_reason),
            'action_labels': action_labels,
            'choose_action': _('Choose an action'),
            'trigger_labels': {value: str(label) for value, label in Automation.Trigger.choices},
        },
        'runs': runs,
    }


def _editor(request, instance):
    site = SiteSettings.get()
    if request.method == 'POST':
        if not site.automations_enabled:
            return HttpResponseForbidden()
        data, state = _parse_post(request.POST)
        try:
            with transaction.atomic():
                _lock_owner_automations(request.user)
                cleaned = validate_automation(request.user, data, instance=instance)
                automation = _save(request.user, instance, cleaned, state['enabled'])
        except ValidationError as exc:
            context = _editor_context(request, instance, state, exc.message_dict, site)
            context.update(settings_context(request, 'automations'))
            return render(request, 'core/automation_edit.html', context)

        event = (AuditEvent.EventType.AUTOMATION_CREATED if instance is None
                 else AuditEvent.EventType.AUTOMATION_UPDATED)
        AuditEvent.log(event, request=request,
                       details={'automation_id': str(automation.id), 'name': automation.name})
        if state['enabled'] and not automation.enabled:
            messages.warning(request, _('Automation "%(name)s" saved but left disabled.') % {
                'name': automation.name})
        else:
            messages.success(request, _('Automation "%(name)s" saved.') % {'name': automation.name})
        return redirect('core:automation_list')

    state = _state_from_instance(instance)
    context = _editor_context(request, instance, state, None, site)
    context.update(settings_context(request, 'automations'))
    return render(request, 'core/automation_edit.html', context)


# -- views -------------------------------------------------------------------

@login_required
def automation_list(request):
    site = SiteSettings.get()
    automations = (
        Automation.objects.filter(owner=request.user)
        .select_related('trigger_automation')
        .prefetch_related(
            'condition_tags',
            Prefetch('steps', queryset=AutomationStep.objects.select_related(
                'summary_template', 'webhook_endpoint')),
        )
    )
    rows = []
    for automation in automations:
        rows.append({
            'automation': automation,
            'description': describe_automation(automation),
            'invalid_reason': automation.get_invalid_reason(),
            'last_run': automation.runs.first(),
        })
    context = {
        'rows': rows,
        'site': site,
        'can_create': site.automations_enabled and len(rows) < Automation.MAX_PER_USER,
        'max_automations': Automation.MAX_PER_USER,
    }
    context.update(settings_context(request, 'automations'))
    return render(request, 'core/automation_list.html', context)


@login_required
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def automation_create(request):
    return _editor(request, None)


@login_required
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def automation_edit(request, pk):
    automation = get_object_or_404(Automation, pk=pk, owner=request.user)
    return _editor(request, automation)


@login_required
@require_POST
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def automation_toggle(request, pk):
    get_object_or_404(Automation, pk=pk, owner=request.user)
    if not SiteSettings.get().automations_enabled:
        return HttpResponseForbidden()
    reason = ''
    with transaction.atomic():
        # Under the owner lock, re-read: an endpoint deleted meanwhile must not
        # leave an enabled automation with a broken step.
        _lock_owner_automations(request.user)
        automation = get_object_or_404(Automation, pk=pk, owner=request.user)
        if automation.enabled:
            automation.enabled = False
        else:
            reason = automation.get_invalid_reason()
            if not reason:
                automation.enabled = True
        if not reason:
            automation.save(update_fields=['enabled', 'updated_at'])
    if reason:
        messages.error(request, _('Automation "%(name)s" cannot be enabled: %(reason)s') % {
            'name': automation.name, 'reason': reason})
        return redirect('core:automation_list')
    AuditEvent.log(AuditEvent.EventType.AUTOMATION_UPDATED, request=request,
                   details={'automation_id': str(automation.id), 'name': automation.name})
    return redirect('core:automation_list')


@login_required
@require_POST
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def automation_delete(request, pk):
    automation = get_object_or_404(Automation, pk=pk, owner=request.user)
    name = automation.name
    automation_id = str(automation.id)
    with transaction.atomic():
        tags = list(automation.condition_tags.all())
        automation.delete()
        delete_orphan_tags(tags)
    AuditEvent.log(AuditEvent.EventType.AUTOMATION_DELETED, request=request,
                   details={'automation_id': automation_id, 'name': name})
    messages.success(request, _('Automation "%(name)s" deleted.') % {'name': name})
    return redirect('core:automation_list')

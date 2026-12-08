"""Pluggable actions executed by automation steps."""
from dataclasses import dataclass, field
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy

from accounts.models import AuditEvent
from core import summary_service
from core.models import AIToolResult, SiteSettings, SummaryTemplate


@dataclass
class StepOutcome:
    status: str  # 'done' | 'waiting' | 'failed'
    output_ref: dict = field(default_factory=dict)  # ids only
    error: str = ''  # translated, human readable, no content


class Action:
    key = ''
    label = ''
    external_channel = None

    def validate_config(self, step_data):
        return {}

    def availability(self, user, site_settings):
        """'' when available, else a translated reason."""
        return ''

    def execute(self, run, step):
        raise NotImplementedError


def resolve_provider(mode, user, site_settings):
    if mode == 'local':
        return 'ollama'
    if mode == 'cloud':
        return 'anthropic'
    if (user.profile.is_summarization_secure
            or not site_settings.cloud_summarization_enabled
            or not site_settings.effective_anthropic_api_key):
        return 'ollama'
    return 'anthropic'


class CreateSummaryAction(Action):
    key = 'create_summary'
    label = gettext_lazy('Create summary')
    MODES = ('auto', 'local', 'cloud')

    def validate_config(self, step_data):
        config = step_data.get('config') or {}
        mode = config.get('mode', 'auto')
        if mode not in self.MODES:
            raise ValidationError(_('Invalid summary mode.'))
        return {'mode': mode}

    def availability(self, user, site_settings):
        return ''

    def cloud_unavailable_reason(self, user, site_settings):
        if user.profile.is_summarization_secure:
            return _('Cloud providers are disabled in secure mode')
        if not site_settings.cloud_summarization_enabled:
            return _('Cloud summarization is not enabled')
        if not site_settings.effective_anthropic_api_key:
            return _('Anthropic API key is not configured')
        return ''

    def _cap_reached(self, owner, site_settings):
        since = timezone.now() - timedelta(hours=1)
        used = AuditEvent.objects.filter(
            user=owner, event_type=AuditEvent.EventType.GENERATE_SUMMARY,
            details__automation_id__isnull=False, timestamp__gte=since).count()
        return used >= site_settings.automation_summaries_per_hour

    def execute(self, run, step):
        owner = run.automation.owner
        transcription = run.transcription
        site_settings = SiteSettings.get()

        template = SummaryTemplate.objects.filter(pk=step.get('summary_template_id')).first() \
            if step.get('summary_template_id') else None
        if template is None:
            return StepOutcome('failed', error=_('The summary template was deleted.'))

        if not (transcription.text or '').strip():
            return StepOutcome('failed', error=_('The transcription has no text to summarize'))

        if self._cap_reached(owner, site_settings):
            return StepOutcome('failed', error=_(
                'Hourly limit of automated summaries reached.'))

        mode = (step.get('config') or {}).get('mode', 'auto')
        provider = resolve_provider(mode, owner, site_settings)
        try:
            summary_service.check_summary_allowed(
                owner, transcription, template, provider, site_settings)
        except summary_service.SummaryNotAllowed as denied:
            return StepOutcome('failed', error=denied.message)

        # Written before start_summary on purpose: the hourly cap counts these events.
        AuditEvent.log(
            AuditEvent.EventType.GENERATE_SUMMARY, user=owner,
            details={
                'transcription_id': str(transcription.id),
                'template_name': template.name,
                'provider': provider,
                'automation_id': str(run.automation_id),
                'run_id': str(run.id),
            })
        try:
            result = summary_service.start_summary(
                owner, transcription, template, provider, automation_run=run)
        except summary_service.SummaryNotAllowed as denied:
            return StepOutcome('failed', error=denied.message)
        return StepOutcome('waiting', {'ai_tool_result_id': str(result.id)})


REGISTRY = {action.key: action for action in (CreateSummaryAction(),)}


def get_action(key):
    return REGISTRY.get(key)


def find_summary_result(run, before_order=None):
    """Nearest preceding create_summary output of this run, else of its ancestors."""
    ancestors = []
    seen = set()
    current = run
    while current is not None and current.pk not in seen:
        seen.add(current.pk)
        ancestors.append(current)
        current = current.parent_run
    allowed_runs = [node.pk for node in ancestors]

    for index, node in enumerate(ancestors):
        entries = sorted(node.step_results or [], key=lambda e: e.get('order', 0))
        for entry in reversed(entries):
            if index == 0 and before_order is not None and entry.get('order', 0) >= before_order:
                continue
            if entry.get('action_type') != 'create_summary':
                continue
            rid = (entry.get('output_ref') or {}).get('ai_tool_result_id')
            if not rid:
                continue
            result = AIToolResult.objects.filter(
                pk=rid, tool_type=AIToolResult.ToolType.SUMMARY,
                transcription_id=run.transcription_id,
                automation_run_id__in=allowed_runs).first()
            if result is not None and (result.result or {}).get('status') == 'completed':
                return result
            return None
    return None

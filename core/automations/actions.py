"""Pluggable actions executed by automation steps."""
from dataclasses import dataclass, field
import logging
import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy

from accounts.api_auth import sign_in_expired
from accounts.models import AuditEvent
from core import summary_service
from core.models import AIToolResult, SiteSettings, SummaryTemplate

logger = logging.getLogger(__name__)

SIGN_IN_REASON = gettext_lazy(
    'Not delivered: sign in to the web application to allow outgoing steps again.')


def outward_blocked(owner, site_settings):
    """True when the owner's web sign-in is too old for content to leave."""
    return sign_in_expired(owner, site_settings)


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
            or outward_blocked(user, site_settings)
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
        if provider != 'ollama' and outward_blocked(owner, site_settings):
            return StepOutcome('failed', error=str(SIGN_IN_REASON))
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


class _EmailStepAction(Action):
    """Shared base of the two e-mail steps (summary, content-free notification).

    Order in execute (the engine runs it in autocommit, no lock held):
    authorize -> prepare -> refuse a repeat -> store attempt_id (committed)
    -> audit 'attempt' (committed) -> send -> audit 'outcome'.
    """
    content_type = ''
    channel_off_reason = ''

    def validate_config(self, step_data):
        return {}  # the recipient is never configurable

    def availability(self, user, site_settings):
        from django.conf import settings as django_settings
        from core import notifications
        if not site_settings.is_automation_channel_enabled(self.external_channel):
            return self.channel_off_reason
        if not site_settings.email_notifications_enabled:
            return _('Email notifications are disabled')
        if not django_settings.EMAIL_HOST or not notifications.is_real_email_backend():
            return _('Email delivery is not configured')
        if not user.email:
            return _('Your account has no email address')
        return ''

    def _stored_attempt(self, run_id, order):
        from core.models import AutomationRun
        fresh = AutomationRun.objects.filter(pk=run_id).values_list(
            'step_results', flat=True).first()
        for entry in fresh or []:
            if entry.get('order') == order:
                return entry.get('attempt_id') or ''
        return ''

    def refusal(self, owner, site_settings):
        """'' to go on, else a translated reason. Runs before anything is stored."""
        return ''

    def prepare(self, run, order):
        """Return (extra_ids, error, payload). extra_ids go into every audit row and
        output_ref; payload is passed unchanged to send."""
        return {}, '', None

    def send(self, run, owner, payload):
        raise NotImplementedError

    def execute(self, run, step):
        from django.contrib.auth.models import User
        from core.automations import engine

        order = step['order']
        owner = User.objects.select_related('profile').filter(
            pk=run.automation.owner_id).first()
        if owner is None:
            return StepOutcome('failed', error=_('The automation owner no longer exists.'))
        site_settings = SiteSettings.get()
        reason = self.availability(owner, site_settings)
        if reason:
            return StepOutcome('failed', error=reason)
        reason = self.refusal(owner, site_settings)
        if reason:
            return StepOutcome('failed', error=reason)

        extra_ids, error, payload = self.prepare(run, order)
        if error:
            return StepOutcome('failed', error=error)

        if self._stored_attempt(run.id, order):
            return StepOutcome('failed', error=_(
                'Delivery state unknown, the email was not sent again.'))

        attempt_id = str(uuid.uuid4())
        transcription = run.transcription
        destination = owner.email
        base = {
            'attempt_id': attempt_id,
            'channel': self.external_channel,
            'destination': destination,
            'content_type': self.content_type,
            'transcription_id': str(transcription.id),
            **extra_ids,
            'automation_id': str(run.automation_id),
            'run_id': str(run.id),
        }
        try:
            if not engine.record_step_data(str(run.id), order, attempt_id=attempt_id):
                return StepOutcome('failed', error=_(
                    'The automation run no longer exists, the email was not sent.'))
            AuditEvent.log(
                AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND, user=owner,
                details={'phase': 'attempt', **base})
        except Exception:
            logger.exception('Automation %s: attempt record failed, email not sent', run.id)
            return StepOutcome('failed', error=_(
                'The delivery could not be recorded, the email was not sent.'))

        success = False
        try:
            self.send(run, owner, payload)
            success = True
        except Exception:
            logger.exception('Automation %s: email delivery failed', run.id)
        try:
            AuditEvent.log(
                AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND, user=owner,
                details={'phase': 'outcome', 'attempt_id': attempt_id,
                         'channel': self.external_channel, 'success': success,
                         'destination': destination, **extra_ids,
                         'run_id': str(run.id)})
        except Exception:
            logger.exception('Automation %s: outcome audit failed', run.id)
        if not success:
            return StepOutcome('failed', error=_('The email could not be delivered.'))
        return StepOutcome('done', {**extra_ids, 'attempt_id': attempt_id})


class SendEmailAction(_EmailStepAction):
    """Email the nearest preceding summary to the owner's own address."""
    key = 'send_email'
    label = gettext_lazy('Send summary by email')
    external_channel = 'email'
    content_type = 'summary'

    @property
    def channel_off_reason(self):
        return _('Email delivery of automation results is not enabled')

    def refusal(self, owner, site_settings):
        # Sign-in age: content must not leave for a person who no longer signs in.
        # REFUSAL POINT (Task 1.4 adds the notice call here, using last_login).
        last_login = owner.last_login  # noqa: F841 - read once, as the check saw it
        if outward_blocked(owner, site_settings):
            return str(SIGN_IN_REASON)
        return ''

    def prepare(self, run, order):
        result = find_summary_result(run, before_order=order)
        if result is None:
            return {}, _('There is no summary to send.'), None
        return {'ai_tool_result_id': str(result.id)}, '', result

    def send(self, run, owner, payload):
        from core import notifications
        result = payload
        producing_run = result.automation_run
        notifications.send_automation_summary_email(
            owner, run.transcription, result, run.automation.name,
            transcript_incomplete=(run.transcript_incomplete or bool(
                producing_run is not None and producing_run.transcript_incomplete)))


class SendNotificationAction(_EmailStepAction):
    """E-mail the owner a content-free notice with two links, no summary needed."""
    key = 'send_notification'
    label = gettext_lazy('Send notification by email')
    external_channel = 'email_notification'
    content_type = 'notification'

    @property
    def channel_off_reason(self):
        return _('Email notifications of automation results are not enabled')

    def send(self, run, owner, payload):
        from core import notifications
        notifications.send_automation_notification_email(
            owner, run.transcription, transcript_incomplete=run.transcript_incomplete)


REGISTRY = {action.key: action for action in (
    CreateSummaryAction(), SendEmailAction(), SendNotificationAction())}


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

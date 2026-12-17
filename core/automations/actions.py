"""Pluggable actions executed by automation steps."""
from dataclasses import dataclass, field
import json
import logging
import time
import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.debug import sensitive_variables

from accounts.api_auth import SIGN_IN_REASON, outward_blocked  # noqa: F401 - re-exported
from django.db.models import Q
from accounts.models import AuditEvent
from core import summary_service
from core.models import AIToolResult, SiteSettings, SummaryTemplate

logger = logging.getLogger(__name__)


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
        checked_last_login = owner.last_login  # read once, as the check sees it
        if provider != 'ollama' and outward_blocked(owner, site_settings):
            notify_outward_skipped(owner, checked_last_login)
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


def _claim_skip_notice(owner, checked_last_login):
    """Claim the right to send the skip notice for this sign-in period.

    One conditional UPDATE on the database: it succeeds when no notice was
    ever claimed, or the last one is older than the last_login the refusing
    check saw (the owner signed in since). Never a read-then-save, so two
    refused steps racing each other claim at most once.
    """
    from core.models import UserProfile
    due = Q(automation_skip_notified_at__isnull=True)
    if checked_last_login is not None:
        due |= Q(automation_skip_notified_at__lt=checked_last_login)
    if checked_last_login is None:
        still_checked = Q(user__last_login__isnull=True)
    else:
        still_checked = Q(user__last_login=checked_last_login)
    return UserProfile.objects.filter(user_id=owner.pk).filter(due).filter(
        still_checked).update(automation_skip_notified_at=timezone.now()) == 1


def notify_outward_skipped(owner, checked_last_login):
    """Tell the owner once per sign-in period that outgoing steps are skipped.

    checked_last_login is the last_login value the refusing check read. Returns
    True when this call sent the notice. Never raises. Preconditions (site
    switch, mail backend, address) are checked before the claim, so a notice
    that could not be sent anyway does not use it up; a failed send does.
    """
    try:
        from django.conf import settings as django_settings
        from core import notifications
        site = SiteSettings.get()
        if (not site.email_notifications_enabled or not owner.email
                or not django_settings.EMAIL_HOST
                or not notifications.is_real_email_backend()):
            return False
        if not _claim_skip_notice(owner, checked_last_login):
            return False
        try:
            notifications.send_automation_skip_notice_email(owner)
        except Exception as exc:
            logger.error('Skip notice for user %s could not be sent (%s)',
                         owner.pk, type(exc).__name__)
            return False
        try:
            AuditEvent.log(AuditEvent.EventType.AUTOMATION_SKIP_NOTICE, user=owner,
                           details={'channel': 'email'})
        except Exception as exc:
            logger.error('Skip notice audit failed for user %s (%s)',
                         owner.pk, type(exc).__name__)
        return True
    except Exception as exc:
        logger.error('Skip notice failed for user %s (%s)',
                     getattr(owner, 'pk', None), type(exc).__name__)
        return False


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
        except Exception as exc:
            logger.error('Automation %s step %s: attempt record failed, email not sent (%s)',
                         run.id, order, type(exc).__name__)
            return StepOutcome('failed', error=_(
                'The delivery could not be recorded, the email was not sent.'))

        success = False
        try:
            self.send(run, owner, payload)
            success = True
        except Exception as exc:
            logger.error('Automation %s step %s: email delivery failed (%s)',
                         run.id, order, type(exc).__name__)
        try:
            AuditEvent.log(
                AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND, user=owner,
                details={'phase': 'outcome', 'attempt_id': attempt_id,
                         'channel': self.external_channel, 'success': success,
                         'destination': destination, **extra_ids,
                         'run_id': str(run.id)})
        except Exception as exc:
            logger.error('Automation %s step %s: outcome audit failed (%s)',
                         run.id, order, type(exc).__name__)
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
        last_login = owner.last_login  # read once, as the check sees it
        if outward_blocked(owner, site_settings):
            notify_outward_skipped(owner, last_login)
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


MAX_TRIES = 3
RETRY_WAITS = (2, 10)  # seconds before the 2nd and the 3rd try


class SendWebhookAction(Action):
    """POST a content-free signal (ids and API paths) to one of the owner's endpoints.

    Protocol (spec 5.5), execute runs in autocommit with no lock held:
    1. checks: availability, sign-in age, endpoint of the owner, URL rules;
    2. refuse a repeat when an attempt_id is already stored for the step;
    3. engine.begin_delivery: delivery row (pending) + attempt_id + audit
       'attempt' in one transaction; on failure nothing is sent, no grant;
    4. up to MAX_TRIES POSTs with the same delivery id, RETRY_WAITS between
       them; before EVERY POST engine.continue_reason and the checks of 1 run
       again, a refusal ends the step with its fixed reason;
    5. delivery row delivered / failed, audit 'outcome' (its failure is logged
       and does not change the result);
    6. done {'delivery_id', 'ai_tool_result_id'} or failed with a fixed reason.

    The step is executed at most once (the engine's 'started' claim); one
    execution may POST up to MAX_TRIES times. Worst case duration is
    MAX_TRIES x webhooks.DEADLINE_SECONDS + sum(RETRY_WAITS), far below the
    engine's STARTED_STEP_TIMEOUT. Nothing here stores or logs the URL path or
    query, the secret, the body or exception text: ids, the host, status codes
    and class names only.
    """
    key = 'send_webhook'
    label = gettext_lazy('Call webhook')
    external_channel = 'webhook'

    def validate_config(self, step_data):
        return {}

    def _site_reason(self, site_settings):
        if not site_settings.is_automation_channel_enabled(self.external_channel):
            return _('Webhooks of automation results are not enabled')
        if not site_settings.automation_webhook_allowed_hosts:
            return _('No webhook hosts are allowed')
        return ''

    def availability(self, user, site_settings):
        from core.models import WebhookEndpoint
        reason = self._site_reason(site_settings)
        if reason:
            return reason
        if not WebhookEndpoint.objects.filter(owner=user).exists():
            return _('You have no webhook endpoint')
        return ''

    # The plain URL (path and query are a credential) and the signing secret live in
    # these locals: keep them out of Django error reports.
    @sensitive_variables('url', 'secret', 'target', 'ctx')
    def _checks(self, owner_id, endpoint_id):
        """Return (reason, context). context: owner, site, endpoint, target, secret.

        Everything is read fresh, so the same call serves the first send and
        every retry.
        """
        from django.contrib.auth.models import User
        from core.automations import hosts, secretbox
        from core.models import WebhookEndpoint

        owner = User.objects.select_related('profile').filter(pk=owner_id).first()
        if owner is None:
            return _('The automation owner no longer exists.'), None
        site_settings = SiteSettings.get()
        reason = self._site_reason(site_settings)
        if reason:
            return reason, None
        last_login = owner.last_login  # read once, as the check sees it
        if outward_blocked(owner, site_settings):
            notify_outward_skipped(owner, last_login)
            return str(SIGN_IN_REASON), None
        endpoint = None
        if endpoint_id:
            try:
                endpoint = WebhookEndpoint.objects.filter(pk=endpoint_id, owner=owner).first()
            except ValidationError:  # malformed id in the snapshot
                endpoint = None
        if endpoint is None:
            return _('The webhook endpoint no longer exists.'), None
        try:
            url = endpoint.get_url()
            secret = endpoint.get_secret()
        except secretbox.SecretUnavailable:
            return _('The endpoint must be created again.'), None
        try:
            target = hosts.check_webhook_url(url, site_settings.automation_webhook_allowed_hosts)
        except hosts.WebhookUrlError:
            return _('The webhook address is not allowed.'), None
        return '', {'owner': owner, 'site': site_settings, 'endpoint': endpoint,
                    'target': target, 'secret': secret}

    @staticmethod
    def _stored_attempt(run_id, order):
        from core.models import AutomationRun
        fresh = AutomationRun.objects.filter(pk=run_id).values_list(
            'step_results', flat=True).first()
        for entry in fresh or []:
            if entry.get('order') == order:
                return entry.get('attempt_id') or ''
        return ''

    @staticmethod
    @sensitive_variables('secret')
    def _headers(delivery_id, secret, body):
        from core.automations import webhooks
        return {
            'Content-Type': 'application/json',
            'User-Agent': webhooks.USER_AGENT,
            'X-Inkscriptio-Event': webhooks.EVENT_READY,
            'X-Inkscriptio-Delivery': delivery_id,
            'X-Inkscriptio-Signature': webhooks.signature_header(secret, body, time.time()),
        }

    @sensitive_variables('ctx')
    def execute(self, run, step):
        from core.automations import engine
        from core.models import WebhookDelivery

        order = step['order']
        run_id = str(run.id)
        owner_id = run.automation.owner_id
        endpoint_id = step.get('webhook_endpoint_id')

        # 1. checks
        reason, ctx = self._checks(owner_id, endpoint_id)
        if reason:
            return StepOutcome('failed', error=reason)
        summary = find_summary_result(run, before_order=order)
        summary_id = str(summary.id) if summary is not None else None
        producing_run = summary.automation_run if summary is not None else None
        transcript_incomplete = bool(run.transcript_incomplete or (
            producing_run is not None and producing_run.transcript_incomplete))

        owner = ctx['owner']

        # 2. at most once
        if self._stored_attempt(run_id, order):
            return StepOutcome('failed', error=_(
                'Delivery state unknown, the webhook was not sent again.'))

        # 3. delivery row (the read grant), attempt_id and audit 'attempt' together
        host = ctx['target'].host
        ids = {
            'channel': self.external_channel,
            'destination': host,
            'content_type': 'signal',
            'transcription_id': str(run.transcription_id),
            'endpoint_id': str(ctx['endpoint'].id),
            'ai_tool_result_id': summary_id,
            'automation_id': str(run.automation_id),
            'run_id': run_id,
        }
        try:
            delivery = engine.begin_delivery(run_id, order, {
                'owner': owner,
                'transcription_id': run.transcription_id,
                'endpoint': ctx['endpoint'],
                'readable_until': timezone.now() + WebhookDelivery.READ_WINDOW,
            }, ids)
        except Exception as exc:
            logger.error('Automation %s step %s: delivery record failed, webhook not sent (%s)',
                         run_id, order, type(exc).__name__)
            return StepOutcome('failed', error=_(
                'The delivery could not be recorded, the webhook was not sent.'))
        if delivery is None:
            return StepOutcome('failed', error=_(
                'The automation run is no longer on this step, the webhook was not sent.'))
        delivery_id = str(delivery.id)
        progress = {'tries': 0, 'posted': False, 'in_post': False, 'sent': False}

        def audit_outcome(success, status, tries):
            try:
                AuditEvent.log(
                    AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND, user=owner,
                    details={'phase': 'outcome', 'attempt_id': delivery_id,
                             'delivery_id': delivery_id, 'channel': self.external_channel,
                             'success': success, 'status': status, 'tries': tries,
                             'destination': host, 'ai_tool_result_id': summary_id,
                             'run_id': run_id})
            except Exception as exc:
                logger.error('Automation %s step %s: outcome audit failed (%s)',
                             run_id, order, type(exc).__name__)

        try:
            delivered, tries, last_status, stop_reason = self._send_series(
                run, order, owner_id, endpoint_id, ctx, delivery, summary_id,
                transcript_incomplete, progress)
        except Exception as exc:
            # Anything outside the expected failures (database error, signal build...):
            # ids and the class name only, the row closed honestly, an outcome row.
            logger.error('Automation %s step %s: webhook delivery %s failed unexpectedly (%s)',
                         run_id, order, delivery_id, type(exc).__name__)
            self._close_unexpected(delivery, progress, run_id, order)
            audit_outcome(False, 'error', progress['tries'])
            return StepOutcome('failed', error=_('The webhook could not be delivered.'))

        audit_outcome(delivered, last_status, tries)

        # 6. step result
        if delivered:
            return StepOutcome('done', {'delivery_id': delivery_id,
                                        'ai_tool_result_id': summary_id})
        if stop_reason:
            return StepOutcome('failed', error=stop_reason)
        return StepOutcome('failed', error=_('The webhook could not be delivered.'))

    @sensitive_variables('ctx', 'headers')
    def _send_series(self, run, order, owner_id, endpoint_id, ctx, delivery, summary_id,
                     transcript_incomplete, progress):
        """Steps 4 and 5 (tries, row outcome). Returns (delivered, tries, last_status,
        stop_reason). progress['posted'] turns True right before the first POST,
        progress['in_post'] is True while a POST call is running, progress['sent']
        turns True once a POST reported that request bytes may have been written."""
        from core.automations import engine, webhooks
        from core.models import WebhookDelivery

        run_id = str(run.id)
        delivery_id = str(delivery.id)
        body = json.dumps(webhooks.build_signal(
            delivery, run.automation_id, run.id, summary_id, transcript_incomplete),
            separators=(',', ':')).encode('utf-8')

        # 4. tries, each one re-checked right before the POST
        tries = 0
        last_status = 'not_sent'
        delivered = False
        stop_reason = ''
        for attempt in range(MAX_TRIES):
            if attempt:
                time.sleep(RETRY_WAITS[attempt - 1])
            stop_reason = engine.continue_reason(run_id, order)
            if not stop_reason:
                stop_reason, ctx = self._checks(owner_id, endpoint_id)
            if stop_reason:
                break
            headers = self._headers(delivery_id, ctx['secret'], body)
            progress['posted'] = True
            progress['in_post'] = True
            try:
                result = webhooks.post(ctx['target'], body, headers,
                                       ctx['site'].automation_webhook_allow_private)
            except Exception as exc:  # post never raises; keep the engine safe anyway
                logger.error('Automation %s step %s: webhook transport raised (%s)',
                             run_id, order, type(exc).__name__)
                result = webhooks.PostResult(None, 'error', False)   # sent unknown: True
            if result.sent:
                progress['sent'] = True
            progress['in_post'] = False
            tries += 1
            progress['tries'] = tries
            last_status = str(result.code)[:20]
            WebhookDelivery.objects.filter(
                pk=delivery.pk, status=WebhookDelivery.Status.PENDING,
            ).update(tries=tries, last_status=last_status)
            logger.info('Automation %s step %s: webhook delivery %s try %s -> %s',
                        run_id, order, delivery_id, tries, last_status)
            if result.status is not None and 200 <= result.status <= 299:
                delivered = True
                break
            if not result.retryable:
                break

        # 5. outcome on the row; a signal of which no byte was written (never
        # attempted, or every try refused before the write) grants no read window
        final = WebhookDelivery.Status.DELIVERED if delivered else WebhookDelivery.Status.FAILED
        update = {'status': final, 'tries': tries, 'last_status': last_status}
        if not delivered and not progress.get('sent'):
            update['readable_until'] = timezone.now()
        WebhookDelivery.objects.filter(
            pk=delivery.pk, status=WebhookDelivery.Status.PENDING).update(**update)
        return delivered, tries, last_status, stop_reason

    @staticmethod
    def _close_unexpected(delivery, progress, run_id, order):
        """Close a pending row after an unexpected error. No request byte written
        (no POST made, or every POST reported sent=False): failed, read window
        ended. A POST may have gone out, or one was interrupted: unknown (the
        receiver may have it), the read window stays. Never raises."""
        from core.models import WebhookDelivery
        try:
            if progress.get('sent') or progress.get('in_post'):
                update = {'status': WebhookDelivery.Status.UNKNOWN}
            else:
                update = {'status': WebhookDelivery.Status.FAILED,
                          'readable_until': timezone.now()}
            WebhookDelivery.objects.filter(
                pk=delivery.pk, status=WebhookDelivery.Status.PENDING,
            ).update(tries=progress['tries'], last_status='error', **update)
        except Exception as exc:
            logger.error('Automation %s step %s: delivery row not closed (%s)',
                         run_id, order, type(exc).__name__)


REGISTRY = {action.key: action for action in (
    CreateSummaryAction(), SendEmailAction(), SendNotificationAction(), SendWebhookAction())}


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

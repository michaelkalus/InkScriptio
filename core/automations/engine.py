"""Automation engine: creates runs, executes their steps and repairs stuck runs.

State of a step result entry (``AutomationRun.step_results[i]['status']``):
    (missing) -> started   advance, before execute (committed before any I/O)
    started   -> done      advance, after execute returned 'done'
    started   -> waiting   advance, after execute returned 'waiting'
    waiting   -> done      on_summary_finished / reconcile (summary completed)
    any       -> failed    finish_run(FAILED, ...)
A step left in 'started' is never executed again (side effects stay at most
once); reconcile_runs fails it with a fixed reason after STARTED_STEP_TIMEOUT.

Webhook delivery rows (WebhookDelivery.status), see actions.SendWebhookAction:
    pending   begin_delivery, in the same transaction as attempt_id and the
              'attempt' audit row (the row is the read grant from here on)
    pending -> delivered | failed   the action, after its last try
    pending -> unknown   expire_pending_deliveries (reconcile), when the
              worker died mid-series; nothing is sent again

Run status: running -> completed | failed, only through finish_run, which is
guarded so the terminal transition happens exactly once.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone, translation
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _

from accounts.models import AuditEvent
from core.notifications import get_user_language
from core.models import (
    AIToolResult, Automation, AutomationRun, MediaFile, SiteSettings, Transcription,
)

logger = logging.getLogger(__name__)

STARTED = 'started'
WAITING = 'waiting'
DONE = 'done'
FAILED = 'failed'

REQUEUE_AFTER = timedelta(minutes=15)
STARTED_STEP_TIMEOUT = timedelta(minutes=15)
RUN_TIMEOUT = timedelta(hours=6)

TERMINAL = (AutomationRun.Status.COMPLETED, AutomationRun.Status.FAILED)


# -- helpers -----------------------------------------------------------------

def _now_iso():
    return timezone.now().isoformat()


def _source_of(transcription):
    if not transcription.media_file_id:
        return ''
    try:
        return transcription.media_file.source
    except MediaFile.DoesNotExist:  # deleted after this instance was loaded
        return ''


def _snapshot(automation):
    return [
        {
            'order': step.order,
            'action_type': step.action_type,
            'config': step.config or {},
            'summary_template_id': str(step.summary_template_id) if step.summary_template_id else None,
            'webhook_endpoint_id': str(step.webhook_endpoint_id) if step.webhook_endpoint_id else None,
        }
        for step in automation.steps.order_by('order')
    ]


def _new_entry(step):
    return {
        'order': step['order'],
        'action_type': step.get('action_type', ''),
        'status': '',
        'started_at': None,
        'finished_at': None,
        'error': '',
        'output_ref': {},
    }


def _find_entry(results, order):
    for entry in results:
        if entry.get('order') == order:
            return entry
    return None


def _step_by_order(run, order):
    for step in run.steps_snapshot or []:
        if step.get('order') == order:
            return step
    return None


def _current(run):
    """(step, entry) of the run's current step; (None, None) past the end."""
    snapshot = run.steps_snapshot or []
    if run.current_step >= len(snapshot):
        return None, None
    step = snapshot[run.current_step]
    return step, _find_entry(run.step_results or [], step['order'])


def _owner_language(run_id):
    """Language of the run owner (profile preference, else the site default).

    Reasons stored in step_results are translated with gettext inside Celery,
    where no language is active: render them in the owner's language.
    """
    run = (AutomationRun.objects.select_related('automation__owner__profile')
           .filter(pk=run_id).first())
    if run is None:
        return settings.LANGUAGE_CODE
    return get_user_language(run.automation.owner)


def _lock(run_id):
    return (AutomationRun.objects.select_for_update(of=('self',))
            .select_related('automation', 'automation__owner', 'transcription')
            .filter(pk=run_id).first())


def _save_if_unchanged(run, expected_step, **extra):
    """Compare-and-set write of step_results (and extra fields) for a running run."""
    updated = AutomationRun.objects.filter(
        pk=run.pk, status=AutomationRun.Status.RUNNING, current_step=expected_step,
    ).update(step_results=run.step_results, **extra)
    return updated == 1


def _precheck_reason(run):
    """'' when the run may execute its next step, else a fixed translated reason."""
    automation = run.automation
    transcription = run.transcription
    if not SiteSettings.get().automations_enabled:
        return _('Automations are disabled')
    if not automation.enabled:
        return _('The automation is disabled')
    if not automation.owner.is_active:
        return _('The owner account is inactive')
    if (transcription.status != Transcription.Status.COMPLETED
            or transcription.owner_id != automation.owner_id):
        return _('The transcription is no longer available')
    return ''


# -- public API --------------------------------------------------------------

def _transcript_state(transcription):
    """Incomplete-transcript fields for a new run (Transcription.incomplete_chunk_counts)."""
    counts = transcription.incomplete_chunk_counts()
    if counts is None:
        return {'transcript_incomplete': False, 'transcript_failed_chunks': None,
                'transcript_total_chunks': None}
    failed, total = counts
    return {'transcript_incomplete': True, 'transcript_failed_chunks': failed,
            'transcript_total_chunks': total}


def evaluate_triggers(transcription):
    """Start runs for the owner's matching automations. Never raises."""
    runs = []
    try:
        with transaction.atomic():
            if not SiteSettings.get().automations_enabled:
                return []
            if transcription.is_ephemeral or transcription.status != Transcription.Status.COMPLETED:
                return []
            source = _source_of(transcription)
            automations = Automation.objects.filter(
                owner_id=transcription.owner_id, enabled=True,
                trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
            for automation in automations:
                if not automation.matches(transcription, source):
                    continue
                run = start_run(automation, transcription)
                if run is not None:
                    runs.append(run)
                    enqueue_advance(run.id)
    except Exception:
        logger.exception('Automation trigger evaluation failed for transcription %s',
                         getattr(transcription, 'pk', None))
        return []
    return runs


def start_run(automation, transcription, parent_run=None):
    """Create a run with a step snapshot, or None (duplicate, too deep, invalid)."""
    depth = parent_run.depth + 1 if parent_run is not None else 0
    if depth > Automation.MAX_DEPTH:
        return None
    if automation.get_invalid_reason():
        return None
    source = parent_run.source if parent_run is not None else _source_of(transcription)
    if parent_run is not None:
        # A chained run works on the same text the parent run used.
        incomplete = {
            'transcript_incomplete': parent_run.transcript_incomplete,
            'transcript_failed_chunks': parent_run.transcript_failed_chunks,
            'transcript_total_chunks': parent_run.transcript_total_chunks,
        }
    else:
        incomplete = _transcript_state(transcription)
    try:
        with transaction.atomic():
            return AutomationRun.objects.create(
                automation=automation, transcription=transcription, parent_run=parent_run,
                depth=depth, source=source, steps_snapshot=_snapshot(automation),
                step_results=[], **incomplete)
    except IntegrityError:
        # Only the unique (automation, transcription) constraint means "already ran".
        if AutomationRun.objects.filter(
                automation=automation, transcription=transcription).exists():
            return None
        raise


def enqueue_advance(run_id):
    """Publish advance_run after the current transaction commits. Never raises."""
    run_id = str(run_id)

    def _publish():
        try:
            from core.tasks import advance_run
            advance_run.apply_async(args=[run_id], queue='celery')
        except Exception:
            logger.exception('Could not publish advance_run for automation run %s; '
                             'reconcile will retry', run_id)

    transaction.on_commit(_publish)


def advance(run_id):
    """Execute steps from current_step until one waits, fails or the list ends."""
    with translation.override(_owner_language(run_id)):
        _advance(run_id)


def _advance(run_id):
    while True:
        claimed = _claim_step(run_id)
        if claimed is None:
            return
        run, index, step, action = claimed
        try:
            outcome = action.execute(run, step)
        except Exception:
            logger.exception('Automation step %s of run %s raised', step.get('order'), run_id)
            from core.automations.actions import StepOutcome
            outcome = StepOutcome(FAILED, error=_('The step failed unexpectedly'))
        if not _record_outcome(run_id, index, step, outcome):
            return


def _claim_step(run_id):
    """Short transaction: validate state and mark the current step started.

    Returns (run, index, step, action) when the caller should execute the step.
    """
    from core.automations.actions import get_action

    with transaction.atomic():
        run = _lock(run_id)
        if run is None or run.status != AutomationRun.Status.RUNNING:
            return None
        step, entry = _current(run)
        if step is None:
            finish_run(run, AutomationRun.Status.COMPLETED)
            return None
        if entry is not None and entry.get('status') in (STARTED, WAITING, DONE):
            # Waiting for a callback, or in flight / interrupted (left to reconcile).
            return None
        reason = _precheck_reason(run)
        if reason:
            finish_run(run, AutomationRun.Status.FAILED, reason, failed_step=step['order'])
            return None
        action = get_action(step.get('action_type'))
        if action is None:
            finish_run(run, AutomationRun.Status.FAILED,
                       _('The automation has an unknown step type.'), failed_step=step['order'])
            return None
        results = list(run.step_results or [])
        if entry is None:
            entry = _new_entry(step)
            results.append(entry)
        entry.update(status=STARTED, started_at=_now_iso(), finished_at=None,
                     error='', output_ref={})
        run.step_results = results
        if not _save_if_unchanged(run, run.current_step):
            return None
        return run, run.current_step, step, action


def _record_outcome(run_id, index, step, outcome):
    """Short transaction: store the outcome. True when advance should continue."""
    with transaction.atomic():
        run = _lock(run_id)
        if (run is None or run.status != AutomationRun.Status.RUNNING
                or run.current_step != index):
            return False
        results = list(run.step_results or [])
        entry = _find_entry(results, step['order'])
        if entry is None or entry.get('status') != STARTED:
            return False
        output_ref = dict(outcome.output_ref or {})
        entry['output_ref'] = output_ref
        run.step_results = results

        if outcome.status == DONE:
            entry.update(status=DONE, finished_at=_now_iso())
            return _save_if_unchanged(run, index, current_step=index + 1)

        if outcome.status == WAITING:
            entry['status'] = WAITING
            if not _save_if_unchanged(run, index):
                return False
            return _settle_if_result_finished(run, index, entry)

        _save_if_unchanged(run, index)
        finish_run(run, AutomationRun.Status.FAILED,
                   outcome.error or _('The step failed'), failed_step=step['order'])
        return False


def _settle_if_result_finished(run, index, entry):
    """The summary may have finished before the step was recorded as waiting.

    Its callback was then ignored, so settle the wait here. True to continue.
    """
    result_id = (entry.get('output_ref') or {}).get('ai_tool_result_id')
    if not result_id:
        return False
    result = AIToolResult.objects.filter(pk=result_id).first()
    status = ((result.result or {}).get('status') if result is not None else None)
    if status == 'completed':
        entry.update(status=DONE, finished_at=_now_iso())
        return _save_if_unchanged(run, index, current_step=index + 1)
    if status == 'failed':
        finish_run(run, AutomationRun.Status.FAILED, _('Summary generation failed'),
                   failed_step=entry['order'])
    return False


def on_summary_finished(run_id, result_id, success):
    """Callback from the summary task. Duplicate, late or mismatched calls are no-ops."""
    with translation.override(_owner_language(run_id)):
        _settle_wait(run_id, result_id, success, _('Summary generation failed'))


def _settle_wait(run_id, result_id, success, failure_reason):
    """Resolve the wait of the current step on result_id. True when it acted."""
    with transaction.atomic():
        run = _lock(run_id)
        if run is None or run.status != AutomationRun.Status.RUNNING:
            return False
        step, entry = _current(run)
        if step is None or entry is None or entry.get('status') != WAITING:
            return False
        waited_on = (entry.get('output_ref') or {}).get('ai_tool_result_id')
        if not waited_on or str(waited_on) != str(result_id):
            return False
        index = run.current_step
        if not success:
            return finish_run(run, AutomationRun.Status.FAILED, failure_reason,
                              failed_step=step['order'])
        results = list(run.step_results)
        entry = _find_entry(results, step['order'])
        entry.update(status=DONE, finished_at=_now_iso())
        run.step_results = results
        if not _save_if_unchanged(run, index, current_step=index + 1):
            return False
        enqueue_advance(run.id)
        return True


def finish_run(run, status, reason='', failed_step=None):
    """The one guarded terminal transition. False when the run is already terminal."""
    with transaction.atomic():
        fresh = _lock(run.pk)
        if fresh is None or fresh.status != AutomationRun.Status.RUNNING:
            return False
        results = list(fresh.step_results or [])
        if status == AutomationRun.Status.FAILED:
            if failed_step is None:
                current_step, _entry = _current(fresh)
                failed_step = current_step['order'] if current_step else None
            if failed_step is not None:
                entry = _find_entry(results, failed_step)
                if entry is None:
                    entry = _new_entry(_step_by_order(fresh, failed_step) or {'order': failed_step})
                    results.append(entry)
                entry.update(status=FAILED, error=str(reason), finished_at=_now_iso())
        finished_at = timezone.now()
        updated = AutomationRun.objects.filter(
            pk=fresh.pk, status=AutomationRun.Status.RUNNING,
        ).update(status=status, finished_at=finished_at, step_results=results)
        if updated != 1:
            return False
        for obj in (run, fresh):
            obj.status = status
            obj.finished_at = finished_at
            obj.step_results = results

        automation = fresh.automation
        AuditEvent.log(
            AuditEvent.EventType.AUTOMATION_RUN, user=automation.owner,
            details={
                'automation_id': str(automation.id),
                'automation_name': automation.name,
                'transcription_id': str(fresh.transcription_id),
                'run_id': str(fresh.id),
                'status': status,
                'failed_step': failed_step if status == AutomationRun.Status.FAILED else None,
                'depth': fresh.depth,
                'transcript_incomplete': fresh.transcript_incomplete,
            })
        if status == AutomationRun.Status.COMPLETED:
            _start_chained(fresh)
        return True


def _start_chained(run):
    if not SiteSettings.get().automations_enabled:
        return
    automation = run.automation
    transcription = run.transcription
    children = automation.chained_automations.filter(
        enabled=True, owner_id=automation.owner_id,
        trigger_type=Automation.Trigger.AUTOMATION_COMPLETED)
    for child in children:
        try:
            with transaction.atomic():
                if not child.matches(transcription, run.source):
                    continue
                child_run = start_run(child, transcription, parent_run=run)
                if child_run is not None:
                    enqueue_advance(child_run.id)
        except Exception:
            logger.exception('Could not start chained automation %s after run %s',
                             child.pk, run.pk)


def record_step_data(run_id, order, **data):
    """Merge data into the step result entry for order (created when missing).

    The step status is owned by the engine and cannot be set through here.
    Returns True when the data was stored; False when the run no longer exists
    or is no longer running, and when an attempt_id is already stored for the
    step (an attempt id is written once and never replaced).
    """
    if 'status' in data:
        raise ValueError('record_step_data cannot set the step status')
    with transaction.atomic():
        run = _lock(run_id)
        if run is None or run.status != AutomationRun.Status.RUNNING:
            return False
        results = list(run.step_results or [])
        entry = _find_entry(results, order)
        if entry is not None and 'attempt_id' in data and entry.get('attempt_id'):
            return False
        if entry is None:
            entry = _new_entry(_step_by_order(run, order) or {'order': order})
            results.append(entry)
        entry.update(data)
        run.step_results = results
        run.save(update_fields=['step_results'])
    return True


def begin_delivery(run_id, order, delivery_kwargs, audit_details):
    """Create the webhook delivery row, store its id as attempt_id, audit 'attempt'.

    One transaction under the run lock. Returns the WebhookDelivery, or None
    (nothing written) unless the run is running and its current step is
    ``order`` in state 'started' without an attempt_id. Any exception rolls
    everything back: no row, no grant, no attempt_id, no audit row.
    """
    from core.models import WebhookDelivery
    with transaction.atomic():
        run = _lock(run_id)
        if run is None or run.status != AutomationRun.Status.RUNNING:
            return None
        step, entry = _current(run)
        if (step is None or step.get('order') != order or entry is None
                or entry.get('status') != STARTED or entry.get('attempt_id')):
            return None
        delivery = WebhookDelivery.objects.create(run=run, **delivery_kwargs)
        results = list(run.step_results or [])
        entry = _find_entry(results, order)
        entry['attempt_id'] = str(delivery.id)
        run.step_results = results
        if not _save_if_unchanged(run, run.current_step):
            transaction.set_rollback(True)
            return None
        AuditEvent.log(
            AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND, user=delivery_kwargs.get('owner'),
            details={'phase': 'attempt', 'attempt_id': str(delivery.id),
                     'delivery_id': str(delivery.id), **audit_details})
        return delivery


def continue_reason(run_id, order):
    """'' when a step in flight may go on (e.g. retry a POST), else a fixed reason.

    Re-reads the run: it must still be running, on ``order``, in state
    'started', and pass _precheck_reason (switch, automation, owner,
    transcription).
    """
    run = (AutomationRun.objects
           .select_related('automation', 'automation__owner', 'transcription')
           .filter(pk=run_id).first())
    if run is None or run.status != AutomationRun.Status.RUNNING:
        return _('The automation run is no longer running.')
    step, entry = _current(run)
    if (step is None or step.get('order') != order or entry is None
            or entry.get('status') != STARTED):
        return _('The automation run is no longer running.')
    return _precheck_reason(run)


def may_continue(run_id, order):
    return not continue_reason(run_id, order)


def expire_pending_deliveries():
    """Mark pending webhook deliveries older than the step timeout 'unknown'.

    Their worker died mid-series; nothing is sent again. The read grant
    (readable_until) stays: the receiver may have got the request.
    """
    from core.models import WebhookDelivery
    cutoff = timezone.now() - STARTED_STEP_TIMEOUT
    return WebhookDelivery.objects.filter(
        status=WebhookDelivery.Status.PENDING, created_at__lt=cutoff,
    ).update(status=WebhookDelivery.Status.UNKNOWN)


def reconcile_runs():
    """Repair running runs whose callback or task was lost. Returns runs touched."""
    try:
        expired = expire_pending_deliveries()
        if expired:
            logger.info('Marked %s interrupted webhook deliveries unknown', expired)
    except Exception as exc:
        logger.error('Expiring pending webhook deliveries failed (%s)', type(exc).__name__)
    touched = 0
    run_ids = list(AutomationRun.objects.filter(
        status=AutomationRun.Status.RUNNING).values_list('pk', flat=True))
    for run_id in run_ids:
        try:
            with translation.override(_owner_language(run_id)):
                if _reconcile_one(run_id):
                    touched += 1
        except Exception:
            logger.exception('Reconcile failed for automation run %s', run_id)
    return touched


def _last_activity(run):
    latest = run.started_at
    for entry in run.step_results or []:
        for key in ('started_at', 'finished_at'):
            value = parse_datetime(entry.get(key) or '')
            if value is not None and value > latest:
                latest = value
    return latest


def _reconcile_one(run_id):
    run = AutomationRun.objects.filter(pk=run_id, status=AutomationRun.Status.RUNNING).first()
    if run is None:
        return False
    now = timezone.now()
    if run.started_at < now - RUN_TIMEOUT:
        return finish_run(run, AutomationRun.Status.FAILED, _('Timed out'))

    step, entry = _current(run)
    state = entry.get('status') if entry else ''
    if state == WAITING:
        result_id = (entry.get('output_ref') or {}).get('ai_tool_result_id')
        result = AIToolResult.objects.filter(pk=result_id).first() if result_id else None
        if result is None:
            return _settle_wait(run_id, result_id, False, _('The summary was deleted'))
        status = (result.result or {}).get('status')
        if status == 'completed':
            return _settle_wait(run_id, result_id, True, '')
        if status == 'failed':
            return _settle_wait(run_id, result_id, False, _('Summary generation failed'))
        return False

    if state == STARTED:
        return _fail_interrupted_step(run_id, run.current_step, now)

    if _last_activity(run) < now - REQUEUE_AFTER:
        enqueue_advance(run.id)
        return True
    return False


def _fail_interrupted_step(run_id, index, now):
    """Fail a run whose current step stayed 'started' too long. Never re-executes it."""
    with transaction.atomic():
        run = _lock(run_id)
        if (run is None or run.status != AutomationRun.Status.RUNNING
                or run.current_step != index):
            return False
        step, entry = _current(run)
        if entry is None or entry.get('status') != STARTED:
            return False
        started_at = parse_datetime(entry.get('started_at') or '') or run.started_at
        if started_at >= now - STARTED_STEP_TIMEOUT:
            return False
        return finish_run(run, AutomationRun.Status.FAILED, _('Step interrupted'),
                          failed_step=step['order'])


def purge_old_runs(days):
    """Delete finished runs older than days. None keeps them forever."""
    if days is None:
        return 0
    cutoff = timezone.now() - timedelta(days=days)
    _total, per_model = AutomationRun.objects.filter(
        status__in=TERMINAL, finished_at__lt=cutoff).delete()
    return per_model.get(AutomationRun._meta.label, 0)

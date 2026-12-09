"""Automation engine: run state machine, callbacks, chaining and reconcile."""
import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import AuditEvent
from core.automations import engine
from core.automations.actions import REGISTRY, Action, StepOutcome
from core.models import (
    AIToolResult, Automation, AutomationRun, AutomationStep, MediaFile, SiteSettings,
    Tag, Transcription,
)

CALLS = []


class DoneAction(Action):
    key = 'stub_done'

    def execute(self, run, step):
        CALLS.append(('done', step['order']))
        return StepOutcome('done', {'stub': step['order']})


class FailAction(Action):
    key = 'stub_fail'

    def execute(self, run, step):
        CALLS.append(('fail', step['order']))
        return StepOutcome('failed', error='Stub step failed')


class WaitAction(Action):
    key = 'stub_wait'

    def execute(self, run, step):
        CALLS.append(('wait', step['order']))
        result = AIToolResult.objects.create(
            transcription=run.transcription, tool_type=AIToolResult.ToolType.SUMMARY,
            llm_provider='ollama', result={'status': 'queued'}, automation_run=run)
        return StepOutcome('waiting', {'ai_tool_result_id': str(result.id)})


class RaiseAction(Action):
    key = 'stub_raise'

    def execute(self, run, step):
        CALLS.append(('raise', step['order']))
        raise RuntimeError('secret transcript text in exception')


STUBS = {a.key: a for a in (DoneAction(), FailAction(), WaitAction(), RaiseAction())}


class EngineBase(TestCase):
    def setUp(self):
        CALLS.clear()
        registry_patch = patch.dict(REGISTRY, STUBS)
        registry_patch.start()
        self.addCleanup(registry_patch.stop)
        self.advance_run = MagicMock()
        task_patch = patch('core.tasks.advance_run', self.advance_run, create=True)
        task_patch.start()
        self.addCleanup(task_patch.stop)

        self.site = SiteSettings.get()
        self.site.automations_enabled = True
        self.site.save()
        self.user = User.objects.create_user('eng', 'eng@example.com', 'pw')
        self.media = MediaFile.objects.create(
            owner=self.user, original_filename='a.wav', file_size=10, duration_seconds=5,
            source=MediaFile.Source.RECORDING)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=self.media, status=Transcription.Status.COMPLETED,
            text='Secret transcript text.')

    def mark_started(self, run, started_at, order=1):
        """Put step order into the 'started' state (record_step_data cannot set status)."""
        entry = engine._new_entry(engine._step_by_order(run, order))
        entry.update(status='started', started_at=started_at)
        AutomationRun.objects.filter(pk=run.pk).update(step_results=[entry])

    def make_automation(self, steps, owner=None, enabled=True, name='auto', **kwargs):
        kwargs.setdefault('trigger_type', Automation.Trigger.TRANSCRIPTION_COMPLETED)
        automation = Automation.objects.create(
            owner=owner or self.user, name=name, enabled=enabled, **kwargs)
        for order, kind in enumerate(steps, start=1):
            AutomationStep.objects.create(
                automation=automation, order=order, action_type=f'stub_{kind}')
        return automation

    def chained(self, parent, steps=('done',), **kwargs):
        return self.make_automation(
            steps, name='child', trigger_type=Automation.Trigger.AUTOMATION_COMPLETED,
            trigger_automation=parent, **kwargs)

    def start(self, automation, transcription=None):
        return engine.start_run(automation, transcription or self.t)

    def refresh(self, run):
        run.refresh_from_db()
        return run

    def entry(self, run, order):
        return next(e for e in run.step_results if e['order'] == order)

    def enqueued_ids(self):
        return [c.kwargs['args'][0] for c in self.advance_run.apply_async.call_args_list]

    def result_id(self, run, order):
        return self.entry(self.refresh(run), order)['output_ref']['ai_tool_result_id']

    def run_events(self):
        return AuditEvent.objects.filter(event_type=AuditEvent.EventType.AUTOMATION_RUN)


class EvaluateTriggersTest(EngineBase):
    def test_no_runs_when_automations_disabled(self):
        self.site.automations_enabled = False
        self.site.save()
        self.make_automation(['done'])
        self.assertEqual(engine.evaluate_triggers(self.t), [])
        self.assertEqual(AutomationRun.objects.count(), 0)

    def test_only_owner_enabled_matching_automations_run(self):
        other = User.objects.create_user('other', 'o@example.com', 'pw')
        mine = self.make_automation(['done'], name='mine')
        self.make_automation(['done'], name='disabled', enabled=False)
        self.make_automation(['done'], name='foreign', owner=other)
        self.make_automation(['done'], name='wrong source', condition_sources=['upload'])
        chained = self.chained(mine)
        with self.captureOnCommitCallbacks(execute=True):
            runs = engine.evaluate_triggers(self.t)
        self.assertEqual([r.automation for r in runs], [mine])
        self.assertFalse(AutomationRun.objects.filter(automation=chained).exists())
        run = runs[0]
        self.assertEqual(run.source, 'recording')
        self.assertEqual(run.depth, 0)
        self.assertEqual(run.status, AutomationRun.Status.RUNNING)
        self.assertEqual(self.enqueued_ids(), [str(run.id)])

    def test_ephemeral_transcription_skipped(self):
        self.make_automation(['done'])
        self.t.is_ephemeral = True
        self.t.save()
        self.assertEqual(engine.evaluate_triggers(self.t), [])
        self.assertEqual(AutomationRun.objects.count(), 0)

    def test_not_completed_transcription_skipped(self):
        self.make_automation(['done'])
        self.t.status = Transcription.Status.FAILED
        self.t.save()
        self.assertEqual(engine.evaluate_triggers(self.t), [])

    def test_deleted_media_uses_empty_source(self):
        any_source = self.make_automation(['done'], name='any')
        self.make_automation(['done'], name='rec', condition_sources=['recording'])
        self.media.delete()
        self.t.refresh_from_db()
        runs = engine.evaluate_triggers(self.t)
        self.assertEqual([r.automation for r in runs], [any_source])
        self.assertEqual(runs[0].source, '')

    def test_invalid_automation_not_started(self):
        self.make_automation([])  # no steps
        self.assertEqual(engine.evaluate_triggers(self.t), [])

    def test_second_completion_does_not_create_second_run(self):
        self.make_automation(['done'])
        self.assertEqual(len(engine.evaluate_triggers(self.t)), 1)
        self.assertEqual(engine.evaluate_triggers(self.t), [])
        self.assertEqual(AutomationRun.objects.count(), 1)

    def test_other_integrity_errors_are_not_swallowed_by_start_run(self):
        automation = self.make_automation(['done'])
        with patch.object(AutomationRun.objects, 'create',
                          side_effect=IntegrityError('NOT NULL constraint failed')):
            with self.assertRaises(IntegrityError):
                engine.start_run(automation, self.t)

    def test_evaluate_triggers_swallows_errors_and_leaves_caller_transaction_usable(self):
        self.make_automation(['done'])
        existing = AutomationRun.objects.create(
            automation=self.make_automation(['done'], name='x'), transcription=self.t)

        def broken_start_run(automation, transcription, parent_run=None):
            # A real database error inside the engine (duplicate row, not via start_run).
            AutomationRun.objects.create(
                automation=existing.automation, transcription=transcription)

        with transaction.atomic():
            with patch('core.automations.engine.start_run', side_effect=broken_start_run), \
                    self.assertLogs('core.automations.engine', level='ERROR'):
                self.assertEqual(engine.evaluate_triggers(self.t), [])
            # The caller's transaction must still accept queries.
            Tag.objects.create(name='after', owner=self.user)
        self.assertTrue(Tag.objects.filter(name='after').exists())

    def test_tag_condition_with_deleted_tag_does_not_fire(self):
        tag = Tag.objects.create(name='meeting', owner=self.user)
        self.t.tags.add(tag)
        automation = self.make_automation(['done'], condition_tag_required=True)
        automation.condition_tags.add(tag)
        tag.delete()
        self.assertEqual(engine.evaluate_triggers(self.t), [])


class AdvanceTest(EngineBase):
    def test_steps_run_in_order_and_run_completes(self):
        run = self.start(self.make_automation(['done', 'done', 'done']))
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(CALLS, [('done', 1), ('done', 2), ('done', 3)])
        self.assertEqual(run.status, AutomationRun.Status.COMPLETED)
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(run.current_step, 3)
        self.assertEqual([e['status'] for e in run.step_results], ['done'] * 3)
        self.assertEqual(self.entry(run, 2)['output_ref'], {'stub': 2})
        for e in run.step_results:
            self.assertIsNotNone(e['started_at'])
            self.assertIsNotNone(e['finished_at'])

    def test_failed_step_stops_chain(self):
        run = self.start(self.make_automation(['done', 'fail', 'done']))
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(CALLS, [('done', 1), ('fail', 2)])
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 2)['status'], 'failed')
        self.assertEqual(self.entry(run, 2)['error'], 'Stub step failed')
        self.assertEqual(len(run.step_results), 2)

    def test_raising_action_fails_with_fixed_reason(self):
        run = self.start(self.make_automation(['raise', 'done']))
        with self.assertLogs('core.automations.engine', level='ERROR'):
            engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertNotIn('secret', json.dumps(run.step_results))
        self.assertTrue(self.entry(run, 1)['error'])

    def test_unknown_action_fails_run(self):
        automation = self.make_automation(['done'])
        run = self.start(automation)
        run.steps_snapshot[0]['action_type'] = 'gone'
        run.save()
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(CALLS, [])

    def test_waiting_step_pauses_then_resumes(self):
        run = self.start(self.make_automation(['wait', 'done']))
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.RUNNING)
        self.assertEqual(run.current_step, 0)
        entry = self.entry(run, 1)
        self.assertEqual(entry['status'], 'waiting')
        result = AIToolResult.objects.get()
        self.assertEqual(entry['output_ref'], {'ai_tool_result_id': str(result.id)})

        # Advance again while waiting: nothing happens.
        engine.advance(run.id)
        self.assertEqual(CALLS, [('wait', 1)])

        with self.captureOnCommitCallbacks(execute=True):
            engine.on_summary_finished(str(run.id), str(result.id), True)
        run = self.refresh(run)
        self.assertEqual(self.entry(run, 1)['status'], 'done')
        self.assertEqual(run.current_step, 1)
        # The resume goes through the queue, not inline.
        self.assertEqual(CALLS, [('wait', 1)])
        self.assertEqual(self.enqueued_ids(), [str(run.id)])

        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(CALLS, [('wait', 1), ('done', 2)])
        self.assertEqual(run.status, AutomationRun.Status.COMPLETED)

    def test_waiting_on_already_finished_result_continues(self):
        """The summary finished before the step was recorded as waiting (lost callback race)."""

        class FastWait(Action):
            key = 'stub_fastwait'

            def execute(self, run, step):
                result = AIToolResult.objects.create(
                    transcription=run.transcription, tool_type=AIToolResult.ToolType.SUMMARY,
                    llm_provider='ollama', result={'status': 'completed'}, automation_run=run)
                # The callback arrives while the step is still 'started': ignored.
                engine.on_summary_finished(str(run.id), str(result.id), True)
                return StepOutcome('waiting', {'ai_tool_result_id': str(result.id)})

        with patch.dict(REGISTRY, {'stub_fastwait': FastWait()}):
            run = self.start(self.make_automation(['fastwait', 'done']))
            engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.COMPLETED)
        self.assertEqual(CALLS, [('done', 2)])

    def test_started_step_is_not_reexecuted(self):
        run = self.start(self.make_automation(['done']))
        self.mark_started(run, timezone.now().isoformat())
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(CALLS, [])
        self.assertEqual(run.status, AutomationRun.Status.RUNNING)

    def test_outcome_dropped_when_run_finished_during_execute(self):
        class FinishingAction(Action):
            key = 'stub_finishing'

            def execute(self, run, step):
                engine.finish_run(AutomationRun.objects.get(pk=run.pk),
                                  AutomationRun.Status.FAILED, 'timed out')
                return StepOutcome('done')

        with patch.dict(REGISTRY, {'stub_finishing': FinishingAction()}):
            run = self.start(self.make_automation(['finishing', 'done']))
            engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 1)['status'], 'failed')
        self.assertEqual(CALLS, [])
        self.assertEqual(self.run_events().count(), 1)

    def test_advance_on_missing_run_is_quiet(self):
        engine.advance('00000000-0000-0000-0000-000000000000')

    def test_master_switch_off_mid_run_fails(self):
        run = self.start(self.make_automation(['wait', 'done']))
        engine.advance(run.id)
        engine.on_summary_finished(str(run.id), self.result_id(run, 1), True)
        self.site.automations_enabled = False
        self.site.save()
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 2)['status'], 'failed')
        self.assertEqual(CALLS, [('wait', 1)])

    def test_automation_disabled_mid_run_fails(self):
        automation = self.make_automation(['wait', 'done'])
        run = self.start(automation)
        engine.advance(run.id)
        engine.on_summary_finished(str(run.id), self.result_id(run, 1), True)
        automation.enabled = False
        automation.save()
        engine.advance(run.id)
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.FAILED)

    def test_owner_deactivated_mid_run_fails_run(self):
        run = self.start(self.make_automation(['wait', 'done']))
        engine.advance(run.id)
        engine.on_summary_finished(str(run.id), self.result_id(run, 1), True)
        self.user.is_active = False
        self.user.save()
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertTrue(self.entry(run, 2)['error'])
        self.assertEqual(CALLS, [('wait', 1)])

    def test_edit_during_wait_uses_snapshot(self):
        automation = self.make_automation(['wait', 'done'])
        run = self.start(automation)
        engine.advance(run.id)
        automation.steps.filter(order=2).update(action_type='stub_fail')
        AutomationStep.objects.create(automation=automation, order=3, action_type='stub_fail')
        engine.on_summary_finished(str(run.id), self.result_id(run, 1), True)
        engine.advance(run.id)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.COMPLETED)
        self.assertEqual(CALLS, [('wait', 1), ('done', 2)])


class CallbackTest(EngineBase):
    def setUp(self):
        super().setUp()
        self.run = self.start(self.make_automation(['wait', 'wait', 'done']))
        engine.advance(self.run.id)
        self.rid_a = self.result_id(self.run, 1)

    def test_summary_failure_fails_run_with_fixed_reason(self):
        AIToolResult.objects.filter(pk=self.rid_a).update(
            result={'status': 'failed', 'error': 'Boom secret provider error'})
        engine.on_summary_finished(str(self.run.id), self.rid_a, False)
        run = self.refresh(self.run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 1)['status'], 'failed')
        self.assertEqual(self.entry(run, 1)['error'], 'Summary generation failed')
        self.assertNotIn('Boom', json.dumps(run.step_results))
        event = self.run_events().get()
        self.assertEqual(event.details['failed_step'], 1)

    def test_duplicate_callback_is_noop(self):
        with self.captureOnCommitCallbacks(execute=True):
            engine.on_summary_finished(str(self.run.id), self.rid_a, True)
            engine.on_summary_finished(str(self.run.id), self.rid_a, True)
        run = self.refresh(self.run)
        self.assertEqual(run.current_step, 1)
        self.assertEqual(self.advance_run.apply_async.call_count, 1)

    def test_late_callback_from_first_summary_does_not_advance_second(self):
        engine.on_summary_finished(str(self.run.id), self.rid_a, True)
        engine.advance(self.run.id)
        rid_b = self.result_id(self.run, 2)
        self.advance_run.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            engine.on_summary_finished(str(self.run.id), self.rid_a, True)
            engine.on_summary_finished(str(self.run.id), self.rid_a, False)
        run = self.refresh(self.run)
        self.assertEqual(run.status, AutomationRun.Status.RUNNING)
        self.assertEqual(run.current_step, 1)
        self.assertEqual(self.entry(run, 2)['status'], 'waiting')
        self.assertEqual(self.entry(run, 2)['output_ref']['ai_tool_result_id'], rid_b)
        self.advance_run.apply_async.assert_not_called()

    def test_mismatched_result_id_is_noop(self):
        engine.on_summary_finished(str(self.run.id), '11111111-1111-1111-1111-111111111111', False)
        self.assertEqual(self.refresh(self.run).status, AutomationRun.Status.RUNNING)

    def test_callback_on_terminal_run_is_noop(self):
        self.assertTrue(engine.finish_run(self.run, AutomationRun.Status.FAILED, 'timed out'))
        with self.captureOnCommitCallbacks(execute=True):
            engine.on_summary_finished(str(self.run.id), self.rid_a, True)
        run = self.refresh(self.run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(run.current_step, 0)
        self.advance_run.apply_async.assert_not_called()
        self.assertEqual(self.run_events().count(), 1)

    def test_timeout_racing_callback_finishes_once(self):
        stale_1 = AutomationRun.objects.get(pk=self.run.pk)
        stale_2 = AutomationRun.objects.get(pk=self.run.pk)
        self.assertTrue(engine.finish_run(stale_1, AutomationRun.Status.FAILED, 'timed out'))
        engine.on_summary_finished(str(self.run.id), self.rid_a, False)
        self.assertFalse(engine.finish_run(stale_2, AutomationRun.Status.COMPLETED))
        self.assertEqual(self.refresh(self.run).status, AutomationRun.Status.FAILED)
        self.assertEqual(self.run_events().count(), 1)


class ChainTest(EngineBase):
    def test_chained_automation_runs_after_success_only(self):
        parent = self.make_automation(['done'], name='parent')
        child = self.chained(parent)
        self.chained(parent, enabled=False)
        run = self.start(parent)
        with self.captureOnCommitCallbacks(execute=True):
            engine.advance(run.id)
        child_run = AutomationRun.objects.get(automation=child)
        self.assertEqual(child_run.parent_run, run)
        self.assertEqual(child_run.depth, 1)
        self.assertEqual(child_run.source, 'recording')
        self.assertEqual(self.enqueued_ids(), [str(child_run.id)])
        self.assertEqual(AutomationRun.objects.count(), 2)

    def test_chained_automation_not_run_after_failure(self):
        parent = self.make_automation(['fail'], name='parent')
        child = self.chained(parent)
        run = self.start(parent)
        engine.advance(run.id)
        self.assertFalse(AutomationRun.objects.filter(automation=child).exists())

    def test_chained_conditions_are_checked(self):
        parent = self.make_automation(['done'], name='parent')
        child = self.chained(parent, condition_sources=['upload'])
        engine.advance(self.start(parent).id)
        self.assertFalse(AutomationRun.objects.filter(automation=child).exists())

    def test_chained_source_condition_uses_snapshot_after_media_deleted(self):
        parent = self.make_automation(['wait'], name='parent')
        child = self.chained(parent, condition_sources=['recording'])
        run = engine.evaluate_triggers(self.t)[0]
        engine.advance(run.id)
        self.media.delete()
        engine.on_summary_finished(str(run.id), self.result_id(run, 1), True)
        engine.advance(run.id)
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.COMPLETED)
        child_run = AutomationRun.objects.get(automation=child)
        self.assertEqual(child_run.source, 'recording')

    def test_chain_depth_limit(self):
        parent = self.make_automation(['done'], name='parent')
        child = self.chained(parent)
        parent_run = AutomationRun.objects.create(
            automation=parent, transcription=self.t, depth=Automation.MAX_DEPTH,
            status=AutomationRun.Status.COMPLETED)
        self.assertIsNone(engine.start_run(child, self.t, parent_run=parent_run))
        parent_run.depth = Automation.MAX_DEPTH - 1
        parent_run.save()
        self.assertEqual(engine.start_run(child, self.t, parent_run=parent_run).depth,
                         Automation.MAX_DEPTH)


class ReconcileTest(EngineBase):
    def age(self, run, **delta):
        AutomationRun.objects.filter(pk=run.pk).update(started_at=timezone.now() - timedelta(**delta))

    def waiting_run(self):
        run = self.start(self.make_automation(['wait', 'done']))
        engine.advance(run.id)
        return run, self.result_id(run, 1)

    def test_reconcile_missing_result_fails_run(self):
        run, rid = self.waiting_run()
        AIToolResult.objects.filter(pk=rid).delete()
        self.assertEqual(engine.reconcile_runs(), 1)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 1)['status'], 'failed')

    def test_reconcile_failed_result_fails_run(self):
        run, rid = self.waiting_run()
        AIToolResult.objects.filter(pk=rid).update(result={'status': 'failed'})
        self.assertEqual(engine.reconcile_runs(), 1)
        self.assertEqual(self.entry(self.refresh(run), 1)['error'], 'Summary generation failed')

    def test_reconcile_completed_result_advances_run(self):
        run, rid = self.waiting_run()
        AIToolResult.objects.filter(pk=rid).update(result={'status': 'completed'})
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(engine.reconcile_runs(), 1)
        run = self.refresh(run)
        self.assertEqual(run.current_step, 1)
        self.assertEqual(self.entry(run, 1)['status'], 'done')
        self.assertEqual(self.enqueued_ids(), [str(run.id)])

    def test_summary_failed_by_orphan_cleanup_ends_waiting_run(self):
        from core.tasks import cleanup_orphaned_summaries
        run, rid = self.waiting_run()
        AIToolResult.objects.filter(pk=rid).update(created_at=timezone.now() - timedelta(hours=7))
        cleanup_orphaned_summaries()
        self.assertEqual(engine.reconcile_runs(), 1)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 1)['error'], 'Summary generation failed')

    def test_reconcile_leaves_pending_summary_alone(self):
        run, _rid = self.waiting_run()
        self.age(run, minutes=30)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(engine.reconcile_runs(), 0)
        self.advance_run.apply_async.assert_not_called()

    def test_reconcile_requeues_unpublished_run(self):
        run = self.start(self.make_automation(['done']))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(engine.reconcile_runs(), 0)  # fresh run: left alone
        self.age(run, minutes=20)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(engine.reconcile_runs(), 1)
        self.assertEqual(self.enqueued_ids(), [str(run.id)])
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.RUNNING)

    def test_reconcile_interrupted_step_fails_without_reexecution(self):
        run = self.start(self.make_automation(['done']))
        old = (timezone.now() - timedelta(minutes=20)).isoformat()
        self.mark_started(run, old)
        self.age(run, minutes=20)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(engine.reconcile_runs(), 1)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 1)['error'], 'Step interrupted')
        self.assertEqual(CALLS, [])
        self.advance_run.apply_async.assert_not_called()

    def test_reconcile_recently_started_step_left_alone(self):
        run = self.start(self.make_automation(['done']))
        self.mark_started(run, timezone.now().isoformat())
        self.age(run, minutes=20)
        self.assertEqual(engine.reconcile_runs(), 0)
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.RUNNING)

    def test_reconcile_times_out_after_6h(self):
        run, _rid = self.waiting_run()
        self.age(run, hours=7)
        self.assertEqual(engine.reconcile_runs(), 1)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run, 1)['error'], 'Timed out')

    def test_reconcile_ignores_terminal_runs(self):
        run = self.start(self.make_automation(['done']))
        engine.advance(run.id)
        self.age(run, hours=7)
        self.assertEqual(engine.reconcile_runs(), 0)


class PublishAndAuditTest(EngineBase):
    def test_publish_failure_is_logged_not_raised(self):
        run = self.start(self.make_automation(['done']))
        self.advance_run.apply_async.side_effect = ConnectionError('broker down')
        with self.assertLogs('core.automations.engine', level='ERROR'):
            with self.captureOnCommitCallbacks(execute=True):
                engine.enqueue_advance(str(run.id))
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.RUNNING)

    def test_enqueue_happens_only_on_commit(self):
        run = self.start(self.make_automation(['done']))
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            engine.enqueue_advance(str(run.id))
        self.advance_run.apply_async.assert_not_called()
        self.assertEqual(len(callbacks), 1)
        callbacks[0]()
        self.assertEqual(self.enqueued_ids(), [str(run.id)])

    def test_audit_run_event_written_without_content(self):
        automation = self.make_automation(['done'], name='Weekly notes')
        run = self.start(automation)
        engine.advance(run.id)
        event = self.run_events().get()
        self.assertEqual(event.user, self.user)
        self.assertEqual(event.details, {
            'automation_id': str(automation.id),
            'automation_name': 'Weekly notes',
            'transcription_id': str(self.t.id),
            'run_id': str(run.id),
            'status': 'completed',
            'failed_step': None,
            'depth': 0,
            'transcript_incomplete': False,
        })
        self.assertNotIn('Secret', json.dumps(event.details))
        self.assertNotIn('Secret', json.dumps(self.refresh(run).step_results))


class IncompleteTranscriptTest(EngineBase):
    def make_partial(self):
        Transcription.objects.filter(pk=self.t.pk).update(
            is_chunked=True, total_chunks=4,
            failed_chunks=[{'index': 1, 'error': 'x'}, {'index': 3, 'error': 'y'}])
        self.t.refresh_from_db()

    def test_start_run_marks_chunked_transcription_with_failed_chunks(self):
        self.make_partial()
        run = self.refresh(self.start(self.make_automation(['done'])))
        self.assertTrue(run.transcript_incomplete)
        self.assertEqual(run.transcript_failed_chunks, 2)
        self.assertEqual(run.transcript_total_chunks, 4)

    def test_start_run_leaves_complete_transcription_unmarked(self):
        run = self.refresh(self.start(self.make_automation(['done'])))
        self.assertFalse(run.transcript_incomplete)
        self.assertIsNone(run.transcript_failed_chunks)
        self.assertIsNone(run.transcript_total_chunks)

    def test_start_run_chunked_without_failures_is_complete(self):
        Transcription.objects.filter(pk=self.t.pk).update(
            is_chunked=True, total_chunks=3, failed_chunks=[])
        self.t.refresh_from_db()
        run = self.refresh(self.start(self.make_automation(['done'])))
        self.assertFalse(run.transcript_incomplete)
        self.assertIsNone(run.transcript_failed_chunks)
        self.assertIsNone(run.transcript_total_chunks)

    def test_start_run_marks_nemo_transcription_with_empty_chunks(self):
        # Parakeet/Canary record chunks without output without is_chunked.
        Transcription.objects.filter(pk=self.t.pk).update(
            is_chunked=False, total_chunks=3,
            failed_chunks=[{'index': 1, 'start': 600, 'end': 1210,
                            'error': 'x', 'retryable': False}])
        self.t.refresh_from_db()
        run = self.refresh(self.start(self.make_automation(['done'])))
        self.assertTrue(run.transcript_incomplete)
        self.assertEqual(run.transcript_failed_chunks, 1)
        self.assertEqual(run.transcript_total_chunks, 3)

    def test_chained_run_inherits_from_parent(self):
        self.make_partial()
        parent = self.make_automation(['done'], name='parent')
        child = self.chained(parent)
        run = self.start(parent)
        # A later successful retry clears the failed chunks; the chain still
        # ran on the text the parent used.
        Transcription.objects.filter(pk=self.t.pk).update(failed_chunks=[])
        engine.advance(run.id)
        child_run = AutomationRun.objects.get(automation=child)
        self.assertTrue(child_run.transcript_incomplete)
        self.assertEqual(child_run.transcript_failed_chunks, 2)
        self.assertEqual(child_run.transcript_total_chunks, 4)

    def test_audit_event_records_flag(self):
        self.make_partial()
        engine.advance(self.start(self.make_automation(['done'])).id)
        self.assertIs(self.run_events().get().details['transcript_incomplete'], True)


class RecordStepDataTest(EngineBase):
    def test_merges_into_existing_entry(self):
        run = self.start(self.make_automation(['wait']))
        engine.advance(run.id)
        engine.record_step_data(str(run.id), 1, attempt_id='abc')
        entry = self.entry(self.refresh(run), 1)
        self.assertEqual(entry['attempt_id'], 'abc')
        self.assertEqual(entry['status'], 'waiting')

    def test_creates_missing_entry(self):
        run = self.start(self.make_automation(['done']))
        engine.record_step_data(str(run.id), 1, attempt_id='xyz')
        entry = self.entry(self.refresh(run), 1)
        self.assertEqual(entry['attempt_id'], 'xyz')
        self.assertEqual(entry['action_type'], 'stub_done')


class RecordStepDataReturnTest(EngineBase):
    def test_returns_true_when_stored_and_false_for_missing_run(self):
        import uuid
        run = self.start(self.make_automation(['done']))
        self.assertTrue(engine.record_step_data(str(run.id), 1, attempt_id='a'))
        self.assertFalse(engine.record_step_data(str(uuid.uuid4()), 1, attempt_id='a'))
        with self.assertRaises(ValueError):
            engine.record_step_data(str(run.id), 1, status='done')


class PurgeTest(EngineBase):
    def test_purge_old_runs(self):
        old = self.start(self.make_automation(['done'], name='old'))
        engine.advance(old.id)
        recent = self.start(self.make_automation(['done'], name='recent'))
        engine.advance(recent.id)
        running = self.start(self.make_automation(['done'], name='running'))
        AutomationRun.objects.filter(pk__in=[old.pk, running.pk]).update(
            finished_at=timezone.now() - timedelta(days=40))
        self.assertEqual(engine.purge_old_runs(None), 0)
        self.assertEqual(AutomationRun.objects.count(), 3)
        self.assertEqual(engine.purge_old_runs(30), 1)
        self.assertEqual(set(AutomationRun.objects.values_list('pk', flat=True)),
                         {recent.pk, running.pk})


class SourceTest(EngineBase):
    def test_stale_media_reference_uses_empty_source(self):
        automation = self.make_automation(['done'])
        MediaFile.objects.filter(pk=self.media.pk).delete()  # self.t still holds media_file_id
        run = engine.start_run(automation, Transcription.objects.get(pk=self.t.pk))
        self.assertEqual(run.source, '')
        stale = Transcription(pk=self.t.pk, owner=self.user, media_file_id=self.media.pk,
                              status=Transcription.Status.COMPLETED)
        self.assertEqual(engine._source_of(stale), '')


class OwnerLanguageTest(EngineBase):
    """Run-history reasons are stored in the owner's language, not the server default."""

    def set_language(self, lang):
        self.user.profile.language = lang
        self.user.profile.save()

    def test_precheck_reason_in_owner_language(self):
        self.set_language('cs')
        automation = self.make_automation(['done'])
        run = self.start(automation)
        Automation.objects.filter(pk=automation.pk).update(enabled=False)
        engine.advance(run.id)
        self.assertEqual(self.entry(self.refresh(run), 1)['error'], 'Automatizace je vypnut\u00e1')

    def test_precheck_reason_default_language_without_preference(self):
        self.set_language('')
        automation = self.make_automation(['done'])
        run = self.start(automation)
        Automation.objects.filter(pk=automation.pk).update(enabled=False)
        engine.advance(run.id)
        self.assertEqual(self.entry(self.refresh(run), 1)['error'], 'The automation is disabled')

    def test_callback_reason_in_owner_language(self):
        self.set_language('cs')
        run = self.start(self.make_automation(['wait', 'done']))
        engine.advance(run.id)
        engine.on_summary_finished(str(run.id), self.result_id(run, 1), False)
        self.assertEqual(self.entry(self.refresh(run), 1)['error'],
                         'Generov\u00e1n\u00ed sumarizace selhalo')

    def test_reconcile_reason_in_owner_language(self):
        self.set_language('cs')
        run = self.start(self.make_automation(['done']))
        AutomationRun.objects.filter(pk=run.pk).update(
            started_at=timezone.now() - timedelta(hours=7))
        engine.reconcile_runs()
        self.assertEqual(self.entry(self.refresh(run), 1)['error'],
                         'Vypr\u0161el \u010dasov\u00fd limit')

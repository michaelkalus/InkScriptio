"""Automation wiring: trigger hooks in the transcription tasks, summary callback, schedules."""
import uuid
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase

from core.automations import engine
from core.models import (
    AIToolResult, Automation, AutomationRun, AutomationStep, LiveSession, MediaFile,
    SiteSettings, SummaryTemplate, Tag, Transcription,
)
from core.summary_service import SummaryNotAllowed
from core import tasks


class WiringBase(TestCase):
    def setUp(self):
        self.site = SiteSettings.get()
        self.site.automations_enabled = True
        self.site.save()
        self.user = User.objects.create_user('wire', 'wire@example.com', 'pw')

    def make_transcription(self, source='upload', **kwargs):
        media = MediaFile.objects.create(
            owner=self.user, file='wire.mp3', original_filename='wire.mp3',
            mime_type='audio/mpeg', file_size=10, duration_seconds=5, source=source)
        defaults = dict(owner=self.user, media_file=media, whisper_model='large-v3')
        defaults.update(kwargs)
        return Transcription.objects.create(**defaults)

    def run_batch(self, transcription):
        """Drive the real transcription logic with the Whisper model faked."""
        segment = MagicMock(start=0.0, end=1.0, text='hello')
        model = MagicMock()
        model.transcribe.return_value = ([segment], MagicMock())
        task_self = MagicMock()
        task_self.request.id = 'task-1'
        with patch('core.utils.is_whisper_model_available', return_value=True), \
                patch('core.tasks.get_whisper_model', return_value=model), \
                patch('core.tasks.get_audio_duration', return_value=5.0):
            tasks.transcribe_audio_logic(task_self, str(transcription.id))


class BatchHookTest(WiringBase):
    @patch('core.automations.engine.evaluate_triggers')
    def test_batch_completion_fires_trigger(self, evaluate):
        t = self.make_transcription()
        self.run_batch(t)
        t.refresh_from_db()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_called_once()
        self.assertEqual(evaluate.call_args.args[0].pk, t.pk)

    @patch('core.automations.engine.evaluate_triggers')
    def test_record_only_recording_fires_trigger(self, evaluate):
        t = self.make_transcription(source='recording', is_live=True)
        self.run_batch(t)
        evaluate.assert_called_once()

    @patch('core.automations.engine.evaluate_triggers')
    def test_failed_transcription_does_not_fire(self, evaluate):
        t = self.make_transcription()
        with patch('core.utils.is_whisper_model_available', return_value=True), \
                patch('core.tasks.get_whisper_model', side_effect=RuntimeError('boom')), \
                patch('core.tasks.get_audio_duration', return_value=5.0):
            task_self = MagicMock()
            task_self.request.id = 'task-1'
            tasks.transcribe_audio_logic(task_self, str(t.id))
        t.refresh_from_db()
        self.assertEqual(t.status, Transcription.Status.FAILED)
        evaluate.assert_not_called()

    def test_trigger_evaluated_before_media_deleted(self):
        t = self.make_transcription(delete_file_after_transcription=True)
        media_id = t.media_file_id
        seen = {}

        def fake_evaluate(transcription):
            seen['media_exists'] = MediaFile.objects.filter(pk=media_id).exists()
            seen['source'] = engine._source_of(transcription)
            return []

        with patch('core.automations.engine.evaluate_triggers', side_effect=fake_evaluate):
            self.run_batch(t)
        self.assertTrue(seen['media_exists'])
        self.assertEqual(seen['source'], 'upload')
        self.assertFalse(MediaFile.objects.filter(pk=media_id).exists())

    def test_source_condition_matches_before_deletion(self):
        tag_free = Automation.objects.create(
            owner=self.user, name='src', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED,
            enabled=True, condition_tag_required=False, condition_sources=['upload'])
        template = SummaryTemplate.objects.create(name='t', prompt='p', is_global=True)
        AutomationStep.objects.create(
            automation=tag_free, order=1, action_type='create_summary', summary_template=template)
        t = self.make_transcription(delete_file_after_transcription=True)
        with patch('core.tasks.advance_run', create=True):
            self.run_batch(t)
        self.assertEqual(AutomationRun.objects.filter(automation=tag_free, transcription=t).count(), 1)

    def test_trigger_error_leaves_transcription_completed_and_notification_sent(self):
        t = self.make_transcription()
        with patch('core.automations.engine.evaluate_triggers', side_effect=RuntimeError('boom')), \
                patch('core.tasks._send_transcription_notification') as notify:
            self.run_batch(t)
        t.refresh_from_db()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        notify.assert_called_once_with(t, 'transcription_completed')

    def test_trigger_runs_after_notification(self):
        t = self.make_transcription()
        order = []
        with patch('core.automations.engine.evaluate_triggers',
                   side_effect=lambda tr: order.append('trigger')), \
                patch('core.tasks._send_transcription_notification',
                      side_effect=lambda *a, **k: order.append('notify')):
            self.run_batch(t)
        self.assertEqual(order, ['notify', 'trigger'])


class ChunkRetryHookTest(WiringBase):
    @patch('core.automations.engine.evaluate_triggers')
    def test_retry_single_chunk_completion_fires_trigger(self, evaluate):
        t = self.make_transcription(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=2,
            failed_chunks=[{'index': 0, 'error': 'x'}], chunk_results=[])
        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.split_audio', return_value=[{'index': 0}, {'index': 1}]), \
                patch('core.tasks.process_chunk_with_retry', return_value=True), \
                patch('core.utils.merge_chunk_results', return_value=('text', [])):
            tasks.retry_single_chunk(str(t.id), 0)
        t.refresh_from_db()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_called_once()

    @patch('core.automations.engine.evaluate_triggers')
    def test_retry_with_remaining_failed_chunks_does_not_fire(self, evaluate):
        t = self.make_transcription(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=2,
            failed_chunks=[{'index': 0, 'error': 'x'}, {'index': 1, 'error': 'x'}])
        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.split_audio', return_value=[{'index': 0}, {'index': 1}]), \
                patch('core.tasks.process_chunk_with_retry', return_value=True), \
                patch('core.utils.merge_chunk_results', return_value=('text', [])):
            tasks.retry_single_chunk(str(t.id), 0)
        evaluate.assert_not_called()


class LiveHookTest(WiringBase):
    def make_live(self):
        return self.make_transcription(
            source='recording', is_live=True, status=Transcription.Status.COMPLETED,
            diarization_pending=True, text='Hello.',
            segments=[{'text': 'Hello.', 'start': 0.0, 'end': 1.0}])

    @patch('core.automations.engine.evaluate_triggers')
    def test_streaming_recording_fires_after_diarization(self, evaluate):
        t = self.make_live()
        df = MagicMock()
        df.__len__.return_value = 1
        df.__getitem__.return_value.nunique.return_value = 1
        with patch('core.tasks.run_diarization_only', return_value=df), \
                patch('core.tasks.assign_speakers_to_segments', side_effect=lambda s, d: s):
            tasks.post_process_live_recording(str(t.id))
        t.refresh_from_db()
        self.assertFalse(t.diarization_pending)
        evaluate.assert_called_once()

    @patch('core.automations.engine.evaluate_triggers')
    def test_streaming_recording_fires_after_diarization_even_when_it_fails(self, evaluate):
        t = self.make_live()
        with patch('core.tasks.run_diarization_only', side_effect=RuntimeError('gpu')):
            tasks.post_process_live_recording(str(t.id))
        t.refresh_from_db()
        self.assertFalse(t.diarization_pending)
        evaluate.assert_called_once()

    @patch('core.automations.engine.evaluate_triggers')
    def test_streaming_recording_without_media_fires(self, evaluate):
        t = self.make_live()
        t.media_file = None
        t.save()
        tasks.post_process_live_recording(str(t.id))
        evaluate.assert_called_once()

    @patch('core.automations.engine.evaluate_triggers')
    def test_missing_transcription_does_not_fire(self, evaluate):
        tasks.post_process_live_recording(str(uuid.uuid4()))
        evaluate.assert_not_called()


class SummaryBase(WiringBase):
    def setUp(self):
        super().setUp()
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='Some text.')
        self.template = SummaryTemplate.objects.create(name='tpl', prompt='p', is_global=True)
        self.run_id = str(uuid.uuid4())

    def queued_result(self, status='queued'):
        return AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama', result={'status': status})

    def call(self, result_id):
        return tasks.generate_summary_task(
            str(self.t.id), str(self.template.id), 'ollama', result_id=result_id,
            automation_run_id=self.run_id)


class SummaryCallbackTest(SummaryBase):
    @patch('core.automations.engine.on_summary_finished')
    @patch('core.ollama_utils.generate_summary_with_ollama')
    def test_success(self, ollama, callback):
        ollama.return_value = {'text': 'S', 'model': 'm', 'tokens': 1, 'generation_time': 0.1}
        result = self.queued_result()
        seen = {}
        callback.side_effect = lambda *a: seen.update(
            status=AIToolResult.objects.get(pk=result.pk).result['status'])
        self.call(str(result.id))
        callback.assert_called_once_with(self.run_id, str(result.id), True)
        self.assertEqual(seen['status'], 'completed')

    @patch('core.automations.engine.on_summary_finished')
    @patch('core.ollama_utils.generate_summary_with_ollama', side_effect=RuntimeError('llm down'))
    def test_failure_calls_back_and_raises(self, ollama, callback):
        result = self.queued_result()
        seen = {}
        callback.side_effect = lambda *a: seen.update(
            status=AIToolResult.objects.get(pk=result.pk).result['status'])
        with self.assertRaises(RuntimeError):
            self.call(str(result.id))
        callback.assert_called_once_with(self.run_id, str(result.id), False)
        self.assertEqual(seen['status'], 'failed')

    @patch('core.automations.engine.on_summary_finished', side_effect=ValueError('cb broke'))
    @patch('core.ollama_utils.generate_summary_with_ollama', side_effect=RuntimeError('llm down'))
    def test_callback_error_does_not_mask_task_exception(self, ollama, callback):
        result = self.queued_result()
        with self.assertRaises(RuntimeError):
            self.call(str(result.id))

    @patch('core.automations.engine.on_summary_finished', side_effect=ValueError('cb broke'))
    @patch('core.ollama_utils.generate_summary_with_ollama')
    def test_callback_error_does_not_fail_successful_task(self, ollama, callback):
        ollama.return_value = {'text': 'S', 'model': 'm', 'tokens': 1, 'generation_time': 0.1}
        result = self.queued_result()
        self.assertTrue(self.call(str(result.id))['success'])

    @patch('core.automations.engine.on_summary_finished')
    def test_missing_result(self, callback):
        missing = str(uuid.uuid4())
        self.call(missing)
        callback.assert_called_once_with(self.run_id, missing, False)

    @patch('core.automations.engine.on_summary_finished')
    def test_already_claimed_in_progress_does_not_call_back(self, callback):
        result = self.queued_result('processing')
        out = self.call(str(result.id))
        self.assertEqual(out['error'], 'AIToolResult already claimed')
        callback.assert_not_called()

    @patch('core.automations.engine.on_summary_finished')
    def test_already_claimed_terminal_calls_back_matching_status(self, callback):
        done = self.queued_result('completed')
        self.call(str(done.id))
        callback.assert_called_with(self.run_id, str(done.id), True)
        callback.reset_mock()
        failed = self.queued_result('failed')
        self.call(str(failed.id))
        callback.assert_called_with(self.run_id, str(failed.id), False)

    @patch('core.automations.engine.on_summary_finished')
    @patch('core.summary_service.check_summary_policy',
           side_effect=SummaryNotAllowed('nope', 'denied', 403))
    def test_policy_denied(self, policy, callback):
        result = self.queued_result()
        seen = {}
        callback.side_effect = lambda *a: seen.update(
            status=AIToolResult.objects.get(pk=result.pk).result['status'])
        out = self.call(str(result.id))
        self.assertFalse(out['success'])
        callback.assert_called_once_with(self.run_id, str(result.id), False)
        self.assertEqual(seen['status'], 'failed')

    @patch('core.automations.engine.on_summary_finished')
    @patch('core.ollama_utils.generate_summary_with_ollama')
    def test_no_callback_without_automation_run(self, ollama, callback):
        ollama.return_value = {'text': 'S', 'model': 'm', 'tokens': 1, 'generation_time': 0.1}
        result = self.queued_result()
        tasks.generate_summary_task(
            str(self.t.id), str(self.template.id), 'ollama', result_id=str(result.id))
        callback.assert_not_called()


class ProcessingStartedAtTest(SummaryBase):
    @patch('core.ollama_utils.generate_summary_with_ollama')
    def test_claim_stores_processing_start_and_keeps_it(self, ollama):
        from django.utils.dateparse import parse_datetime
        seen = {}

        def fake(**kwargs):
            seen.update(AIToolResult.objects.get(pk=result.pk).result)
            return {'text': 'S', 'model': 'm', 'tokens': 1, 'generation_time': 0.1}

        ollama.side_effect = fake
        result = self.queued_result()
        tasks.generate_summary_task(
            str(self.t.id), str(self.template.id), 'ollama', result_id=str(result.id))
        self.assertEqual(seen['status'], 'processing')
        self.assertIn('model', seen)
        self.assertIsNotNone(parse_datetime(seen['processing_started_at']))

    def test_claim_writes_processing_start(self):
        from django.utils.dateparse import parse_datetime
        result = self.queued_result()
        seen = {}

        def policy(*args, **kwargs):
            seen.update(AIToolResult.objects.get(pk=result.pk).result)
            raise SummaryNotAllowed('nope', 'denied', 403)

        with patch('core.summary_service.check_summary_policy', side_effect=policy):
            self.call(str(result.id))
        self.assertEqual(seen['status'], 'processing')
        self.assertIsNotNone(parse_datetime(seen['processing_started_at']))


class UnclaimedFailureTest(SummaryBase):
    def status_of(self, result):
        return AIToolResult.objects.get(pk=result.pk).result

    @patch('core.automations.engine.on_summary_finished')
    def test_empty_text_fails_row_and_calls_back(self, callback):
        self.t.text = ''
        self.t.save()
        result = self.queued_result()
        with self.assertRaises(ValueError):
            self.call(str(result.id))
        self.assertEqual(self.status_of(result)['status'], 'failed')
        callback.assert_called_once_with(self.run_id, str(result.id), False)

    @patch('core.automations.engine.on_summary_finished')
    def test_template_deleted_fails_row_and_calls_back(self, callback):
        result = self.queued_result()
        tid = str(self.template.id)
        self.template.delete()
        with self.assertRaises(SummaryTemplate.DoesNotExist):
            tasks.generate_summary_task(
                str(self.t.id), tid, 'ollama', result_id=str(result.id),
                automation_run_id=self.run_id)
        self.assertEqual(self.status_of(result)['status'], 'failed')
        callback.assert_called_once_with(self.run_id, str(result.id), False)

    @patch('core.automations.engine.on_summary_finished')
    def test_manual_summary_row_failed_without_callback(self, callback):
        self.t.text = ''
        self.t.save()
        result = self.queued_result()
        with self.assertRaises(ValueError):
            tasks.generate_summary_task(
                str(self.t.id), str(self.template.id), 'ollama', result_id=str(result.id))
        self.assertEqual(self.status_of(result)['status'], 'failed')
        callback.assert_not_called()

    @patch('core.automations.engine.on_summary_finished')
    def test_does_not_overwrite_processing_row(self, callback):
        result = self.queued_result('processing')
        self.t.text = ''
        self.t.save()
        with self.assertRaises(ValueError):
            self.call(str(result.id))
        self.assertEqual(self.status_of(result)['status'], 'processing')
        callback.assert_not_called()

    @patch('core.automations.engine.on_summary_finished')
    def test_completed_row_gets_success_callback_not_overwritten(self, callback):
        result = self.queued_result('completed')
        self.t.text = ''
        self.t.save()
        with self.assertRaises(ValueError):
            self.call(str(result.id))
        self.assertEqual(self.status_of(result)['status'], 'completed')
        callback.assert_called_once_with(self.run_id, str(result.id), True)

    @patch('core.automations.engine.on_summary_finished')
    def test_db_error_does_not_replace_original_exception(self, callback):
        result = self.queued_result()
        self.t.text = ''
        self.t.save()
        with patch('core.models.AIToolResult.objects') as manager:
            manager.filter.side_effect = [MagicMock(update=MagicMock(side_effect=RuntimeError('db')))]
            with self.assertRaises(ValueError):
                self.call(str(result.id))


class SummaryTaskOwnerLanguageTest(SummaryBase):
    """Reasons written by the summary task are in the transcription owner's language."""

    def set_language(self, lang):
        self.user.profile.language = lang
        self.user.profile.save()

    @patch('core.automations.engine.on_summary_finished')
    def test_unclaimed_failure_reason_in_owner_language(self, callback):
        self.set_language('cs')
        self.t.text = ''
        self.t.save()
        result = self.queued_result()
        with self.assertRaises(ValueError):
            self.call(str(result.id))
        self.assertEqual(AIToolResult.objects.get(pk=result.pk).result['error'],
                         'Sumarizaci se nepoda\u0159ilo spustit')

    @patch('core.automations.engine.on_summary_finished')
    def test_unclaimed_failure_reason_default_language(self, callback):
        self.set_language('')
        self.t.text = ''
        self.t.save()
        result = self.queued_result()
        with self.assertRaises(ValueError):
            self.call(str(result.id))
        self.assertEqual(AIToolResult.objects.get(pk=result.pk).result['error'],
                         'The summary could not be started')

    @patch('core.automations.engine.on_summary_finished')
    def test_policy_denial_message_in_owner_language(self, callback):
        self.set_language('cs')
        other = User.objects.create_user('other-owner', 'o@example.com', 'pw')
        self.template.is_global = False
        self.template.owner = other
        self.template.save()
        result = self.queued_result()
        self.call(str(result.id))
        self.assertEqual(AIToolResult.objects.get(pk=result.pk).result['error'],
                         'K t\u00e9to \u0161ablon\u011b nem\u00e1te p\u0159\u00edstup')


class EmptyTextEndToEndTest(WiringBase):
    def test_empty_text_run_fails_promptly(self):
        template = SummaryTemplate.objects.create(name='tpl', prompt='p', is_global=True)
        automation = Automation.objects.create(
            owner=self.user, name='e', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED,
            enabled=True, condition_tag_required=False)
        AutomationStep.objects.create(
            automation=automation, order=1, action_type='create_summary',
            summary_template=template, config={'mode': 'local'})
        t = self.make_transcription(status=Transcription.Status.COMPLETED, text='   ')
        with patch('core.tasks.advance_run', create=True) as adv, \
                self.captureOnCommitCallbacks(execute=False):
            engine.evaluate_triggers(t)
        run = AutomationRun.objects.get(automation=automation, transcription=t)
        engine.advance(run.id)
        run.refresh_from_db()
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertIn('no text', run.step_results[0]['error'])
        self.assertFalse(AIToolResult.objects.filter(transcription=t).exists())


class EndToEndTest(WiringBase):
    def test_end_to_end_tag_to_summary(self):
        from inkscriptio.celery import app as celery_app
        celery_app.conf.task_always_eager = True
        self.addCleanup(setattr, celery_app.conf, 'task_always_eager', False)

        tag = Tag.objects.create(name='auto', owner=self.user)
        template = SummaryTemplate.objects.create(name='tpl', prompt='p', is_global=True)
        automation = Automation.objects.create(
            owner=self.user, name='e2e', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED,
            enabled=True, condition_tag_required=True)
        automation.condition_tags.add(tag)
        AutomationStep.objects.create(
            automation=automation, order=1, action_type='create_summary',
            summary_template=template, config={'mode': 'local'})

        t = self.make_transcription()
        t.tags.add(tag)

        with patch('core.summary_service.check_ollama_available', return_value=True), \
                patch('core.summary_service.check_celery_worker_available', return_value=True), \
                patch('core.ollama_utils.generate_summary_with_ollama') as ollama, \
                self.captureOnCommitCallbacks(execute=True):
            ollama.return_value = {'text': 'Done', 'model': 'm', 'tokens': 3, 'generation_time': 0.2}
            self.run_batch(t)

        run = AutomationRun.objects.get(automation=automation, transcription=t)
        self.assertEqual(run.status, AutomationRun.Status.COMPLETED)
        result = AIToolResult.objects.get(transcription=t)
        self.assertEqual(result.result['status'], 'completed')
        self.assertEqual(result.automation_run_id, run.id)


class ScheduleAndRoutingTest(TestCase):
    def test_reconcile_task_registered_in_beat(self):
        from celery.schedules import crontab
        from inkscriptio.celery import app
        entry = app.conf.beat_schedule['reconcile-automation-runs']
        self.assertEqual(entry['task'], 'core.tasks.reconcile_automation_runs')
        self.assertEqual(entry['schedule'], crontab(minute='*/15'))
        self.assertIn(entry['task'], app.tasks)

    def test_tasks_routed_to_celery_queue(self):
        from django.conf import settings
        for name in ('core.tasks.advance_run', 'core.tasks.reconcile_automation_runs'):
            self.assertEqual(settings.CELERY_TASK_ROUTES[name], {'queue': 'celery'})

    def test_advance_run_delegates_without_wrapping(self):
        with patch('core.automations.engine.advance') as advance:
            tasks.advance_run('abc')
        advance.assert_called_once_with('abc')

    def test_reconcile_task_delegates(self):
        with patch('core.automations.engine.reconcile_runs', return_value=2) as reconcile:
            tasks.reconcile_automation_runs()
        reconcile.assert_called_once_with()

    def test_enqueue_advance_uses_celery_queue(self):
        with patch('core.tasks.advance_run') as advance, \
                self.captureOnCommitCallbacks(execute=True):
            engine.enqueue_advance('r1')
        advance.apply_async.assert_called_once_with(args=['r1'], queue='celery')

    def test_cleanup_audit_logs_purges_old_runs(self):
        site = SiteSettings.get()
        site.audit_retention_days = 30
        site.save()
        with patch('core.automations.engine.purge_old_runs', return_value=0) as purge:
            tasks.cleanup_audit_logs()
        purge.assert_called_once_with(30)


class EngineHardeningTest(WiringBase):
    def test_lock_query_locks_only_the_run_row(self):
        with patch('core.automations.engine.AutomationRun.objects') as manager:
            engine._lock('x')
        manager.select_for_update.assert_called_once_with(of=('self',))

    def test_record_step_data_rejects_status(self):
        with self.assertRaises(ValueError):
            engine.record_step_data('x', 1, status='done')

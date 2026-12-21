"""Single-chunk retry (WhisperX): chunk order, publication and the failed marker."""
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.urls import reverse
from django.utils import timezone

from core import tasks
from core.models import MediaFile, SiteSettings, Transcription, TranscriptionLog
from core.tests.test_automation_wiring import WiringBase
from core.utils import chunk_result_entry, merge_chunk_results


def seg(start, end, text):
    return {'start': start, 'end': end, 'text': text}


def entry(index, start, *segments):
    return chunk_result_entry(index, start, list(segments), start + 605)


class MergeOrderTest(WiringBase):
    def test_recovered_middle_chunk_stored_last_is_kept(self):
        results = [entry(0, 0, seg(0, 590, 'a')), entry(2, 1200, seg(1200, 1790, 'c')),
                   entry(1, 600, seg(600, 1190, 'b'))]
        text, segments = merge_chunk_results(results, 5)
        self.assertEqual(text, 'a b c')
        self.assertEqual([s['text'] for s in segments], ['a', 'b', 'c'])

    def test_order_follows_the_chunk_index_not_the_first_segment(self):
        # The first chunk's only segment lies in the overlap, later than the
        # first segment of the next chunk: it must still be merged first.
        results = [entry(0, 0, seg(604, 605, 'tail')),
                   entry(1, 600, seg(601, 602, 'head'), seg(605, 612, 'next'))]
        text, segments = merge_chunk_results(results, 5)
        # Same result as merging the chunks in processing order always gave.
        self.assertEqual(text, 'tail next')
        self.assertEqual([s['start'] for s in segments], [604, 605])
        self.assertEqual(merge_chunk_results(list(reversed(results)), 5)[0], text)

    def test_order_does_not_depend_on_stored_offsets(self):
        results = [{'index': 1, 'segments': [seg(600, 1190, 'b')]}, {'index': 0, 'segments': [seg(0, 590, 'a')]}]
        self.assertEqual(merge_chunk_results(results, 5)[0], 'a b')

    def test_recovered_chunk_replaces_cut_off_copies_on_both_sides(self):
        results = [entry(0, 0, seg(0, 590, 'a'), seg(602, 605, 'cut-left')),
                   entry(2, 1200, seg(1202.1, 1212, 'right'), seg(1220, 1790, 'c')),
                   entry(1, 600, seg(602.1, 612, 'left'), seg(620, 1190, 'b'), seg(1202, 1205, 'cut-right'))]
        text, _ = merge_chunk_results(results, 5)
        self.assertEqual(text, 'a left b right c')

    def test_bare_lists_keep_their_stored_order(self):
        first = [seg(604, 605, 'tail')]
        second = [seg(601, 602, 'head'), seg(605, 612, 'next')]
        self.assertEqual(merge_chunk_results([first, second], 5)[0], 'tail next')

    def test_list_with_a_bare_item_is_merged_in_stored_order(self):
        # Stored order is later-chunk first; sorting would give 'b c'.
        results = [[seg(1200, 1790, 'c')], entry(1, 600, seg(600, 1190, 'b'))]
        self.assertEqual(merge_chunk_results(results, 5)[0], 'c')

    def test_entries_without_a_usable_index_are_merged_in_stored_order(self):
        for bad in (None, '0', True, -1, 1.0):
            results = [entry(1, 600, seg(1200, 1790, 'c')),
                       {'index': bad, 'start': 0, 'segments': [seg(600, 1190, 'b')]}]
            self.assertEqual(merge_chunk_results(results, 5)[0], 'c', bad)

    def test_later_entry_of_the_same_chunk_wins(self):
        results = [entry(0, 0, seg(0, 590, 'old')), entry(0, 0, seg(0, 590, 'new'))]
        self.assertEqual(merge_chunk_results(results, 5)[0], 'new')

    def test_empty_chunks_are_ignored(self):
        results = [entry(2, 1200, seg(1200, 1790, 'c')), entry(1, 600), entry(0, 0, seg(0, 590, 'a'))]
        self.assertEqual(merge_chunk_results(results, 5)[0], 'a c')


class EligibilityTest(WiringBase):
    def test_only_indexed_results_support_the_retry(self):
        t = self.make_transcription(whisper_model=Transcription.WhisperModel.WHISPERX)
        for results, expected in (
                ([], True),
                ([entry(0, 0), entry(1, 600)], True),
                ([[seg(0, 5, 'a')]], False),
                ([entry(0, 0), {'index': '1', 'segments': []}], False),
                ([{'index': True, 'segments': []}], False),
                ([{'index': -1, 'segments': []}], False),
                ([{'segments': []}], False)):
            t.chunk_results = results
            self.assertIs(t.supports_chunk_retry, expected, results)

    def test_retry_range(self):
        cases = (({}, None), ({'start': 0, 'end': 605}, (0, 605)), ({'start': 600.5, 'end': 1205}, (600.5, 1205)),
                 ({'start': -1, 'end': 5}, False), ({'start': 5, 'end': 5}, False), ({'start': True, 'end': 5}, False),
                 ({'start': '1', 'end': '5'}, False), ({'start': 1}, False), ({'end': 5}, False),
                 ({'start': float('nan'), 'end': 5}, False), ({'start': 0, 'end': float('inf')}, False),
                 ({'start': 0, 'end': 10 ** 400}, False))
        for data, expected in cases:
            self.assertEqual(tasks._chunk_retry_range(data), expected, data)


class FreshRunResetTest(WiringBase):
    """A chunked run started again on the same row must not inherit the earlier run's state."""

    stale = dict(is_chunked=True, total_chunks=9, completed_chunks=7,
                 chunk_results=[[seg(0, 5, 'old')]],
                 failed_chunks=[{'index': 4, 'start': 2400, 'end': 3005, 'error': 'old'}])

    def check(self, function, helper):
        t = self.make_transcription(**self.stale)
        seen = []

        def chunk_ok(transcription, chunk_info, chunk_index, *args, **kwargs):
            row = Transcription.objects.get(pk=transcription.pk)
            seen.append((list(row.failed_chunks), row.completed_chunks, len(row.chunk_results)))
            tasks._store_chunk_result(transcription, chunk_index, chunk_info[1],
                                      [seg(chunk_info[1] + 1, chunk_info[1] + 5, f'c{chunk_index}')], chunk_info[2])
            return True

        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.get_audio_duration', return_value=1300.0), \
                patch('core.utils.split_audio', return_value=[('p0', 0, 605), ('p1', 600, 1300)]), \
                patch('core.tasks.run_diarization_only', return_value=[]), \
                patch(helper, side_effect=chunk_ok):
            text, _ = function(t, 'audio.wav')
        t.refresh_from_db()
        self.assertEqual(seen[0], ([], 0, 0))
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.total_chunks, 2)
        self.assertEqual(text, 'c0 c1')

    def test_whisperx_chunked_run_starts_clean(self):
        self.check(tasks.transcribe_whisperx_chunked, 'core.tasks.process_chunk_with_retry')

    def test_qwen3_chunked_run_starts_clean(self):
        self.check(tasks.transcribe_qwen3_chunked, 'core.tasks.process_qwen3_chunk_with_retry')


class StoreChunkResultTest(WiringBase):
    def test_result_of_the_same_chunk_is_replaced(self):
        t = self.make_transcription(chunk_results=[[seg(0, 5, 'old-format')]])
        tasks._store_chunk_result(t, 1, 600, [seg(600, 605, 'first')], 1205)
        tasks._store_chunk_result(t, 1, 600, [seg(600, 605, 'second')], 1205)
        t.refresh_from_db()
        self.assertEqual(len(t.chunk_results), 2)
        self.assertEqual(t.chunk_results[1],
                         {'index': 1, 'start': 600, 'end': 1205, 'segments': [seg(600, 605, 'second')]})

    def test_item_with_a_malformed_index_is_not_replaced(self):
        t = self.make_transcription(chunk_results=[{'index': True, 'segments': [seg(0, 5, 'odd')]}])
        tasks._store_chunk_result(t, 1, 600, [seg(600, 605, 'b')], 1205)
        t.refresh_from_db()
        self.assertEqual(len(t.chunk_results), 2)

    def test_results_stored_meanwhile_by_another_task_are_kept(self):
        t = self.make_transcription(chunk_results=[])
        stale = Transcription.objects.get(pk=t.pk)
        tasks._store_chunk_result(t, 0, 0, [seg(0, 5, 'a')], 605)
        tasks._store_chunk_result(stale, 1, 600, [seg(600, 605, 'b')], 1205)
        t.refresh_from_db()
        self.assertEqual([item['index'] for item in t.chunk_results], [0, 1])
        self.assertEqual([item['index'] for item in stale.chunk_results], [0, 1])


class RecordFailedChunkTest(WiringBase):
    def test_other_chunks_and_their_marks_survive_a_stale_writer(self):
        t = self.make_transcription(failed_chunks=[
            {'index': 1, 'error': 'x', 'retry_token': 'A', 'retry_requested_at': 'ta'},
            {'index': 2, 'error': 'y'}])
        stale = Transcription.objects.get(pk=t.pk)
        # Meanwhile chunk 2 is marked by another request.
        t.failed_chunks = [t.failed_chunks[0], dict(t.failed_chunks[1], retry_token='B', retry_requested_at='tb')]
        t.save(update_fields=['failed_chunks'])
        tasks._record_failed_chunk(stale, {'index': 1, 'error': 'again'})
        t.refresh_from_db()
        by_index = {c['index']: c for c in t.failed_chunks}
        self.assertEqual(len(t.failed_chunks), 2)
        self.assertEqual(by_index[1]['error'], 'again')
        self.assertEqual(by_index[1]['retry_token'], 'A')
        self.assertEqual(by_index[2]['retry_token'], 'B')

    def test_deleted_row_is_ignored(self):
        t = self.make_transcription(failed_chunks=[])
        stale = Transcription.objects.get(pk=t.pk)
        t.delete()
        tasks._record_failed_chunk(stale, {'index': 0, 'error': 'x'})
        tasks._store_chunk_result(stale, 0, 0, [], 605)


class RetryTaskTest(WiringBase):
    """Drives the real retry task and the real chunk helper; only ASR and ffmpeg are faked."""

    def make(self, failed, **extra):
        defaults = dict(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=3,
            text='a c', failed_chunks=failed,
            chunk_results=[entry(0, 0, seg(0, 590, 'a')), entry(2, 1200, seg(1210, 1790, 'c'))])
        defaults.update(extra)
        return self.make_transcription(**defaults)

    def marked(self, index=1, token='tok', **extra):
        data = {'index': index, 'start': 600, 'end': 1205, 'error': 'x',
                'retry_requested_at': timezone.now().isoformat(), 'retry_token': token}
        data.update(extra)
        return data

    def run_retry(self, t, index, asr, expect=None, token='tok', trigger='core.automations.engine.evaluate_triggers',
                  **patches):
        """asr: segments (chunk-local) to return, or an exception to raise from the model."""
        behaviour = {'side_effect': asr} if isinstance(asr, Exception) or callable(asr) else {'return_value': asr}
        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.extract_audio_range', **patches.get('extract', {'return_value': 'cut.wav'})) as cut, \
                patch('core.utils.split_audio',
                      return_value=[('p0', 0, 605), ('p1', 600, 1205), ('p2', 1200, 1800)]) as split, \
                patch('core.tasks.transcribe_chunk', **behaviour) as model, \
                patch('core.utils.map_speakers_to_diarization',
                      side_effect=lambda segments, df, offset: [
                          seg(offset + s['start'], offset + s['end'], s['text']) for s in segments]), \
                patch('time.sleep'), \
                patch(trigger) as evaluate:
            if expect:
                with self.assertRaises(expect):
                    tasks.retry_single_chunk(str(t.id), index, token)
            else:
                tasks.retry_single_chunk(str(t.id), index, token)
        self.cut, self.split, self.model = cut, split, model
        t.refresh_from_db()
        return evaluate

    def test_success_publishes_text_in_order_and_clears_the_entry(self):
        t = self.make([self.marked()])
        evaluate = self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.assertEqual(t.text, 'a b c')
        self.assertEqual([(s['start'], s['text']) for s in t.segments], [(0, 'a'), (610, 'b'), (1210, 'c')])
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_called_once()

    def test_whisperx_disabled_after_queueing_is_refused_before_any_work(self):
        t = self.make([self.marked()])
        SiteSettings.objects.update_or_create(pk=1, defaults={'enabled_local_models': ['turbo']})
        evaluate = self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.cut.assert_not_called()
        self.split.assert_not_called()
        self.model.assert_not_called()
        evaluate.assert_not_called()
        self.assertEqual(t.text, 'a c')
        self.assertEqual(len(t.failed_chunks), 1)
        self.assertNotIn('retry_requested_at', t.failed_chunks[0])
        self.assertNotIn('retry_token', t.failed_chunks[0])

    def test_audio_is_cut_by_the_stored_range_not_by_current_settings(self):
        t = self.make([self.marked(start=600, end=1205)])
        self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.split.assert_not_called()
        args = self.cut.call_args[0]
        self.assertEqual((args[1], args[2]), (600, 1205))
        self.assertEqual(t.chunk_results[-1]['start'], 600)
        self.assertEqual(t.chunk_results[-1]['end'], 1205)

    def test_entry_without_a_range_falls_back_to_splitting(self):
        t = self.make([{'index': 1, 'error': 'x'}])
        self.run_retry(t, 1, [seg(10, 590, 'b')], token=None)
        self.split.assert_called_once()
        self.assertEqual(t.text, 'a b c')

    def test_status_is_never_switched_to_processing(self):
        t = self.make([self.marked()])
        seen = []

        def watch(path, language):
            seen.append(Transcription.objects.get(pk=t.pk).status)
            return [seg(10, 590, 'b')]

        self.run_retry(t, 1, watch)
        self.assertEqual(seen, [Transcription.Status.COMPLETED])

    def test_entry_stays_and_mark_is_cleared_when_publishing_fails(self):
        t = self.make([self.marked()])
        with patch('core.utils.merge_chunk_results', side_effect=RuntimeError('merge broke')):
            self.run_retry(t, 1, [seg(10, 590, 'b')], expect=RuntimeError)
        self.assertEqual([c['index'] for c in t.failed_chunks], [1])
        self.assertNotIn('retry_requested_at', t.failed_chunks[0])
        self.assertEqual(t.text, 'a c')

    def test_mark_is_cleared_when_cutting_the_audio_fails(self):
        t = self.make([self.marked()])
        self.run_retry(t, 1, [], expect=OSError, extract={'side_effect': OSError('ffmpeg')})
        self.assertEqual(len(t.failed_chunks), 1)
        self.assertNotIn('retry_requested_at', t.failed_chunks[0])
        self.assertNotIn('retry_token', t.failed_chunks[0])

    def test_success_with_other_failures_keeps_them(self):
        other = {'index': 2, 'error': 'y', 'retry_token': 'other', 'retry_requested_at': 'later'}
        t = self.make([self.marked(), other])
        evaluate = self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.assertEqual(t.failed_chunks, [other])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_not_called()

    def test_silent_chunk_counts_as_recovered(self):
        t = self.make([self.marked()])
        self.run_retry(t, 1, [])
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.text, 'a c')

    def test_failed_retry_keeps_one_entry_with_the_new_error_and_no_mark(self):
        t = self.make([self.marked()])
        evaluate = self.run_retry(t, 1, RuntimeError('again'))
        self.assertEqual(self.model.call_count, 3)
        self.assertEqual(len(t.failed_chunks), 1)
        self.assertEqual(t.failed_chunks[0]['error'], 'again')
        self.assertEqual((t.failed_chunks[0]['start'], t.failed_chunks[0]['end']), (600, 1205))
        self.assertNotIn('retry_requested_at', t.failed_chunks[0])
        self.assertNotIn('retry_token', t.failed_chunks[0])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, 'a c')
        evaluate.assert_not_called()

    def test_failed_retry_keeps_the_mark_of_another_chunk_set_meanwhile(self):
        t = self.make([self.marked(), {'index': 2, 'error': 'y'}])

        def mark_other_then_fail(path, language):
            row = Transcription.objects.get(pk=t.pk)
            row.failed_chunks = [row.failed_chunks[0], dict(row.failed_chunks[1], retry_token='B',
                                                             retry_requested_at='tb')]
            row.save(update_fields=['failed_chunks'])
            raise RuntimeError('again')

        self.run_retry(t, 1, mark_other_then_fail)
        by_index = {c['index']: c for c in t.failed_chunks}
        self.assertEqual(by_index[2]['retry_token'], 'B')
        self.assertNotIn('retry_token', by_index[1])

    def test_task_of_an_older_request_is_skipped(self):
        for token in ('older', None):
            t = self.make([self.marked(token='newer')])
            before = list(t.failed_chunks)
            evaluate = self.run_retry(t, 1, [seg(10, 590, 'b')], token=token)
            self.model.assert_not_called()
            self.assertEqual(t.failed_chunks, before)
            self.assertEqual(t.text, 'a c')
            evaluate.assert_not_called()

    def test_task_that_lost_the_chunk_while_running_does_not_publish_or_clear(self):
        t = self.make([self.marked(token='older')])

        def taken_over_then_recover(path, language):
            row = Transcription.objects.get(pk=t.pk)
            row.failed_chunks = [dict(row.failed_chunks[0], retry_token='newer')]
            row.save(update_fields=['failed_chunks'])
            return [seg(10, 590, 'b')]

        evaluate = self.run_retry(t, 1, taken_over_then_recover, token='older')
        self.assertEqual(t.failed_chunks[0]['retry_token'], 'newer')
        self.assertEqual(t.text, 'a c')
        evaluate.assert_not_called()

        def taken_over_then_fail(path, language):
            row = Transcription.objects.get(pk=t.pk)
            row.failed_chunks = [dict(row.failed_chunks[0], retry_token='newest')]
            row.save(update_fields=['failed_chunks'])
            raise RuntimeError('again')

        self.run_retry(t, 1, taken_over_then_fail, token='newer')
        self.assertEqual(t.failed_chunks[0]['retry_token'], 'newest')
        self.assertIn('retry_requested_at', t.failed_chunks[0])

    def test_unusable_range_is_not_sent_to_ffmpeg(self):
        for start, end in ((-5, 600), (600, 600), (True, 600), ('600', '1205'), (600, None), (None, 1205)):
            t = self.make([self.marked(start=start, end=end)])
            self.run_retry(t, 1, [seg(10, 590, 'b')])
            self.cut.assert_not_called()
            self.split.assert_not_called()
            self.model.assert_not_called()
            self.assertEqual(len(t.failed_chunks), 1)
            self.assertNotIn('retry_token', t.failed_chunks[0])

    def test_range_starting_at_zero_is_valid(self):
        t = self.make([self.marked(index=0, start=0, end=605)],
                      chunk_results=[entry(1, 600, seg(610, 1190, 'b'))], text='b')
        self.run_retry(t, 0, [seg(1, 590, 'a')])
        self.assertEqual(t.text, 'a b')

    def test_duplicate_entries_of_a_chunk_do_not_block_the_retry(self):
        older = {'index': 1, 'start': 600, 'end': 1205, 'error': 'first'}
        t = self.make([older, self.marked()])
        self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.text, 'a b c')

    def test_results_without_chunk_index_are_not_retried(self):
        t = self.make([self.marked()], chunk_results=[[seg(0, 590, 'a')], [seg(1210, 1790, 'c')]])
        self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.model.assert_not_called()
        self.assertEqual(len(t.failed_chunks), 1)
        self.assertNotIn('retry_token', t.failed_chunks[0])
        self.assertEqual(len(t.chunk_results), 2)

    def test_cancelled_transcription_stays_cancelled(self):
        t = self.make([self.marked()])

        def cancel_then_fail(path, language):
            Transcription.objects.filter(pk=t.pk).update(status=Transcription.Status.CANCELLED)
            raise RuntimeError('boom')

        evaluate = self.run_retry(t, 1, cancel_then_fail)
        self.assertEqual(t.status, Transcription.Status.CANCELLED)
        evaluate.assert_not_called()

    def test_failed_transcription_with_recovered_text_completes(self):
        failed_at = timezone.now() - timedelta(days=1)
        t = self.make([self.marked(), {'index': 2, 'error': 'y'}],
                      status=Transcription.Status.FAILED, text='', chunk_results=[],
                      error_message='All chunks failed', completed_at=failed_at)
        evaluate = self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, 'b')
        self.assertEqual(t.error_message, '')
        self.assertGreater(t.completed_at, failed_at)
        # Completed with a gap left, like a first run with a failed chunk:
        # the triggers fire once now ...
        evaluate.assert_called_once()
        self.assertEqual([c['index'] for c in t.failed_chunks], [2])

    def test_closing_the_last_gap_after_a_promotion_fires_the_triggers_again(self):
        # ... and again when the last gap closes; the engine keeps one run
        # per automation and transcription.
        t = self.make([self.marked(), self.marked(index=2, start=1200, end=1805, token='t2')],
                      status=Transcription.Status.FAILED, text='', chunk_results=[],
                      error_message='2 of 3 chunks failed')
        self.assertEqual(self.run_retry(t, 1, [seg(10, 590, 'b')]).call_count, 1)
        evaluate = self.run_retry(t, 2, [seg(10, 590, 'c')], token='t2')
        evaluate.assert_called_once()
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.text, 'b c')

    def test_promotion_and_final_gap_start_one_incomplete_run_in_the_real_engine(self):
        from core.models import Automation, AutomationRun, AutomationStep, SiteSettings
        site = SiteSettings.get()
        site.automations_enabled = True
        site.save()
        automation = Automation.objects.create(
            owner=self.user, name='auto', enabled=True,
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        AutomationStep.objects.create(automation=automation, order=0, action_type='send_email')
        t = self.make([self.marked(), self.marked(index=2, start=1200, end=1805, token='t2')],
                      status=Transcription.Status.FAILED, text='', chunk_results=[],
                      error_message='2 of 3 chunks failed')
        advance = 'core.automations.engine.enqueue_advance'
        self.assertEqual(self.run_retry(t, 1, [seg(10, 590, 'b')], trigger=advance).call_count, 1)
        run = AutomationRun.objects.get(automation=automation, transcription=t)
        self.assertTrue(run.transcript_incomplete)
        self.assertEqual((run.transcript_failed_chunks, run.transcript_total_chunks), (1, 3))
        again = self.run_retry(t, 2, [seg(10, 590, 'c')], token='t2', trigger=advance)
        again.assert_not_called()
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(AutomationRun.objects.filter(transcription=t).count(), 1)

    def test_retry_that_lost_the_chunk_stores_nothing(self):
        # The mark was taken over by a newer request while the model ran.
        t = self.make([self.marked()])

        def taken_over(*args, **kwargs):
            Transcription.objects.filter(pk=t.pk).update(failed_chunks=[self.marked(token='newer')])
            return [seg(10, 590, 'stale')]

        evaluate = self.run_retry(t, 1, taken_over)
        self.assertEqual([c['index'] for c in t.chunk_results], [0, 2])
        self.assertEqual(t.text, 'a c')
        self.assertEqual(t.failed_chunks[0]['retry_token'], 'newer')
        evaluate.assert_not_called()

    def test_failed_retry_that_lost_the_chunk_keeps_the_newer_entry(self):
        t = self.make([self.marked()])
        newer = self.marked(token='newer', error='kept')

        def taken_over(*args, **kwargs):
            Transcription.objects.filter(pk=t.pk).update(failed_chunks=[newer])
            raise RuntimeError('boom')

        self.run_retry(t, 1, taken_over)
        self.assertEqual(t.failed_chunks, [newer])

    def test_failed_retry_records_the_latest_error_and_keeps_the_range(self):
        t = self.make([self.marked()])
        self.run_retry(t, 1, RuntimeError('boom'))
        self.assertEqual(t.failed_chunks, [{'index': 1, 'start': 600, 'end': 1205, 'error': 'boom', 'retries': 3}])

    def test_failed_transcription_recovering_only_silence_stays_failed_without_triggers(self):
        t = self.make([self.marked(), {'index': 2, 'error': 'y'}],
                      status=Transcription.Status.FAILED, text='', chunk_results=[],
                      error_message='2 of 3 chunks failed')
        evaluate = self.run_retry(t, 1, [])
        self.assertEqual(t.status, Transcription.Status.FAILED)
        evaluate.assert_not_called()

    def test_other_fields_are_not_overwritten(self):
        t = self.make([self.marked()])

        def edit_then_recover(path, language):
            Transcription.objects.filter(pk=t.pk).update(language='en')
            return [seg(10, 590, 'b')]

        self.run_retry(t, 1, edit_then_recover)
        self.assertEqual(t.language, 'en')
        self.assertEqual(t.text, 'a b c')

    def test_deleted_transcription_ends_quietly(self):
        t = self.make([self.marked()])
        pk = t.pk

        def delete_then_return(path, language):
            Transcription.objects.filter(pk=pk).delete()
            return [seg(10, 590, 'b')]

        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.extract_audio_range', return_value='cut.wav'), \
                patch('core.tasks.transcribe_chunk', side_effect=delete_then_return), \
                patch('core.utils.map_speakers_to_diarization', side_effect=lambda s, d, o: s), \
                patch('core.automations.engine.evaluate_triggers') as evaluate:
            tasks.retry_single_chunk(str(pk), 1, 'tok')
        evaluate.assert_not_called()

    def test_transcription_deleted_right_after_publishing_does_not_raise(self):
        t = self.make([self.marked()])
        real = tasks._finish_chunk_retry

        def publish_then_delete(*args, **kwargs):
            result = real(*args, **kwargs)
            self.assertTrue(result)
            self.assertEqual(Transcription.objects.get(pk=t.pk).text, 'a b c')
            Transcription.objects.filter(pk=t.pk).delete()
            return result

        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.extract_audio_range', return_value='cut.wav'), \
                patch('core.tasks.transcribe_chunk', return_value=[seg(10, 590, 'b')]), \
                patch('core.utils.map_speakers_to_diarization',
                      side_effect=lambda segs, d, o: [seg(o + x['start'], o + x['end'], x['text']) for x in segs]), \
                patch('core.tasks._finish_chunk_retry', side_effect=publish_then_delete), \
                patch('core.automations.engine.evaluate_triggers') as evaluate:
            tasks.retry_single_chunk(str(t.pk), 1, 'tok')
        evaluate.assert_not_called()

    def test_chunk_not_marked_as_failed_is_skipped_before_any_work(self):
        t = self.make([{'index': 2, 'error': 'y'}])
        self.run_retry(t, 1, [seg(10, 590, 'b')])
        self.model.assert_not_called()
        self.split.assert_not_called()
        self.cut.assert_not_called()
        self.assertEqual(len(t.chunk_results), 2)


class RetryViewTest(WiringBase):
    def setUp(self):
        super().setUp()
        self.t = self.make_transcription(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=3,
            whisper_model=Transcription.WhisperModel.WHISPERX,
            chunk_results=[entry(0, 0, seg(0, 590, 'a'))],
            failed_chunks=[{'index': 1, 'start': 600, 'end': 1205, 'error': 'x'}])
        self.client.force_login(self.t.owner)
        self.url = reverse('core:retry_failed_chunk', kwargs={'pk': self.t.pk, 'chunk_index': 1})
        self.detail = reverse('core:transcription_detail', kwargs={'pk': self.t.pk})

    @patch('core.tasks.retry_single_chunk.delay')
    def test_entry_stays_and_is_marked_as_being_retried(self, delay):
        self.client.post(self.url)
        self.t.refresh_from_db()
        self.assertEqual(len(self.t.failed_chunks), 1)
        entry = self.t.failed_chunks[0]
        delay.assert_called_once_with(str(self.t.id), 1, entry['retry_token'])
        self.assertTrue(Transcription.chunk_retry_in_flight(entry))
        response = self.client.get(self.detail)
        self.assertContains(response, 'Retrying this part')
        self.assertNotContains(response, self.url)

    def assert_refused(self, delay):
        before = list(self.t.failed_chunks)
        response = self.client.post(self.url, follow=True)
        self.assertContains(response, 'WhisperX is not enabled')
        delay.assert_not_called()
        self.t.refresh_from_db()
        self.assertEqual(self.t.failed_chunks, before)

    @patch('core.tasks.retry_single_chunk.delay')
    def test_disabled_whisperx_is_refused_and_the_entry_is_not_marked(self, delay):
        SiteSettings.objects.update_or_create(pk=1, defaults={'enabled_local_models': ['turbo']})
        self.assert_refused(delay)

    @patch('core.tasks.retry_single_chunk.delay')
    def test_offline_install_without_files_under_the_whisperx_key_can_retry(self, delay):
        # Offline installs hold large-v3, and maybe only the worker sees it.
        with patch('core.transcription_policy.is_whisper_model_available', return_value=False):
            self.client.post(self.url)
        delay.assert_called_once()

    @patch('core.tasks.retry_single_chunk.delay')
    def test_enabled_whisperx_is_retried_when_the_list_is_restricted(self, delay):
        SiteSettings.objects.update_or_create(
            pk=1, defaults={'enabled_local_models': ['turbo', 'whisperx-large-v3']})
        self.client.post(self.url)
        delay.assert_called_once()

    @patch('core.tasks.retry_single_chunk.delay')
    def test_second_request_does_not_queue_again_and_keeps_the_first_mark(self, delay):
        self.client.post(self.url)
        self.t.refresh_from_db()
        first = dict(self.t.failed_chunks[0])
        self.client.post(self.url)
        self.t.refresh_from_db()
        delay.assert_called_once()
        self.assertEqual(self.t.failed_chunks[0], first)

    def test_failed_enqueue_of_a_later_request_does_not_clear_an_earlier_mark(self):
        # Simulates the race: this request was marked, then another request
        # replaced the mark before our enqueue failed.
        def replace_mark_then_fail(*args):
            row = Transcription.objects.get(pk=self.t.pk)
            row.failed_chunks = [dict(row.failed_chunks[0], retry_token='winner')]
            row.save(update_fields=['failed_chunks'])
            raise ConnectionError('broker down')

        with patch('core.tasks.retry_single_chunk.delay', side_effect=replace_mark_then_fail):
            self.client.post(self.url)
        self.t.refresh_from_db()
        self.assertEqual(self.t.failed_chunks[0]['retry_token'], 'winner')
        self.assertIn('retry_requested_at', self.t.failed_chunks[0])

    @patch('core.tasks.retry_single_chunk.delay')
    def test_stale_mark_offers_the_retry_again(self, delay):
        old = (timezone.now() - timedelta(seconds=Transcription.CHUNK_RETRY_IN_FLIGHT_SECONDS + 60)).isoformat()
        self.t.failed_chunks = [dict(self.t.failed_chunks[0], retry_requested_at=old, retry_token='old')]
        self.t.save(update_fields=['failed_chunks'])
        self.assertContains(self.client.get(self.detail), self.url)
        self.client.post(self.url)
        delay.assert_called_once()
        self.t.refresh_from_db()
        self.assertNotEqual(self.t.failed_chunks[0]['retry_token'], 'old')

    def test_malformed_mark_is_not_in_flight(self):
        future = (timezone.now() + timedelta(hours=1)).isoformat()
        for value in ('nonsense', 42, None, '2026-01-01T00:00:00', future):
            self.assertFalse(Transcription.chunk_retry_in_flight({'retry_requested_at': value}), value)
        self.assertFalse(Transcription.chunk_retry_in_flight('not a dict'))

    @patch('core.tasks.retry_single_chunk.delay', side_effect=ConnectionError('broker down'))
    def test_failed_enqueue_keeps_the_entry_unmarked_and_reports_it(self, delay):
        response = self.client.post(self.url, follow=True)
        self.t.refresh_from_db()
        self.assertEqual(self.t.failed_chunks, [{'index': 1, 'start': 600, 'end': 1205, 'error': 'x'}])
        texts = [str(m) for m in response.context['messages']]
        self.assertTrue(any('could not be started' in m for m in texts), texts)

    @patch('core.tasks.retry_single_chunk.delay')
    def test_unknown_chunk_is_rejected(self, delay):
        url = reverse('core:retry_failed_chunk', kwargs={'pk': self.t.pk, 'chunk_index': 2})
        response = self.client.post(url, follow=True)
        delay.assert_not_called()
        texts = [str(m) for m in response.context['messages']]
        self.assertTrue(any('not marked as failed' in m for m in texts), texts)

    @patch('core.tasks.retry_single_chunk.delay')
    def test_duplicate_entries_are_reduced_to_the_newest_when_marking(self, delay):
        self.t.failed_chunks = [{'index': 1, 'start': 600, 'end': 1205, 'error': 'first'},
                                {'index': 2, 'start': 1200, 'end': 1805, 'error': 'other'},
                                {'index': 1, 'start': 600, 'end': 1205, 'error': 'second'}]
        self.t.save(update_fields=['failed_chunks'])
        self.client.post(self.url)
        self.t.refresh_from_db()
        self.assertEqual([(c['index'], c['error']) for c in self.t.failed_chunks], [(2, 'other'), (1, 'second')])
        self.assertIn('retry_token', self.t.failed_chunks[1])
        self.assertNotIn('retry_token', self.t.failed_chunks[0])
        delay.assert_called_once_with(str(self.t.id), 1, self.t.failed_chunks[1]['retry_token'])

    @patch('core.tasks.retry_single_chunk.delay')
    def test_results_without_chunk_index_get_no_retry(self, delay):
        self.t.chunk_results = [[seg(0, 590, 'a')]]
        self.t.save(update_fields=['chunk_results'])
        self.assertFalse(self.t.supports_chunk_retry)
        page = self.client.get(self.detail)
        self.assertContains(page, 'Retry not available')
        self.assertNotContains(page, self.url)
        response = self.client.post(self.url, follow=True)
        delay.assert_not_called()
        self.t.refresh_from_db()
        self.assertNotIn('retry_token', self.t.failed_chunks[0])
        texts = [str(m) for m in response.context['messages']]
        self.assertTrue(any('cannot be retried' in m for m in texts), texts)

    def test_transcription_without_any_result_supports_retry(self):
        self.t.chunk_results = []
        self.assertTrue(self.t.supports_chunk_retry)

    @patch('core.tasks.retry_single_chunk.delay')
    def test_no_retry_when_the_source_file_is_gone(self, delay):
        self.t.media_file = None
        self.t.save(update_fields=['media_file'])
        self.assertFalse(self.t.supports_chunk_retry)
        page = self.client.get(self.detail)
        self.assertContains(page, 'Retry not available')
        self.assertNotContains(page, self.url)
        response = self.client.post(self.url, follow=True)
        self.assertContains(response, 'The source file was deleted')
        self.assertNotContains(response, 'Start a new transcription')
        delay.assert_not_called()
        self.t.refresh_from_db()
        self.assertNotIn('retry_token', self.t.failed_chunks[0])


class ChunkedRunWithoutTextTest(WiringBase):
    """A chunked run with failed chunks and no text fails; the message says how many chunks failed."""

    def run_chunked(self, failed, total):
        t = self.make_transcription(whisper_model=Transcription.WhisperModel.WHISPERX,
                                    delete_file_after_transcription=True)
        media_pk = t.media_file_id

        def chunked(transcription, audio_path):
            transcription.is_chunked = True
            transcription.total_chunks = total
            transcription.failed_chunks = failed
            transcription.save(update_fields=['is_chunked', 'total_chunks', 'failed_chunks'])
            return '', []

        task_self = MagicMock()
        task_self.request.id = 'task-1'
        with patch('core.utils.is_whisper_model_available', return_value=True), \
                patch('core.tasks.get_audio_duration', return_value=1300.0), \
                patch('core.tasks.transcribe_whisperx_chunked', side_effect=chunked), \
                patch('core.tasks._send_transcription_notification') as notify, \
                patch('core.automations.engine.evaluate_triggers') as evaluate:
            tasks.transcribe_audio_logic(task_self, str(t.id))
        t.refresh_from_db()
        self.assertEqual(t.status, Transcription.Status.FAILED)
        notify.assert_called_once()
        self.assertEqual(notify.call_args.args[1], 'transcription_failed')
        self.assertEqual(notify.call_args.kwargs['error_message'], t.error_message)
        evaluate.assert_not_called()
        # The source stays for a retry although deletion after transcription was requested.
        self.assertEqual(t.media_file_id, media_pk)
        self.assertTrue(MediaFile.objects.filter(pk=media_pk).exists())
        self.assertEqual(list(TranscriptionLog.objects.filter(user=t.owner).values_list('status', flat=True)),
                         ['failed'])
        return t

    def test_failed_and_silent_chunks_fail_with_an_accurate_message(self):
        t = self.run_chunked([{'index': 1, 'start': 600, 'end': 1300, 'error': 'boom'}], 2)
        self.assertEqual(t.error_message,
                         '1 of 2 chunks failed to transcribe and the rest contained no speech. First error: boom')
        self.assertEqual(len(t.failed_chunks), 1)

    def test_every_chunk_failed(self):
        t = self.run_chunked([{'index': 0, 'error': 'boom'}, {'index': 1, 'error': 'boom'}], 2)
        self.assertEqual(t.error_message, 'All 2 chunks failed to transcribe. First error: boom')

    def test_unknown_total_keeps_the_old_message(self):
        t = self.run_chunked([{'index': 0, 'error': 42}], 0)
        self.assertEqual(t.error_message, 'All 1 chunks failed to transcribe. First error: 42')

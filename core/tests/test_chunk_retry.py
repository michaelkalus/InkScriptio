"""Single-chunk retry (WhisperX): chunk order, publication and the failed marker."""
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.urls import reverse
from django.utils import timezone

from core import tasks
from core.models import Transcription
from core.tests.test_automation_wiring import WiringBase
from core.utils import chunk_result_entry, merge_chunk_results


def seg(start, end, text):
    return {'start': start, 'end': end, 'text': text}


def entry(index, start, *segments):
    return chunk_result_entry(index, start, list(segments))


class MergeOrderTest(WiringBase):
    def test_recovered_middle_chunk_stored_last_is_kept(self):
        results = [entry(0, 0, seg(0, 590, 'a')), entry(2, 1200, seg(1200, 1790, 'c')),
                   entry(1, 600, seg(600, 1190, 'b'))]
        text, segments = merge_chunk_results(results, 5)
        self.assertEqual(text, 'a b c')
        self.assertEqual([s['text'] for s in segments], ['a', 'b', 'c'])

    def test_order_follows_the_chunk_not_its_first_segment(self):
        # The first chunk's only segment lies in the overlap, later than the
        # first segment of the next chunk: it must still be merged first.
        results = [entry(0, 0, seg(604, 605, 'tail')),
                   entry(1, 600, seg(601, 602, 'head'), seg(605, 612, 'next'))]
        text, _ = merge_chunk_results(results, 5)
        self.assertIn('next', text)
        self.assertEqual(merge_chunk_results(list(reversed(results)), 5)[0], text)

    def test_recovered_chunk_replaces_cut_off_copies_on_both_sides(self):
        results = [entry(0, 0, seg(0, 590, 'a'), seg(602, 605, 'cut-left')),
                   entry(2, 1200, seg(1202.1, 1212, 'right'), seg(1220, 1790, 'c')),
                   entry(1, 600, seg(602.1, 612, 'left'), seg(620, 1190, 'b'), seg(1202, 1205, 'cut-right'))]
        text, _ = merge_chunk_results(results, 5)
        self.assertEqual(text, 'a left b right c')

    def test_bare_lists_keep_their_stored_order(self):
        first = [seg(604, 605, 'tail')]
        second = [seg(601, 602, 'head'), seg(605, 612, 'next')]
        text, _ = merge_chunk_results([first, second], 5)
        self.assertIn('next', text)

    def test_bare_lists_mixed_with_an_entry(self):
        results = [[seg(0, 590, 'a')], [seg(1200, 1790, 'c')], entry(1, 600, seg(600, 1190, 'b'))]
        self.assertEqual(merge_chunk_results(results, 5)[0], 'a b c')

    def test_empty_chunks_are_ignored(self):
        results = [entry(2, 1200, seg(1200, 1790, 'c')), entry(1, 600), entry(0, 0, seg(0, 590, 'a'))]
        self.assertEqual(merge_chunk_results(results, 5)[0], 'a c')


class StoreChunkResultTest(WiringBase):
    def test_result_of_the_same_chunk_is_replaced(self):
        t = self.make_transcription(chunk_results=[[seg(0, 5, 'old-format')]])
        tasks._store_chunk_result(t, 1, 600, [seg(600, 605, 'first')])
        tasks._store_chunk_result(t, 1, 600, [seg(600, 605, 'second')])
        t.refresh_from_db()
        self.assertEqual(len(t.chunk_results), 2)
        self.assertEqual(t.chunk_results[1], {'index': 1, 'start': 600, 'segments': [seg(600, 605, 'second')]})


class RetryTaskTest(WiringBase):
    def make(self, failed, **extra):
        defaults = dict(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=3,
            text='a c', failed_chunks=failed,
            chunk_results=[[seg(0, 590, 'a')], [seg(1200, 1790, 'c')]])
        defaults.update(extra)
        return self.make_transcription(**defaults)

    def run_retry(self, t, index, process, expect=None):
        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.split_audio',
                      return_value=[('p0', 0, 605), ('p1', 600, 1205), ('p2', 1200, 1800)]) as split, \
                patch('core.tasks.process_chunk_with_retry', side_effect=process) as mocked, \
                patch('core.automations.engine.evaluate_triggers') as evaluate:
            if expect:
                with self.assertRaises(expect):
                    tasks.retry_single_chunk(str(t.id), index)
            else:
                tasks.retry_single_chunk(str(t.id), index)
        self.split = split
        t.refresh_from_db()
        return mocked, evaluate

    @staticmethod
    def recover(transcription, chunk_info, chunk_index, *args, **kwargs):
        tasks._store_chunk_result(transcription, chunk_index, chunk_info[1], [seg(600, 1190, 'b')])
        return True

    @staticmethod
    def recover_silence(transcription, chunk_info, chunk_index, *args, **kwargs):
        tasks._store_chunk_result(transcription, chunk_index, chunk_info[1], [])
        return True

    @staticmethod
    def fail_again(transcription, chunk_info, chunk_index, *args, **kwargs):
        transcription.failed_chunks = list(transcription.failed_chunks) + [
            {'index': chunk_index, 'start': 600, 'end': 1205, 'error': 'again'}]
        transcription.save(update_fields=['failed_chunks'])
        return False

    def marked(self, index=1, **extra):
        data = {'index': index, 'start': 600, 'end': 1205, 'error': 'x',
                'retry_requested_at': timezone.now().isoformat()}
        data.update(extra)
        return data

    def test_success_publishes_text_in_order_and_clears_the_marker(self):
        t = self.make([self.marked()])
        _, evaluate = self.run_retry(t, 1, self.recover)
        self.assertEqual(t.text, 'a b c')
        self.assertEqual([s['text'] for s in t.segments], ['a', 'b', 'c'])
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_called_once()

    def test_status_is_never_switched_to_processing(self):
        t = self.make([self.marked()])
        seen = []

        def watch(transcription, chunk_info, chunk_index, *args, **kwargs):
            seen.append(Transcription.objects.get(pk=transcription.pk).status)
            return self.recover(transcription, chunk_info, chunk_index)

        self.run_retry(t, 1, watch)
        self.assertEqual(seen, [Transcription.Status.COMPLETED])

    def test_marker_stays_when_publishing_fails(self):
        t = self.make([self.marked()])
        with patch('core.utils.merge_chunk_results', side_effect=RuntimeError('merge broke')):
            self.run_retry(t, 1, self.recover, expect=RuntimeError)
        self.assertEqual([c['index'] for c in t.failed_chunks], [1])
        self.assertEqual(t.text, 'a c')

    def test_success_with_other_failures_keeps_them(self):
        t = self.make([self.marked(), {'index': 2, 'error': 'y'}])
        _, evaluate = self.run_retry(t, 1, self.recover)
        self.assertEqual([c['index'] for c in t.failed_chunks], [2])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_not_called()

    def test_silent_chunk_counts_as_recovered(self):
        t = self.make([self.marked()])
        self.run_retry(t, 1, self.recover_silence)
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.text, 'a c')

    def test_failed_retry_keeps_one_unmarked_entry(self):
        t = self.make([self.marked()])
        _, evaluate = self.run_retry(t, 1, self.fail_again)
        self.assertEqual(len(t.failed_chunks), 1)
        self.assertEqual(t.failed_chunks[0]['error'], 'again')
        self.assertNotIn('retry_requested_at', t.failed_chunks[0])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, 'a c')
        evaluate.assert_not_called()

    def test_crash_keeps_the_entry_and_clears_the_mark(self):
        t = self.make([self.marked()])

        def crash(*args, **kwargs):
            raise RuntimeError('boom')

        self.run_retry(t, 1, crash, expect=RuntimeError)
        self.assertEqual([c['index'] for c in t.failed_chunks], [1])
        self.assertNotIn('retry_requested_at', t.failed_chunks[0])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)

    def test_cancelled_transcription_stays_cancelled(self):
        t = self.make([self.marked()])

        def cancel_then_fail(transcription, chunk_info, chunk_index, *args, **kwargs):
            Transcription.objects.filter(pk=transcription.pk).update(status=Transcription.Status.CANCELLED)
            return False

        _, evaluate = self.run_retry(t, 1, cancel_then_fail)
        self.assertEqual(t.status, Transcription.Status.CANCELLED)
        evaluate.assert_not_called()

    def test_failed_transcription_with_recovered_text_completes(self):
        t = self.make([self.marked(), {'index': 2, 'error': 'y'}],
                      status=Transcription.Status.FAILED, text='', chunk_results=[],
                      error_message='All chunks failed')
        _, evaluate = self.run_retry(t, 1, self.recover)
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, 'b')
        self.assertEqual(t.error_message, '')
        evaluate.assert_not_called()

    def test_other_fields_are_not_overwritten(self):
        t = self.make([self.marked()])

        def rename_then_recover(transcription, chunk_info, chunk_index, *args, **kwargs):
            Transcription.objects.filter(pk=transcription.pk).update(language='en')
            return self.recover(transcription, chunk_info, chunk_index)

        self.run_retry(t, 1, rename_then_recover)
        self.assertEqual(t.language, 'en')

    def test_deleted_transcription_does_not_mask_the_error(self):
        t = self.make([self.marked()])
        pk = t.pk

        def delete_then_crash(transcription, *args, **kwargs):
            Transcription.objects.filter(pk=pk).delete()
            raise RuntimeError('boom')

        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.split_audio', return_value=[('p0', 0, 605), ('p1', 600, 1205)]), \
                patch('core.tasks.process_chunk_with_retry', side_effect=delete_then_crash):
            with self.assertRaises(RuntimeError):
                tasks.retry_single_chunk(str(pk), 1)

    def test_chunk_not_marked_as_failed_is_skipped_before_splitting(self):
        t = self.make([{'index': 2, 'error': 'y'}])
        mocked, _ = self.run_retry(t, 1, self.recover)
        mocked.assert_not_called()
        self.split.assert_not_called()
        self.assertEqual(len(t.chunk_results), 2)


class RetryViewTest(WiringBase):
    def setUp(self):
        super().setUp()
        self.t = self.make_transcription(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=3,
            whisper_model=Transcription.WhisperModel.WHISPERX,
            failed_chunks=[{'index': 1, 'start': 600, 'end': 1205, 'error': 'x'}])
        self.client.force_login(self.t.owner)
        self.url = reverse('core:retry_failed_chunk', kwargs={'pk': self.t.pk, 'chunk_index': 1})
        self.detail = reverse('core:transcription_detail', kwargs={'pk': self.t.pk})

    @patch('core.tasks.retry_single_chunk.delay')
    def test_entry_stays_and_is_marked_as_being_retried(self, delay):
        self.client.post(self.url)
        delay.assert_called_once_with(str(self.t.id), 1)
        self.t.refresh_from_db()
        self.assertEqual(len(self.t.failed_chunks), 1)
        self.assertTrue(Transcription.chunk_retry_in_flight(self.t.failed_chunks[0]))
        response = self.client.get(self.detail)
        self.assertContains(response, 'Retrying this part')
        self.assertNotContains(response, self.url)

    @patch('core.tasks.retry_single_chunk.delay')
    def test_second_click_does_not_queue_again(self, delay):
        self.client.post(self.url)
        self.client.post(self.url)
        delay.assert_called_once()

    @patch('core.tasks.retry_single_chunk.delay')
    def test_stale_mark_offers_the_retry_again(self, delay):
        old = (timezone.now() - timedelta(seconds=Transcription.CHUNK_RETRY_IN_FLIGHT_SECONDS + 60)).isoformat()
        self.t.failed_chunks = [dict(self.t.failed_chunks[0], retry_requested_at=old)]
        self.t.save(update_fields=['failed_chunks'])
        self.assertContains(self.client.get(self.detail), self.url)
        self.client.post(self.url)
        delay.assert_called_once()

    def test_malformed_mark_is_not_in_flight(self):
        for value in ('nonsense', 42, None, '2026-01-01T00:00:00'):
            self.assertFalse(Transcription.chunk_retry_in_flight({'retry_requested_at': value}), value)

    @patch('core.tasks.retry_single_chunk.delay', side_effect=ConnectionError('broker down'))
    def test_failed_enqueue_keeps_the_entry_unmarked_and_reports_it(self, delay):
        response = self.client.post(self.url, follow=True)
        self.t.refresh_from_db()
        self.assertEqual(len(self.t.failed_chunks), 1)
        self.assertNotIn('retry_requested_at', self.t.failed_chunks[0])
        texts = [str(m) for m in response.context['messages']]
        self.assertTrue(any('could not be started' in m for m in texts), texts)

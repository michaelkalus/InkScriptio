"""Single-chunk retry (WhisperX): ordering of the recovered chunk and the failed marker."""
from unittest.mock import MagicMock, patch

from django.urls import reverse

from core import tasks
from core.models import Transcription
from core.tests.test_automation_wiring import WiringBase
from core.utils import merge_chunk_results


def seg(start, end, text):
    return {'start': start, 'end': end, 'text': text}


class MergeOrderTest(WiringBase):
    def test_recovered_middle_chunk_stored_last_is_kept(self):
        first = [seg(0, 590, 'a')]
        middle = [seg(600, 1190, 'b')]
        last = [seg(1200, 1790, 'c')]
        text, segments = merge_chunk_results([first, last, middle], 5)
        self.assertEqual(text, 'a b c')
        self.assertEqual([s['text'] for s in segments], ['a', 'b', 'c'])

    def test_empty_chunks_are_ignored(self):
        text, _ = merge_chunk_results([[seg(1200, 1790, 'c')], [], [seg(0, 590, 'a')]], 5)
        self.assertEqual(text, 'a c')


class RetryTaskTest(WiringBase):
    def make(self, failed):
        return self.make_transcription(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=3,
            failed_chunks=failed,
            chunk_results=[[seg(0, 590, 'a')], [seg(1200, 1790, 'c')]])

    def run_retry(self, t, index, process):
        with patch.dict('sys.modules', {'pandas': MagicMock()}), \
                patch('core.utils.split_audio', return_value=[('p0', 0, 605), ('p1', 600, 1205), ('p2', 1200, 1800)]), \
                patch('core.tasks.process_chunk_with_retry', side_effect=process) as mocked, \
                patch('core.automations.engine.evaluate_triggers') as evaluate:
            try:
                tasks.retry_single_chunk(str(t.id), index)
            except RuntimeError:
                pass
        t.refresh_from_db()
        return mocked, evaluate

    @staticmethod
    def recover(transcription, chunk_info, chunk_index, *args, **kwargs):
        transcription.chunk_results = list(transcription.chunk_results) + [[seg(600, 1190, 'b')]]
        transcription.save(update_fields=['chunk_results'])
        return True

    @staticmethod
    def fail_again(transcription, chunk_info, chunk_index, *args, **kwargs):
        transcription.failed_chunks = list(transcription.failed_chunks) + [
            {'index': chunk_index, 'start': 600, 'end': 1205, 'error': 'again'}]
        transcription.save(update_fields=['failed_chunks'])
        return False

    def test_success_adds_the_text_in_order_and_clears_the_marker(self):
        t = self.make([{'index': 1, 'start': 600, 'end': 1205, 'error': 'x'}])
        _, evaluate = self.run_retry(t, 1, self.recover)
        self.assertEqual(t.text, 'a b c')
        self.assertEqual(t.failed_chunks, [])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_called_once()

    def test_success_with_other_failures_keeps_them_and_the_status(self):
        t = self.make([{'index': 1, 'error': 'x'}, {'index': 2, 'error': 'y'}])
        _, evaluate = self.run_retry(t, 1, self.recover)
        self.assertEqual([c['index'] for c in t.failed_chunks], [2])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        evaluate.assert_not_called()

    def test_failed_retry_keeps_one_marker_and_restores_the_status(self):
        t = self.make([{'index': 1, 'start': 600, 'end': 1205, 'error': 'x'}])
        _, evaluate = self.run_retry(t, 1, self.fail_again)
        self.assertEqual(len(t.failed_chunks), 1)
        self.assertEqual(t.failed_chunks[0]['error'], 'again')
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, '')
        evaluate.assert_not_called()

    def test_crash_keeps_the_marker_and_restores_the_status(self):
        t = self.make([{'index': 1, 'error': 'x'}])

        def crash(*args, **kwargs):
            raise RuntimeError('boom')

        self.run_retry(t, 1, crash)
        self.assertEqual([c['index'] for c in t.failed_chunks], [1])
        self.assertEqual(t.status, Transcription.Status.COMPLETED)

    def test_chunk_not_marked_as_failed_is_not_processed(self):
        t = self.make([{'index': 2, 'error': 'y'}])
        mocked, _ = self.run_retry(t, 1, self.recover)
        mocked.assert_not_called()
        self.assertEqual(len(t.chunk_results), 2)
        self.assertEqual(t.status, Transcription.Status.COMPLETED)


class RetryViewTest(WiringBase):
    def setUp(self):
        super().setUp()
        self.t = self.make_transcription(
            status=Transcription.Status.COMPLETED, is_chunked=True, total_chunks=3,
            whisper_model=Transcription.WhisperModel.WHISPERX,
            failed_chunks=[{'index': 1, 'start': 600, 'end': 1205, 'error': 'x'}])
        self.client.force_login(self.t.owner)
        self.url = reverse('core:retry_failed_chunk', kwargs={'pk': self.t.pk, 'chunk_index': 1})

    @patch('core.tasks.retry_single_chunk.delay')
    def test_marker_stays_until_the_worker_recovers_the_chunk(self, delay):
        self.client.post(self.url)
        delay.assert_called_once_with(str(self.t.id), 1)
        self.t.refresh_from_db()
        self.assertEqual(len(self.t.failed_chunks), 1)

    @patch('core.tasks.retry_single_chunk.delay', side_effect=ConnectionError('broker down'))
    def test_failed_enqueue_keeps_the_marker_and_reports_it(self, delay):
        response = self.client.post(self.url, follow=True)
        self.t.refresh_from_db()
        self.assertEqual(len(self.t.failed_chunks), 1)
        texts = [str(m) for m in response.context['messages']]
        self.assertTrue(any('could not be started' in m for m in texts), texts)

"""Merging of per-chunk segments for long recordings."""
from django.test import SimpleTestCase

from core.utils import merge_chunk_results


def seg(start, end, text):
    return {'start': start, 'end': end, 'text': text}


class MergeChunkResultsTest(SimpleTestCase):
    def test_empty(self):
        self.assertEqual(merge_chunk_results([], 5), ("", []))

    def test_single_chunk_unchanged(self):
        chunk = [seg(0, 4, 'a'), seg(4, 9, 'b')]
        text, segments = merge_chunk_results([chunk], 5)
        self.assertEqual(text, 'a b')
        self.assertEqual(segments, chunk)

    def test_segment_repeated_in_overlap_is_kept_once(self):
        first = [seg(590, 599, 'a'), seg(600.5, 604.5, 'b')]
        second = [seg(600.4, 604.6, 'b'), seg(605, 610, 'c')]
        text, _ = merge_chunk_results([first, second], 5)
        self.assertEqual(text, 'a b c')

    def test_segment_starting_in_overlap_and_continuing_is_kept(self):
        # The sentence starts in the overlap and runs well past it. The first
        # chunk only has its beginning; dropping the complete copy would lose
        # the audio between 605 s and 614 s.
        first = [seg(590, 600, 'a'), seg(603.1, 605.0, 'start of b')]
        second = [seg(600.0, 603.0, 'tail of a'), seg(603.1, 614.6, 'whole b'), seg(614.7, 616, 'c')]
        text, segments = merge_chunk_results([first, second], 5)
        self.assertEqual(text, 'a whole b c')
        self.assertEqual([s['start'] for s in segments], [590, 603.1, 614.7])

    def test_long_cut_off_segment_is_not_removed(self):
        # The earlier chunk's last segment started before the overlap, so it
        # is the only copy of that audio and must stay.
        first = [seg(1196.8, 1205.0, 'a')]
        second = [seg(1200.3, 1207.7, 'b'), seg(1207.7, 1210, 'c')]
        text, _ = merge_chunk_results([first, second], 5)
        self.assertEqual(text, 'a b c')

    def test_empty_chunk_between_chunks(self):
        first = [seg(0, 5, 'a')]
        third = [seg(1200, 1204, 'c')]
        text, _ = merge_chunk_results([first, [], third], 5)
        self.assertEqual(text, 'a c')

    def test_first_chunk_empty(self):
        text, _ = merge_chunk_results([[], [seg(600, 604, 'b')]], 5)
        self.assertEqual(text, 'b')

    def test_no_text_lost_across_three_chunks(self):
        chunks = [
            [seg(0, 300, 'a'), seg(300, 604.9, 'b')],
            [seg(600.1, 602, 'x'), seg(602, 900, 'c'), seg(900, 1204.8, 'd')],
            [seg(1200.2, 1500, 'e')],
        ]
        text, _ = merge_chunk_results(chunks, 5)
        self.assertEqual(text, 'a b c d e')


class LoadWhisperxModelTest(SimpleTestCase):
    """WhisperX is loaded with the Silero detector, pyannote as a fallback."""

    class FakeWhisperx:
        def __init__(self, fail_silero=False):
            self.calls = []
            self.fail_silero = fail_silero

        def load_model(self, model_size, device, **kwargs):
            self.calls.append(kwargs.get('vad_method'))
            if self.fail_silero and kwargs.get('vad_method') == 'silero':
                raise RuntimeError('no network')
            return 'model'

    def _load(self, fake, method):
        from unittest import mock
        from core import tasks
        with mock.patch.object(tasks, 'WHISPERX_VAD_METHOD', method):
            return tasks._load_whisperx_model(fake, 'large-v3', 'cpu', 'int8')

    def test_silero_is_default(self):
        from django.conf import settings
        self.assertEqual(settings.WHISPERX_VAD_METHOD, 'silero')
        fake = self.FakeWhisperx()
        self.assertEqual(self._load(fake, 'silero'), 'model')
        self.assertEqual(fake.calls, ['silero'])

    def test_falls_back_to_pyannote_when_silero_cannot_load(self):
        fake = self.FakeWhisperx(fail_silero=True)
        with self.assertLogs('core.tasks', level='WARNING'):
            self.assertEqual(self._load(fake, 'silero'), 'model')
        self.assertEqual(fake.calls, ['silero', None])

    def test_pyannote_can_be_configured(self):
        fake = self.FakeWhisperx()
        self._load(fake, 'pyannote')
        self.assertEqual(fake.calls, [None])

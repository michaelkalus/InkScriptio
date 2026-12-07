import importlib.util
import unittest

# Needs the ML stack (full Docker image); skipped in light environments such as CI.
if importlib.util.find_spec('torch') is None:
    raise unittest.SkipTest('torch is not installed')

from unittest.mock import patch, MagicMock

import numpy as np
from django.test import SimpleTestCase

from core.streaming.vad import (
    SAMPLE_RATE,
    VAD_FRAME_SIZE,
    VoiceActivityDetector,
)


def _make_mock_model():
    """Return a mock Silero-VAD model that classifies by amplitude.

    Frames whose mean |value| > 0.01 are treated as speech (prob 0.9),
    otherwise silence (prob 0.1).
    """
    model = MagicMock()

    def _classify(tensor, sr):
        # tensor is a torch.Tensor; convert to float for amplitude check
        values = tensor.numpy() if hasattr(tensor, 'numpy') else np.array(tensor)
        prob = 0.9 if np.mean(np.abs(values)) > 0.01 else 0.1
        result = MagicMock()
        result.item.return_value = prob
        return result

    model.side_effect = _classify
    model.reset_states = MagicMock()
    return model


def _speech_frames(duration_s: float) -> np.ndarray:
    """Generate PCM float32 frames that the mock model classifies as speech."""
    n_samples = int(duration_s * SAMPLE_RATE)
    # Round up to full frame
    n_samples = ((n_samples + VAD_FRAME_SIZE - 1) // VAD_FRAME_SIZE) * VAD_FRAME_SIZE
    # 440 Hz sine wave at moderate amplitude
    t = np.arange(n_samples, dtype=np.float32) / SAMPLE_RATE
    return (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def _silence_frames(duration_s: float) -> np.ndarray:
    """Generate PCM float32 frames that the mock model classifies as silence."""
    n_samples = int(duration_s * SAMPLE_RATE)
    n_samples = ((n_samples + VAD_FRAME_SIZE - 1) // VAD_FRAME_SIZE) * VAD_FRAME_SIZE
    return np.zeros(n_samples, dtype=np.float32)


@patch.object(VoiceActivityDetector, '_load_model', return_value=_make_mock_model())
class VoiceActivityDetectorTest(SimpleTestCase):

    def _make_vad(self, **kwargs):
        return VoiceActivityDetector(**kwargs)

    def test_silence_produces_no_segments(self, _mock_load):
        """Pure silence should not produce any segments."""
        vad = self._make_vad()
        silence = _silence_frames(2.0)
        segments = vad.process_pcm(silence)
        self.assertEqual(segments, [])
        remaining = vad.flush()
        self.assertIsNone(remaining)

    def test_speech_then_pause_produces_segment(self, _mock_load):
        """2s of speech followed by 0.5s silence should emit one segment."""
        vad = self._make_vad()
        speech = _speech_frames(2.0)
        silence = _silence_frames(0.5)

        segments = vad.process_pcm(speech)
        # Segment may not be emitted yet (still in speech state)
        segments += vad.process_pcm(silence)

        self.assertEqual(len(segments), 1)
        # Segment should contain roughly 2s of audio
        duration_s = len(segments[0]) / SAMPLE_RATE
        self.assertGreaterEqual(duration_s, 1.5)
        self.assertLessEqual(duration_s, 2.5)

    def test_short_noise_discarded(self, _mock_load):
        """0.2s of speech (below min_segment_s=0.5) should be discarded."""
        vad = self._make_vad()
        short_speech = _speech_frames(0.2)
        silence = _silence_frames(0.5)

        segments = vad.process_pcm(short_speech)
        segments += vad.process_pcm(silence)

        self.assertEqual(segments, [])
        self.assertIsNone(vad.flush())

    def test_max_segment_force_split(self, _mock_load):
        """5s continuous speech with max_segment_s=2 should produce >=2 segments."""
        vad = self._make_vad(max_segment_s=2.0)
        speech = _speech_frames(5.0)

        segments = vad.process_pcm(speech)
        # Flush any remaining speech
        remaining = vad.flush()
        if remaining is not None:
            segments.append(remaining)

        self.assertGreaterEqual(len(segments), 2)
        for seg in segments:
            duration_s = len(seg) / SAMPLE_RATE
            # Each segment should be at most ~max_segment_s (with frame granularity)
            self.assertLessEqual(duration_s, 2.5)

    def test_flush_emits_remaining_speech(self, _mock_load):
        """Speech without a trailing pause should be returned by flush()."""
        vad = self._make_vad()
        speech = _speech_frames(1.0)

        segments = vad.process_pcm(speech)
        # No silence follows, so segment should still be buffered
        self.assertEqual(segments, [])

        remaining = vad.flush()
        self.assertIsNotNone(remaining)
        duration_s = len(remaining) / SAMPLE_RATE
        self.assertGreaterEqual(duration_s, 0.5)

    def test_flush_returns_none_if_empty(self, _mock_load):
        """flush() with no buffered speech should return None."""
        vad = self._make_vad()
        self.assertIsNone(vad.flush())

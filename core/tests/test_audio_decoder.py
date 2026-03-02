"""Tests for core.streaming.audio_decoder — ffmpeg subprocess PCM decoder.

These tests cover the helper function and the elapsed_seconds property.
They do NOT require ffmpeg (no subprocess is spawned).
"""

import struct

import numpy as np
from django.test import SimpleTestCase

from core.streaming.audio_decoder import (
    SAMPLE_RATE,
    AudioDecoder,
    pcm_bytes_to_float32,
)


class PcmBytesToFloat32Test(SimpleTestCase):
    """Tests for the pcm_bytes_to_float32 helper function."""

    def test_pcm_output_format(self):
        """int16 PCM bytes are converted to float32 in [-1.0, 1.0]."""
        # Build raw int16 bytes: 0, max positive, max negative
        pcm_bytes = struct.pack('<3h', 0, 32767, -32768)
        result = pcm_bytes_to_float32(pcm_bytes)

        self.assertEqual(result.dtype, np.float32)
        self.assertEqual(len(result), 3)
        # 0 → 0.0
        self.assertAlmostEqual(float(result[0]), 0.0, places=5)
        # 32767 → ~1.0 (32767/32768 = 0.999969...)
        self.assertAlmostEqual(float(result[1]), 1.0, places=2)
        self.assertGreater(float(result[1]), 0.99)
        # -32768 → -1.0
        self.assertAlmostEqual(float(result[2]), -1.0, places=5)

    def test_empty_bytes_returns_empty_array(self):
        """Empty input returns an empty float32 array."""
        result = pcm_bytes_to_float32(b'')

        self.assertEqual(result.dtype, np.float32)
        self.assertEqual(len(result), 0)


class AudioDecoderElapsedTest(SimpleTestCase):
    """Tests for the AudioDecoder.elapsed_seconds property."""

    def test_decoder_tracks_elapsed_time(self):
        """elapsed_seconds is _total_samples_decoded / SAMPLE_RATE."""
        decoder = AudioDecoder()
        self.assertAlmostEqual(decoder.elapsed_seconds, 0.0)

        # Simulate having decoded 1 second of audio
        decoder._total_samples_decoded = SAMPLE_RATE
        self.assertAlmostEqual(decoder.elapsed_seconds, 1.0)

        # Simulate 2.5 seconds
        decoder._total_samples_decoded = int(SAMPLE_RATE * 2.5)
        self.assertAlmostEqual(decoder.elapsed_seconds, 2.5)

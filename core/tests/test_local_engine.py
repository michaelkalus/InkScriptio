"""Tests for core.streaming.local_engine — LocalStreamingEngine.

These tests mock AudioDecoder and VoiceActivityDetector to verify
the orchestration logic without needing ffmpeg, Silero-VAD, or Whisper.
"""

import importlib.util
import unittest

# Needs the ML stack (full Docker image); skipped in light environments such as CI.
if importlib.util.find_spec('soundfile') is None:
    raise unittest.SkipTest('soundfile is not installed')

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
from django.test import SimpleTestCase

from core.streaming.local_engine import SAMPLE_RATE


class LocalStreamingEngineTest(SimpleTestCase):
    """Tests for LocalStreamingEngine with mocked components."""

    def _get_patches(self, mock_decoder_instance, mock_vad_instance):
        """Create patches for AudioDecoder and VoiceActivityDetector."""
        return (
            patch(
                'core.streaming.local_engine.AudioDecoder',
                return_value=mock_decoder_instance,
            ),
            patch(
                'core.streaming.local_engine.VoiceActivityDetector',
                return_value=mock_vad_instance,
            ),
        )

    def _make_mock_decoder(self):
        """Create a mock AudioDecoder with async methods."""
        decoder = MagicMock()
        decoder.start = AsyncMock()
        decoder.decode_chunk = AsyncMock(
            return_value=np.zeros(1600, dtype=np.float32),
        )
        decoder.flush = AsyncMock(
            return_value=np.array([], dtype=np.float32),
        )
        decoder.stop = AsyncMock()
        return decoder

    def _make_mock_vad(self):
        """Create a mock VoiceActivityDetector with sync methods."""
        vad = MagicMock()
        vad.process_pcm = MagicMock(return_value=[])
        vad.flush = MagicMock(return_value=None)
        return vad

    # ------------------------------------------------------------------
    # Test 1: start() initializes components
    # ------------------------------------------------------------------

    def test_start_initializes_components(self):
        """start() calls decoder.start() and sets _running=True."""
        asyncio.run(self._test_start_initializes_components_async())

    async def _test_start_initializes_components_async(self):
        from core.streaming.local_engine import LocalStreamingEngine

        mock_decoder = self._make_mock_decoder()
        mock_vad = self._make_mock_vad()
        on_transcript = AsyncMock()

        patch_decoder, patch_vad = self._get_patches(mock_decoder, mock_vad)
        with patch_decoder, patch_vad:
            engine = LocalStreamingEngine(
                language='cs', on_transcript=on_transcript, model_name='turbo',
            )
            self.assertFalse(engine._running)

            await engine.start()

            self.assertTrue(engine._running)
            mock_decoder.start.assert_awaited_once()

    # ------------------------------------------------------------------
    # Test 2: feed_audio() decodes and runs VAD
    # ------------------------------------------------------------------

    def test_feed_audio_decodes_and_runs_vad(self):
        """feed_audio() calls decoder.decode_chunk then vad.process_pcm."""
        asyncio.run(self._test_feed_audio_decodes_and_runs_vad_async())

    async def _test_feed_audio_decodes_and_runs_vad_async(self):
        from core.streaming.local_engine import LocalStreamingEngine

        pcm_data = np.ones(1600, dtype=np.float32) * 0.5
        mock_decoder = self._make_mock_decoder()
        mock_decoder.decode_chunk = AsyncMock(return_value=pcm_data)

        mock_vad = self._make_mock_vad()
        mock_vad.process_pcm = MagicMock(return_value=[])

        on_transcript = AsyncMock()

        patch_decoder, patch_vad = self._get_patches(mock_decoder, mock_vad)
        with patch_decoder, patch_vad:
            engine = LocalStreamingEngine(
                language='cs', on_transcript=on_transcript, model_name='turbo',
            )
            await engine.start()

            chunk = b'\x00' * 1024
            await engine.feed_audio(chunk)

            mock_decoder.decode_chunk.assert_awaited_once_with(chunk)
            mock_vad.process_pcm.assert_called_once()
            # Verify the PCM data passed to VAD matches what decoder returned
            passed_pcm = mock_vad.process_pcm.call_args[0][0]
            np.testing.assert_array_equal(passed_pcm, pcm_data)

    # ------------------------------------------------------------------
    # Test 3: VAD segment triggers transcription
    # ------------------------------------------------------------------

    def test_vad_segment_triggers_transcription(self):
        """When VAD returns a segment, _transcribe_sync is called and on_transcript fires."""
        asyncio.run(self._test_vad_segment_triggers_transcription_async())

    async def _test_vad_segment_triggers_transcription_async(self):
        from core.streaming.local_engine import LocalStreamingEngine

        # Create a 1-second speech segment
        speech_pcm = np.ones(SAMPLE_RATE, dtype=np.float32) * 0.5

        mock_decoder = self._make_mock_decoder()
        mock_decoder.decode_chunk = AsyncMock(return_value=speech_pcm)

        mock_vad = self._make_mock_vad()
        # VAD returns one completed speech segment
        mock_vad.process_pcm = MagicMock(return_value=[speech_pcm])

        on_transcript = AsyncMock()

        patch_decoder, patch_vad = self._get_patches(mock_decoder, mock_vad)
        with patch_decoder, patch_vad:
            engine = LocalStreamingEngine(
                language='cs', on_transcript=on_transcript, model_name='turbo',
            )
            await engine.start()

            # Mock _transcribe_sync to return a transcription result
            transcribe_result = {
                'text': 'Hello world',
                'words': [
                    {'word': 'Hello', 'start': 0.0, 'end': 0.4},
                    {'word': 'world', 'start': 0.5, 'end': 0.9},
                ],
            }
            with patch.object(
                engine, '_transcribe_sync', return_value=transcribe_result,
            ):
                await engine.feed_audio(b'\x00' * 1024)

            # on_transcript should have been called with a transcript_final message
            on_transcript.assert_awaited_once()
            msg = on_transcript.call_args[0][0]
            self.assertEqual(msg['type'], 'transcript_final')
            self.assertEqual(msg['text'], 'Hello world')
            self.assertTrue(msg['is_final'])
            self.assertEqual(msg['segment_index'], 0)
            self.assertAlmostEqual(msg['start'], 0.0, places=2)
            self.assertAlmostEqual(msg['end'], 1.0, places=2)

            # Segment should be stored
            self.assertEqual(len(engine.segments), 1)
            self.assertEqual(engine.segments[0]['text'], 'Hello world')

    # ------------------------------------------------------------------
    # Test 4: stop() returns all segments
    # ------------------------------------------------------------------

    def test_stop_returns_all_segments(self):
        """stop() flushes decoder and VAD, returns accumulated segments."""
        asyncio.run(self._test_stop_returns_all_segments_async())

    async def _test_stop_returns_all_segments_async(self):
        from core.streaming.local_engine import LocalStreamingEngine

        # Create speech segments
        speech_pcm_1 = np.ones(SAMPLE_RATE, dtype=np.float32) * 0.5
        remaining_pcm = np.ones(SAMPLE_RATE, dtype=np.float32) * 0.4

        mock_decoder = self._make_mock_decoder()
        mock_decoder.decode_chunk = AsyncMock(return_value=speech_pcm_1)
        # flush returns remaining audio
        mock_decoder.flush = AsyncMock(
            return_value=np.ones(800, dtype=np.float32) * 0.2,
        )

        mock_vad = self._make_mock_vad()
        # First feed_audio: VAD returns one segment
        # On stop flush: VAD.process_pcm returns nothing, VAD.flush returns remaining
        call_count = [0]

        def vad_process_side_effect(pcm):
            call_count[0] += 1
            if call_count[0] == 1:
                return [speech_pcm_1]
            return []

        mock_vad.process_pcm = MagicMock(side_effect=vad_process_side_effect)
        mock_vad.flush = MagicMock(return_value=remaining_pcm)

        on_transcript = AsyncMock()

        patch_decoder, patch_vad = self._get_patches(mock_decoder, mock_vad)
        with patch_decoder, patch_vad:
            engine = LocalStreamingEngine(
                language='cs', on_transcript=on_transcript, model_name='turbo',
            )
            await engine.start()

            transcribe_result = {
                'text': 'First segment',
                'words': [],
            }
            transcribe_result_2 = {
                'text': 'Remaining segment',
                'words': [],
            }

            with patch.object(
                engine,
                '_transcribe_sync',
                side_effect=[transcribe_result, transcribe_result_2],
            ):
                await engine.feed_audio(b'\x00' * 1024)
                result = await engine.stop()

            # Should have 2 segments: one from feed_audio, one from flush
            self.assertEqual(len(result), 2)
            self.assertEqual(result[0]['text'], 'First segment')
            self.assertEqual(result[1]['text'], 'Remaining segment')

            # Decoder flush and stop should have been called
            mock_decoder.flush.assert_awaited_once()
            mock_decoder.stop.assert_awaited_once()
            mock_vad.flush.assert_called_once()

            # Engine should no longer be running
            self.assertFalse(engine._running)

    # ------------------------------------------------------------------
    # Test 5: model name mapping (whisperx-large-v3 -> large-v3)
    # ------------------------------------------------------------------

    def test_model_name_mapping(self):
        """whisperx-large-v3 is mapped to large-v3 for faster-whisper."""
        asyncio.run(self._test_model_name_mapping_async())

    async def _test_model_name_mapping_async(self):
        from core.streaming.local_engine import LocalStreamingEngine

        mock_decoder = self._make_mock_decoder()
        mock_vad = self._make_mock_vad()
        on_transcript = AsyncMock()

        patch_decoder, patch_vad = self._get_patches(mock_decoder, mock_vad)
        with patch_decoder, patch_vad:
            engine = LocalStreamingEngine(
                language='cs', on_transcript=on_transcript,
                model_name='whisperx-large-v3',
            )
            self.assertEqual(engine.model_name, 'large-v3')

            # Regular model names pass through unchanged
            engine2 = LocalStreamingEngine(
                language='cs', on_transcript=on_transcript,
                model_name='turbo',
            )
            self.assertEqual(engine2.model_name, 'turbo')

    # ------------------------------------------------------------------
    # Test 6: BrokenPipeError sends error to client
    # ------------------------------------------------------------------

    def test_broken_pipe_sends_error(self):
        """BrokenPipeError in feed_audio sends error notification via on_transcript."""
        asyncio.run(self._test_broken_pipe_sends_error_async())

    async def _test_broken_pipe_sends_error_async(self):
        from core.streaming.local_engine import LocalStreamingEngine

        mock_decoder = self._make_mock_decoder()
        mock_decoder.decode_chunk = AsyncMock(
            side_effect=BrokenPipeError('ffmpeg pipe broken'),
        )
        mock_vad = self._make_mock_vad()
        on_transcript = AsyncMock()

        patch_decoder, patch_vad = self._get_patches(mock_decoder, mock_vad)
        with patch_decoder, patch_vad:
            engine = LocalStreamingEngine(
                language='cs', on_transcript=on_transcript, model_name='turbo',
            )
            await engine.start()
            self.assertTrue(engine._running)

            await engine.feed_audio(b'\x00' * 1024)

            # Engine should have stopped
            self.assertFalse(engine._running)

            # Error notification should have been sent
            on_transcript.assert_awaited_once()
            msg = on_transcript.call_args[0][0]
            self.assertEqual(msg['type'], 'error')
            self.assertFalse(msg['recoverable'])

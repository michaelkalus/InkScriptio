"""Local streaming engine using AudioDecoder + VoiceActivityDetector + faster-whisper.

Receives WebM/Opus audio chunks from the WebSocket consumer, decodes them
to PCM via ffmpeg, segments speech using Silero-VAD, and transcribes each
speech segment with faster-whisper.
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile

import numpy as np
import soundfile as sf

from .audio_decoder import AudioDecoder
from .base import StreamingEngine
from .live_models import loaded_model_name
from .vad import VoiceActivityDetector

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000

class LocalStreamingEngine(StreamingEngine):
    """Local faster-whisper streaming via AudioDecoder + VAD pipeline."""

    def __init__(self, language: str, on_transcript, model_name: str = 'turbo'):
        super().__init__(language, on_transcript)
        self.model_name = loaded_model_name(model_name)
        self.segments: list[dict] = []
        self.segment_index = 0
        self._running = False
        self._total_decoded_seconds = 0.0

        self._chunks_fed: int = 0
        self._decoder = AudioDecoder()
        self._vad = VoiceActivityDetector()

    async def start(self):
        """Initialize the decoder and prepare for audio input."""
        self._running = True
        await self._decoder.start()
        logger.info(
            '[InkScriptio] Local streaming engine started (model=%s)',
            self.model_name,
        )

    async def feed_audio(self, chunk: bytes):
        """Feed a WebM/Opus audio chunk through the decode -> VAD -> transcribe pipeline."""
        if not self._running:
            return

        self._chunks_fed += 1

        try:
            pcm = await self._decoder.decode_chunk(chunk)
        except BrokenPipeError:
            logger.warning('[InkScriptio] AudioDecoder ffmpeg pipe broken, stopping engine')
            self._running = False
            try:
                await self.on_transcript({
                    'type': 'error',
                    'message': 'Audio decoder stopped unexpectedly',
                    'recoverable': False,
                })
            except Exception:
                pass
            return

        if len(pcm) == 0:
            if self._chunks_fed % 20 == 0:
                logger.debug(
                    '[InkScriptio] LocalEngine: chunk #%d produced empty PCM (total decoded=%.2fs)',
                    self._chunks_fed, self._total_decoded_seconds,
                )
            return

        self._total_decoded_seconds += len(pcm) / SAMPLE_RATE

        completed_segments = self._vad.process_pcm(pcm)
        if completed_segments:
            logger.info(
                '[InkScriptio] LocalEngine: VAD produced %d segment(s) at chunk #%d (decoded=%.2fs)',
                len(completed_segments), self._chunks_fed, self._total_decoded_seconds,
            )
        for speech_pcm in completed_segments:
            await self._handle_speech_segment(speech_pcm)

    async def _handle_speech_segment(self, speech_pcm: np.ndarray):
        """Transcribe a single VAD speech segment and emit a transcript_final message."""
        segment_duration = len(speech_pcm) / SAMPLE_RATE
        # Use wall-clock audio time for timestamps (includes silence gaps)
        segment_end = self._total_decoded_seconds
        segment_start = max(0.0, segment_end - segment_duration)

        logger.info(
            '[InkScriptio] LocalEngine: transcribing segment start=%.2f end=%.2f duration=%.2fs',
            segment_start, segment_end, segment_duration,
        )

        try:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                None, self._transcribe_sync, speech_pcm,
            )

            if result and result.get('text'):
                text = result['text']
                logger.info(
                    '[InkScriptio] LocalEngine: transcription result: "%.80s" (len=%d)',
                    text, len(text),
                )
                self.segments.append({
                    'text': text,
                    'start': round(segment_start, 2),
                    'end': round(segment_end, 2),
                    'segment_index': self.segment_index,
                })
                self.segment_index += 1

                await self.on_transcript({
                    'type': 'transcript_final',
                    'text': text,
                    'is_final': True,
                    'start': round(segment_start, 2),
                    'end': round(segment_end, 2),
                    'segment_index': self.segment_index - 1,
                })
            else:
                logger.debug(
                    '[InkScriptio] LocalEngine: empty transcription for segment %.2f-%.2fs',
                    segment_start, segment_end,
                )

        except Exception as e:
            logger.error('[InkScriptio] Local streaming transcription error: %s', e, exc_info=True)

    def _transcribe_sync(self, speech_pcm: np.ndarray) -> dict:
        """Run faster-whisper transcription on a speech segment (blocking).

        Writes the PCM to a temporary WAV file, transcribes it, and returns
        a dict with 'text' and 'words' keys.
        """
        temp_path = None
        try:
            from core.tasks import get_whisper_model

            # Write PCM to temporary WAV file
            with tempfile.NamedTemporaryFile(
                suffix='.wav', delete=False,
            ) as f:
                temp_path = f.name
                sf.write(f, speech_pcm, SAMPLE_RATE, format='WAV')

            model = get_whisper_model(self.model_name)
            segments_gen, _info = model.transcribe(
                temp_path,
                language=self.language,
                beam_size=1,
                best_of=1,
                word_timestamps=True,
                vad_filter=False,
            )

            text_parts = []
            words_list = []

            for seg in segments_gen:
                text_parts.append(seg.text.strip())
                if hasattr(seg, 'words') and seg.words:
                    for w in seg.words:
                        words_list.append({
                            'word': w.word,
                            'start': w.start,
                            'end': w.end,
                        })

            return {
                'text': ' '.join(text_parts),
                'words': words_list,
            }

        except Exception as e:
            logger.error('[InkScriptio] Local transcription sync error: %s', e, exc_info=True)
            return {'text': '', 'words': []}

        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass

    async def abort(self) -> list[dict]:
        """Stop at once: buffered speech is discarded, never transcribed or sent."""
        self._running = False
        await self._decoder.stop()
        logger.info('[InkScriptio] Local streaming aborted.')
        return self.segments

    async def stop(self) -> list[dict]:
        """Stop the engine, flush remaining audio, and return all segments."""
        self._running = False

        # Flush remaining audio from decoder
        remaining_pcm = await self._decoder.flush()
        if len(remaining_pcm) > 0:
            self._total_decoded_seconds += len(remaining_pcm) / SAMPLE_RATE
            completed_segments = self._vad.process_pcm(remaining_pcm)
            for speech_pcm in completed_segments:
                await self._handle_speech_segment(speech_pcm)

        # Flush any speech still buffered in VAD
        last_speech = self._vad.flush()
        if last_speech is not None:
            await self._handle_speech_segment(last_speech)

        await self._decoder.stop()

        logger.info(
            '[InkScriptio] Local streaming stopped. %d segments.',
            len(self.segments),
        )
        return self.segments

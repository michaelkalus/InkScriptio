import asyncio
import logging
import os
import tempfile
import time

from .base import StreamingEngine

logger = logging.getLogger(__name__)

TRANSCRIBE_INTERVAL_SECONDS = 3.0


class LocalStreamingEngine(StreamingEngine):
    """Local faster-whisper streaming via sliding window."""

    def __init__(self, language: str, on_transcript, model_name: str = 'large-v3'):
        super().__init__(language, on_transcript)
        self.model_name = model_name
        self.audio_buffer = b''
        self.segments = []
        self.segment_index = 0
        self._last_transcribe_time = 0
        self._previous_text = ''
        self._running = False

    async def start(self):
        self._running = True
        self._last_transcribe_time = time.time()
        logger.info(f'[Inkscriptio] Local streaming engine started (model={self.model_name})')

    async def feed_audio(self, chunk: bytes):
        self.audio_buffer += chunk
        now = time.time()
        if now - self._last_transcribe_time >= TRANSCRIBE_INTERVAL_SECONDS:
            self._last_transcribe_time = now
            await self._transcribe_buffer()

    async def _transcribe_buffer(self):
        if not self.audio_buffer:
            return

        buffer_copy = self.audio_buffer

        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, self._transcribe_sync, buffer_copy)

            if result and result != self._previous_text:
                new_text = result[len(self._previous_text):].strip()
                if new_text:
                    self.segments.append({
                        'text': new_text,
                        'start': None,
                        'end': None,
                        'segment_index': self.segment_index,
                    })
                    self.segment_index += 1

                    await self.on_transcript({
                        'type': 'transcript_final',
                        'text': new_text,
                        'is_final': True,
                        'start': None,
                        'end': None,
                        'segment_index': self.segment_index - 1,
                    })

                self._previous_text = result

        except Exception as e:
            logger.error(f'[Inkscriptio] Local streaming transcription error: {e}')

    def _transcribe_sync(self, audio_data: bytes) -> str:
        try:
            from core.tasks import get_whisper_model

            with tempfile.NamedTemporaryFile(suffix='.webm', delete=False) as f:
                f.write(audio_data)
                temp_path = f.name

            try:
                model = get_whisper_model(self.model_name)
                segments, _info = model.transcribe(
                    temp_path,
                    language=self.language,
                    beam_size=1,
                    best_of=1,
                )
                text_parts = [seg.text.strip() for seg in segments]
                return ' '.join(text_parts)
            finally:
                os.unlink(temp_path)

        except Exception as e:
            logger.error(f'[Inkscriptio] Local transcription sync error: {e}')
            return ''

    async def stop(self) -> list[dict]:
        self._running = False
        if self.audio_buffer:
            await self._transcribe_buffer()
        logger.info(f'[Inkscriptio] Local streaming stopped. {len(self.segments)} segments.')
        return self.segments

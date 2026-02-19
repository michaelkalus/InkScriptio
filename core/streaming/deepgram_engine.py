import asyncio
import logging
import os

from .base import StreamingEngine

logger = logging.getLogger(__name__)


class DeepgramStreamingEngine(StreamingEngine):
    """Proxy to Deepgram live transcription WebSocket API."""

    def __init__(self, language: str, on_transcript):
        super().__init__(language, on_transcript)
        self.segments = []
        self.segment_index = 0
        self.dg_connection = None
        self._started = False

    async def start(self):
        api_key = os.getenv('DEEPGRAM_API_KEY', '')
        if not api_key:
            raise Exception('DEEPGRAM_API_KEY is not configured')

        region = os.getenv('DEEPGRAM_REGION', 'eu')

        from deepgram import DeepgramClient, LiveTranscriptionEvents, LiveOptions

        config = {}
        if region == 'eu':
            config['url'] = 'https://api.eu.deepgram.com'

        client = DeepgramClient(api_key, config)

        options = LiveOptions(
            model='nova-3',
            language=self.language or None,
            smart_format=True,
            punctuate=True,
            interim_results=True,
            utterance_end_ms=1000,
            vad_events=True,
            encoding='linear16',
            sample_rate=16000,
            channels=1,
        )

        self.dg_connection = client.listen.asynclive.v('1')

        self.dg_connection.on(LiveTranscriptionEvents.Transcript, self._on_transcript)
        self.dg_connection.on(LiveTranscriptionEvents.Error, self._on_error)
        self.dg_connection.on(LiveTranscriptionEvents.UtteranceEnd, self._on_utterance_end)

        await self.dg_connection.start(options)
        self._started = True
        logger.info('[Inkscriptio] Deepgram streaming connection opened')

    async def _on_transcript(self, _self, result, **kwargs):
        try:
            channel = result.channel
            alt = channel.alternatives[0] if channel.alternatives else None
            if not alt or not alt.transcript:
                return

            is_final = result.is_final
            text = alt.transcript.strip()

            if is_final:
                start_time = round(result.start, 2) if hasattr(result, 'start') else None
                end_time = round(result.start + result.duration, 2) if hasattr(result, 'start') and hasattr(result, 'duration') else None
                self.segments.append({
                    'start': start_time,
                    'end': end_time,
                    'text': text,
                    'segment_index': self.segment_index,
                })
                self.segment_index += 1

            await self.on_transcript({
                'type': 'transcript_final' if is_final else 'transcript_partial',
                'text': text,
                'is_final': is_final,
                'start': round(result.start, 2) if hasattr(result, 'start') else None,
                'end': round(result.start + result.duration, 2) if hasattr(result, 'start') and hasattr(result, 'duration') else None,
                'segment_index': self.segment_index - 1 if is_final else None,
            })
        except Exception as e:
            logger.error(f'[Inkscriptio] Deepgram transcript handler error: {e}')

    async def _on_error(self, _self, error, **kwargs):
        logger.error(f'[Inkscriptio] Deepgram streaming error: {error}')

    async def _on_utterance_end(self, _self, utterance_end, **kwargs):
        pass

    async def feed_audio(self, chunk: bytes):
        if self.dg_connection and self._started:
            await self.dg_connection.send(chunk)

    async def stop(self) -> list[dict]:
        if self.dg_connection and self._started:
            await self.dg_connection.finish()
            self._started = False
            logger.info(f'[Inkscriptio] Deepgram streaming closed. {len(self.segments)} segments.')
        return self.segments

import asyncio
import logging
import os

from .base import StreamingEngine

logger = logging.getLogger(__name__)

# Model name mapping for local_engine compatibility is not needed here;
# Deepgram always uses its own model names (e.g. 'nova-3').

# Map of faster-whisper model names passed from the browser to the
# actual model identifier that the local_engine uses.  Deepgram engine
# does NOT need this, but it is kept here for reference.

class DeepgramStreamingEngine(StreamingEngine):
    """Proxy to Deepgram live transcription WebSocket API (SDK 5.x)."""

    def __init__(self, language: str, on_transcript):
        super().__init__(language, on_transcript)
        self.segments = []
        self.segment_index = 0
        self._socket = None
        self._context_manager = None
        self._listen_task = None
        self._started = False

    async def start(self):
        api_key = os.getenv('DEEPGRAM_API_KEY', '')
        if not api_key:
            raise Exception('DEEPGRAM_API_KEY is not configured')

        region = os.getenv('DEEPGRAM_REGION', 'eu')

        from deepgram import AsyncDeepgramClient, DeepgramClientEnvironment
        from deepgram.core.events import EventType

        if region == 'eu':
            env = DeepgramClientEnvironment(
                base='https://api.eu.deepgram.com',
                production='wss://api.eu.deepgram.com',
                agent='wss://agent.deepgram.com',
            )
            client = AsyncDeepgramClient(api_key=api_key, environment=env)
        else:
            client = AsyncDeepgramClient(api_key=api_key)

        connect_kwargs = {
            'model': 'nova-3',
            'smart_format': 'true',
            'punctuate': 'true',
            'interim_results': 'true',
            'utterance_end_ms': '1000',
            'vad_events': 'true',
            'mip_opt_out': 'true',
        }
        if self.language:
            connect_kwargs['language'] = self.language

        # Enter the async context manager manually — the connection lives
        # across start() / feed_audio() / stop() calls.
        try:
            self._context_manager = client.listen.v1.connect(**connect_kwargs)
            self._socket = await self._context_manager.__aenter__()
        except Exception as e:
            logger.error(f'[InkScriptio] Deepgram connection failed: {type(e).__name__}: {e}', exc_info=True)
            raise

        self._socket.on(EventType.MESSAGE, self._on_message)
        self._socket.on(EventType.ERROR, self._on_error)

        # start_listening() runs the receive loop until the connection closes.
        self._listen_task = asyncio.create_task(self._run_listen_loop())
        self._started = True
        logger.info('[InkScriptio] Deepgram streaming connection opened')

    async def _run_listen_loop(self):
        """Background task that drives the WebSocket receive loop."""
        try:
            await self._socket.start_listening()
        except Exception as e:
            logger.warning('[InkScriptio] Deepgram listen loop ended: %s', e)

    async def _on_message(self, message, **kwargs):
        try:
            from deepgram.extensions.types.sockets import ListenV1ResultsEvent

            if not isinstance(message, ListenV1ResultsEvent):
                return

            channel = message.channel
            alt = channel.alternatives[0] if channel.alternatives else None
            if not alt or not alt.transcript:
                return

            is_final = bool(message.is_final)
            text = alt.transcript.strip()

            if is_final:
                start_time = round(message.start, 2) if hasattr(message, 'start') else None
                duration = getattr(message, 'duration', 0)
                end_time = round(message.start + duration, 2) if hasattr(message, 'start') else None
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
                'start': round(message.start, 2) if hasattr(message, 'start') else None,
                'end': round(message.start + getattr(message, 'duration', 0), 2) if hasattr(message, 'start') else None,
                'segment_index': self.segment_index - 1 if is_final else None,
            })
        except Exception as e:
            logger.error('[InkScriptio] Deepgram message handler error: %s', e)

    async def _on_error(self, error, **kwargs):
        logger.error('[InkScriptio] Deepgram streaming error: %s', error)

    async def feed_audio(self, chunk: bytes):
        if self._socket and self._started:
            await self._socket.send_media(chunk)

    async def abort(self) -> list[dict]:
        """Close at once, without CloseStream and without waiting for final results.

        Used when the session is ended by policy: the results would be dropped.
        """
        if self._socket and self._started:
            self._started = False
            if self._listen_task:
                self._listen_task.cancel()
                try:
                    await self._listen_task
                except (asyncio.CancelledError, Exception):
                    pass
            if self._context_manager:
                try:
                    await self._context_manager.__aexit__(None, None, None)
                except Exception as e:
                    logger.warning('[InkScriptio] Error closing Deepgram context: %s', type(e).__name__)
            logger.info('[InkScriptio] Deepgram streaming aborted.')
        return self.segments

    async def stop(self) -> list[dict]:
        if self._socket and self._started:
            self._started = False
            try:
                from deepgram.extensions.types.sockets import ListenV1ControlMessage
                await self._socket.send_control(
                    ListenV1ControlMessage(type='CloseStream'),
                )
            except Exception as e:
                logger.warning('[InkScriptio] Error sending CloseStream: %s', e)

            # Wait for listen loop to finish (server sends final results then closes)
            if self._listen_task:
                try:
                    await asyncio.wait_for(self._listen_task, timeout=5.0)
                except (asyncio.TimeoutError, Exception):
                    self._listen_task.cancel()
                    try:
                        await self._listen_task
                    except (asyncio.CancelledError, Exception):
                        pass

            # Exit the context manager (closes the underlying WebSocket)
            if self._context_manager:
                try:
                    await self._context_manager.__aexit__(None, None, None)
                except Exception as e:
                    logger.warning('[InkScriptio] Error closing Deepgram context: %s', e)

            logger.info(
                '[InkScriptio] Deepgram streaming closed. %d segments.',
                len(self.segments),
            )
        return self.segments

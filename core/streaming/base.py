from abc import ABC, abstractmethod
from typing import Callable


class StreamingEngine(ABC):
    """Abstract base for real-time transcription engines."""

    def __init__(self, language: str, on_transcript: Callable):
        self.language = language
        self.on_transcript = on_transcript

    @abstractmethod
    async def start(self):
        """Initialize the engine and prepare for audio input."""
        ...

    @abstractmethod
    async def feed_audio(self, chunk: bytes):
        """Feed an audio chunk to the engine."""
        ...

    @abstractmethod
    async def stop(self) -> list[dict]:
        """Stop the engine and return all final segments."""
        ...

    async def abort(self) -> list[dict]:
        """Stop at once when the results will be thrown away.

        Engines that wait for final results in stop() override this; the
        default is a normal stop.
        """
        return await self.stop()

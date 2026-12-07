"""Async ffmpeg subprocess wrapper for WebM/Opus -> PCM float32 decoding.

Receives WebM/Opus audio chunks from the WebSocket consumer and produces
raw PCM float32 @ 16 kHz mono suitable for the VoiceActivityDetector.

Uses an ffmpeg subprocess with piped stdin/stdout instead of PyAV, because
PyAV cannot handle a growing WebM BytesIO (it needs a seekable container
with a finalized header).
"""

from __future__ import annotations

import asyncio
import logging

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000


def pcm_bytes_to_float32(pcm_bytes: bytes) -> np.ndarray:
    """Convert raw int16 little-endian PCM bytes to float32 in [-1.0, 1.0].

    Empty input returns an empty float32 array.
    """
    if not pcm_bytes:
        return np.array([], dtype=np.float32)
    samples = np.frombuffer(pcm_bytes, dtype=np.int16)
    return samples.astype(np.float32) / 32768.0


class AudioDecoder:
    """Async ffmpeg subprocess that decodes WebM/Opus chunks to PCM float32.

    Usage::

        decoder = AudioDecoder()
        await decoder.start()
        for chunk in webm_chunks:
            pcm = await decoder.decode_chunk(chunk)
            # pcm is np.ndarray float32 @ 16 kHz mono
        remaining = await decoder.flush()
        # remaining is the final PCM after EOF
    """

    def __init__(self) -> None:
        self._process: asyncio.subprocess.Process | None = None
        self._total_samples_decoded: int = 0
        self._chunks_received: int = 0

    @property
    def elapsed_seconds(self) -> float:
        """Total audio duration decoded so far, in seconds."""
        return self._total_samples_decoded / SAMPLE_RATE

    async def start(self) -> None:
        """Start the ffmpeg subprocess.

        ffmpeg reads WebM/Opus from stdin and writes raw s16le PCM
        (16 kHz, mono) to stdout.
        """
        self._process = await asyncio.create_subprocess_exec(
            'ffmpeg',
            '-hide_banner',
            '-loglevel', 'error',
            '-i', 'pipe:0',
            '-f', 's16le',
            '-acodec', 'pcm_s16le',
            '-ar', str(SAMPLE_RATE),
            '-ac', '1',
            'pipe:1',
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        logger.debug('[InkScriptio] AudioDecoder: ffmpeg subprocess started (pid=%s)', self._process.pid)

    async def decode_chunk(self, webm_chunk: bytes) -> np.ndarray:
        """Write a WebM chunk to ffmpeg stdin and read available PCM output.

        Returns a float32 numpy array of decoded samples (may be empty if
        ffmpeg hasn't produced output yet for this chunk).
        """
        if self._process is None or self._process.stdin is None:
            raise RuntimeError('AudioDecoder not started — call start() first')

        self._chunks_received += 1

        # Feed chunk to ffmpeg
        try:
            self._process.stdin.write(webm_chunk)
            await self._process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            stderr_output = await self._read_stderr()
            logger.warning(
                '[InkScriptio] AudioDecoder: ffmpeg pipe broken after %d chunks, stderr: %s',
                self._chunks_received, stderr_output or '(empty)',
            )
            raise BrokenPipeError('ffmpeg process exited unexpectedly')

        # Read whatever PCM is available (non-blocking, 50 ms timeout)
        pcm_bytes = await self._read_available(timeout=0.05)
        pcm = pcm_bytes_to_float32(pcm_bytes)
        self._total_samples_decoded += len(pcm)

        if self._chunks_received % 20 == 0:
            logger.debug(
                '[InkScriptio] AudioDecoder: chunk #%d, decoded %.2fs, PCM samples=%d',
                self._chunks_received, self.elapsed_seconds, len(pcm),
            )

        return pcm

    async def flush(self) -> np.ndarray:
        """Close ffmpeg stdin (send EOF) and read all remaining PCM output.

        Waits up to 5 seconds for ffmpeg to finish processing, then returns
        the remaining decoded audio.
        """
        if self._process is None:
            return np.array([], dtype=np.float32)

        # Close stdin to signal EOF to ffmpeg
        if self._process.stdin is not None and not self._process.stdin.is_closing():
            self._process.stdin.close()
            try:
                await self._process.stdin.wait_closed()
            except (BrokenPipeError, ConnectionResetError):
                pass

        # Read all remaining stdout (ffmpeg will flush and exit)
        pcm_bytes = b''
        if self._process.stdout is not None:
            try:
                remaining = await asyncio.wait_for(
                    self._process.stdout.read(),
                    timeout=5.0,
                )
                pcm_bytes = remaining
            except asyncio.TimeoutError:
                logger.warning('[InkScriptio] AudioDecoder: flush timed out reading remaining PCM')

        # Wait for the process to exit
        try:
            await asyncio.wait_for(self._process.wait(), timeout=5.0)
        except asyncio.TimeoutError:
            logger.warning('[InkScriptio] AudioDecoder: ffmpeg did not exit within timeout, killing')
            self._process.kill()
            await self._process.wait()

        pcm = pcm_bytes_to_float32(pcm_bytes)
        self._total_samples_decoded += len(pcm)

        logger.debug(
            '[InkScriptio] AudioDecoder: flushed, total decoded %.2fs',
            self.elapsed_seconds,
        )
        self._process = None
        return pcm

    async def stop(self) -> None:
        """Kill the ffmpeg subprocess immediately."""
        if self._process is None:
            return
        try:
            self._process.kill()
        except ProcessLookupError:
            pass  # Already exited
        try:
            await asyncio.wait_for(self._process.wait(), timeout=2.0)
        except asyncio.TimeoutError:
            pass
        self._process = None
        logger.debug('[InkScriptio] AudioDecoder: stopped')

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _read_stderr(self) -> str:
        """Drain ffmpeg stderr (non-blocking, 0.5s timeout).

        Returns the decoded stderr content, or an empty string if nothing
        is available or the process has no stderr pipe.
        """
        if self._process is None or self._process.stderr is None:
            return ''
        try:
            data = await asyncio.wait_for(
                self._process.stderr.read(4096),
                timeout=0.5,
            )
            return data.decode('utf-8', errors='replace').strip()
        except asyncio.TimeoutError:
            return ''

    async def _read_available(self, timeout: float = 0.05) -> bytes:
        """Read whatever PCM bytes are available on ffmpeg stdout.

        Drains all available data using a short timeout so we don't block
        the event loop waiting for data that ffmpeg hasn't produced yet.
        """
        if self._process is None or self._process.stdout is None:
            return b''
        chunks: list[bytes] = []
        read_timeout = timeout
        try:
            while True:
                data = await asyncio.wait_for(
                    self._process.stdout.read(65536),
                    timeout=read_timeout,
                )
                if not data:
                    break
                chunks.append(data)
                # Subsequent reads: quick check for more buffered data
                read_timeout = 0.001
        except asyncio.TimeoutError:
            pass
        return b''.join(chunks)

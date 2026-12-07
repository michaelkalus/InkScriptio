"""Voice Activity Detection wrapper around Silero-VAD.

Segments streaming PCM audio into speech chunks using a simple
state machine: silence -> speech -> silence (with redemption window).
"""

from __future__ import annotations

import logging

import numpy as np
import torch

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
VAD_THRESHOLD = 0.5          # speech probability threshold
VAD_REDEMPTION_MS = 400      # silence duration (ms) to close a segment
VAD_MIN_SEGMENT_S = 0.5      # discard segments shorter than this
VAD_MAX_SEGMENT_S = 15.0     # force-split long monologues
VAD_FRAME_SIZE = 512          # Silero requires 512 samples @ 16 kHz (32 ms)
SAMPLE_RATE = 16000


class VoiceActivityDetector:
    """Silero-VAD wrapper that converts PCM float32 audio into speech segments.

    Usage::

        vad = VoiceActivityDetector()
        for pcm_chunk in audio_stream:
            segments = vad.process_pcm(pcm_chunk)
            for seg in segments:
                transcribe(seg)
        remaining = vad.flush()
        if remaining is not None:
            transcribe(remaining)
    """

    def __init__(
        self,
        threshold: float = VAD_THRESHOLD,
        redemption_ms: int = VAD_REDEMPTION_MS,
        min_segment_s: float = VAD_MIN_SEGMENT_S,
        max_segment_s: float = VAD_MAX_SEGMENT_S,
    ) -> None:
        self.threshold = threshold
        self.redemption_s = redemption_ms / 1000.0
        self.min_segment_s = min_segment_s
        self.max_segment_s = max_segment_s

        self._model = self._load_model()
        self._reset_state()

    # ------------------------------------------------------------------
    # Model loading
    # ------------------------------------------------------------------

    @staticmethod
    def _load_model():
        """Load Silero-VAD via torch.hub (downloaded/cached automatically)."""
        torch.set_num_threads(1)
        model, _utils = torch.hub.load(
            'snakers4/silero-vad', 'silero_vad', trust_repo=True,
        )
        logger.info('[InkScriptio] Silero-VAD model loaded')
        return model

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def process_pcm(self, pcm: np.ndarray) -> list[np.ndarray]:
        """Process PCM float32 audio and return completed speech segments.

        *pcm* can be any length; it will be split into VAD_FRAME_SIZE
        frames internally.  Leftover samples (< one frame) are buffered.

        Returns a list of numpy arrays, each containing one speech segment.
        """
        # Prepend any leftover samples from previous call
        if self._leftover is not None:
            pcm = np.concatenate([self._leftover, pcm])
            self._leftover = None

        completed: list[np.ndarray] = []
        n_samples = len(pcm)
        pos = 0

        while pos + VAD_FRAME_SIZE <= n_samples:
            frame = pcm[pos : pos + VAD_FRAME_SIZE]
            pos += VAD_FRAME_SIZE
            self._total_frames_processed += 1
            completed.extend(self._process_frame(frame))

        # Buffer remaining samples that don't fill a complete frame
        if pos < n_samples:
            self._leftover = pcm[pos:]

        if self._total_frames_processed % 500 == 0 and self._total_frames_processed > 0:
            logger.debug(
                '[InkScriptio] VAD: frames=%d, audio=%.2fs, segments_emitted=%d, in_speech=%s',
                self._total_frames_processed,
                self._total_frames_processed * VAD_FRAME_SIZE / SAMPLE_RATE,
                self._segments_emitted,
                self._in_speech,
            )

        for seg in completed:
            self._segments_emitted += 1
            logger.info(
                '[InkScriptio] VAD: segment #%d completed, duration=%.2fs, samples=%d',
                self._segments_emitted, len(seg) / SAMPLE_RATE, len(seg),
            )

        return completed

    def flush(self) -> np.ndarray | None:
        """Emit any remaining buffered speech.

        Call this when the audio stream ends.  Returns ``None`` if there
        is no buffered speech (or it's shorter than *min_segment_s*).
        """
        if self._in_speech and self._segment_buf:
            segment = np.concatenate(self._segment_buf)
            speech_duration = self._speech_duration
            self._segment_buf = []
            self._in_speech = False
            self._speech_duration = 0.0
            self._segment_duration = 0.0
            if speech_duration >= self.min_segment_s:
                return segment
        return None

    def reset(self) -> None:
        """Reset all internal state including the model's hidden states."""
        self._model.reset_states()
        self._reset_state()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _reset_state(self) -> None:
        self._in_speech = False
        self._segment_buf: list[np.ndarray] = []
        self._segment_duration = 0.0      # total seconds in current segment
        self._speech_duration = 0.0       # seconds of speech-only in current segment
        self._silence_duration = 0.0      # seconds of silence since last speech frame
        self._leftover: np.ndarray | None = None
        self._total_frames_processed: int = 0
        self._segments_emitted: int = 0

    def _process_frame(self, frame: np.ndarray) -> list[np.ndarray]:
        """Process a single VAD_FRAME_SIZE frame.  Returns 0 or 1 segments."""
        tensor = torch.from_numpy(frame)
        prob = self._model(tensor, SAMPLE_RATE).item()
        frame_duration = VAD_FRAME_SIZE / SAMPLE_RATE
        is_speech = prob > self.threshold

        completed: list[np.ndarray] = []

        if is_speech:
            if not self._in_speech:
                # Silence -> Speech transition
                logger.info(
                    '[InkScriptio] VAD: speech start at frame %d (%.2fs)',
                    self._total_frames_processed,
                    self._total_frames_processed * VAD_FRAME_SIZE / SAMPLE_RATE,
                )
                self._in_speech = True
                self._segment_buf = []
                self._segment_duration = 0.0
                self._speech_duration = 0.0

            self._silence_duration = 0.0
            self._segment_buf.append(frame)
            self._segment_duration += frame_duration
            self._speech_duration += frame_duration

            # Force-split if segment exceeds max duration
            if self._segment_duration >= self.max_segment_s:
                segment = np.concatenate(self._segment_buf)
                self._segment_buf = []
                self._segment_duration = 0.0
                self._speech_duration = 0.0
                self._silence_duration = 0.0
                if len(segment) / SAMPLE_RATE >= self.min_segment_s:
                    completed.append(segment)

        elif self._in_speech:
            # We're in speech state but this frame is silence
            self._segment_buf.append(frame)
            self._segment_duration += frame_duration
            self._silence_duration += frame_duration

            if self._silence_duration >= self.redemption_s:
                # Enough silence to close the segment
                segment = np.concatenate(self._segment_buf)
                self._segment_buf = []
                self._in_speech = False
                speech_duration = self._speech_duration
                self._segment_duration = 0.0
                self._speech_duration = 0.0
                self._silence_duration = 0.0
                if speech_duration >= self.min_segment_s:
                    completed.append(segment)

            # Also force-split during trailing silence if too long
            elif self._segment_duration >= self.max_segment_s:
                segment = np.concatenate(self._segment_buf)
                self._segment_buf = []
                self._in_speech = False
                speech_duration = self._speech_duration
                self._segment_duration = 0.0
                self._speech_duration = 0.0
                self._silence_duration = 0.0
                if speech_duration >= self.min_segment_s:
                    completed.append(segment)

        return completed

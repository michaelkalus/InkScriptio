"""
Apple Silicon (macOS) backend for local transcription.

Docker on macOS has no access to the Metal GPU, so on a Mac the local worker
runs natively (see docs/macos.md) with WHISPER_DEVICE=mps:

- Whisper models run through mlx-whisper (MLX on the Metal GPU), on the speech
  windows found by the Silero detector, like WhisperX on Linux. faster-whisper /
  CTranslate2 only offers an experimental MPS backend that crashes on longer audio
  (IndexError) and is slower than CPU, so it is not used.
- Parakeet TDT 0.6B v3 runs through parakeet-mlx (MLX port of the NeMo model).
- Phonon 2.5 runs in a separate process on the CPU, where it is faster and needs far
  less memory than on MLX (core/phonon.py); optional, see scripts/setup_phonon.sh.
- Pyannote diarization runs through PyTorch MPS (run_diarization_only()).
- Canary and Qwen3-ASR have no MLX port here and are not offered on macOS.

Measured on a MacBook Pro M2 Pro 16 GB (3 min Czech meeting, model load included):
Parakeet 4.7 s, Whisper large-v3-turbo 18 s, Whisper large-v3 39 s, faster-whisper
turbo on CPU 62 s; pyannote diarization 15 s on MPS vs 129 s on CPU.

The web container decides which models to offer via LOCAL_WORKER_PLATFORM=macos,
because it runs in Docker (Linux, CPU) while the worker runs natively.

ML libraries are imported lazily so this module is safe to import in the web
process, which does not have mlx installed.
"""
import gc
import logging
import os

from django.conf import settings

from core import phonon

logger = logging.getLogger(__name__)

PARAKEET_MODEL = 'nvidia-parakeet'
PHONON_MODEL = phonon.MODEL_KEY
WHISPERX_MODEL = 'whisperx-large-v3'

# UI model key -> MLX model repository on Hugging Face
MLX_WHISPER_REPOS = {
    'tiny': 'mlx-community/whisper-tiny',
    'base': 'mlx-community/whisper-base-mlx',
    'small': 'mlx-community/whisper-small-mlx',
    'medium': 'mlx-community/whisper-medium-mlx',
    'large-v3': 'mlx-community/whisper-large-v3-mlx',
    'turbo': 'mlx-community/whisper-large-v3-turbo',
    # WhisperX on macOS = MLX Whisper large-v3 + pyannote diarization on MPS
    WHISPERX_MODEL: 'mlx-community/whisper-large-v3-mlx',
}
PARAKEET_MLX_REPO = 'mlx-community/parakeet-tdt-0.6b-v3'

# Local models that work on a macOS worker; everything else is hidden there.
MACOS_LOCAL_MODELS = frozenset(MLX_WHISPER_REPOS) | {PARAKEET_MODEL, PHONON_MODEL}

# Local models with no Apple Silicon backend (cloud models are not affected)
UNSUPPORTED_LOCAL_MODELS = frozenset({'nvidia-canary-1b-v2', 'qwen3-asr-1.7b', 'parakeet-ultra'})

# Models that get pyannote diarization (same as on Linux: plain Whisper does not)
_DIARIZED_MODELS = {WHISPERX_MODEL, PARAKEET_MODEL, PHONON_MODEL}

# parakeet-mlx splits long audio itself. 2 min chunks keep peak memory at ~3 GB
# (measured) - leaves room on a 16 GB Mac shared with the OS and the browser.
PARAKEET_CHUNK_SECONDS = 120.0
PARAKEET_OVERLAP_SECONDS = 15.0

# Whisper decodes speech windows of at most 30 s (its context length), like WhisperX
SAMPLE_RATE = 16000
VAD_CHUNK_SECONDS = 30.0


def is_mps_worker() -> bool:
    """True in the native macOS worker (WHISPER_DEVICE=mps)."""
    return getattr(settings, 'WHISPER_DEVICE', 'cpu') == 'mps'


def is_macos_platform() -> bool:
    """True when local jobs are processed by a macOS worker (web container or the worker itself)."""
    return getattr(settings, 'LOCAL_WORKER_PLATFORM', '') == 'macos' or is_mps_worker()


def is_supported(model_key: str) -> bool:
    return model_key in MACOS_LOCAL_MODELS


def _models_dir():
    path = getattr(settings, 'MLX_MODELS_DIR', None)
    if path:
        os.makedirs(path, exist_ok=True)
    return path or None


def _resolve_repo(repo_id: str, local_files_only: bool = None) -> str:
    """Return a local snapshot path for repo_id, downloading it unless local_files_only."""
    from huggingface_hub import snapshot_download

    if local_files_only is None:
        local_files_only = getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False)
    return snapshot_download(repo_id, cache_dir=_models_dir(), local_files_only=local_files_only)


def repo_for(model_key: str) -> str:
    if model_key == PARAKEET_MODEL:
        return PARAKEET_MLX_REPO
    if model_key in MLX_WHISPER_REPOS:
        return MLX_WHISPER_REPOS[model_key]
    raise ValueError(f"Model '{model_key}' is not supported on macOS (Apple Silicon).")


def is_model_available(model_key: str) -> bool:
    """
    Supported on macOS and either downloadable or already in MLX_MODELS_DIR.
    Phonon is never downloaded by a job: it must be installed. The web container
    sees its model directory only, the worker checks the runtime as well.
    """
    if not is_supported(model_key):
        return False
    if model_key == PHONON_MODEL:
        return (is_macos_platform() and phonon.is_model_installed()
                and (not is_mps_worker() or phonon.is_runtime_installed()))
    if not is_mps_worker() or not getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False):
        # Web container cannot see the worker's model cache; the worker downloads on demand.
        return True
    try:
        _resolve_repo(repo_for(model_key), local_files_only=True)
        return True
    except Exception:
        return False


def _free_metal_memory():
    gc.collect()
    try:
        import mlx.core as mx
        mx.clear_cache()
    except Exception:  # older mlx or not installed
        pass


def merge_speech_chunks(speech: list, max_seconds: float = VAD_CHUNK_SECONDS) -> list:
    """
    Merge detected speech regions [(start, end)] into windows of at most
    max_seconds, splitting only between regions (same as whisperx merge_chunks).
    A region longer than max_seconds stays a window of its own.
    """
    chunks = []
    for start, end in speech:
        if chunks and end - chunks[-1][0] <= max_seconds:
            chunks[-1][1] = end
        else:
            chunks.append([start, end])
    return [(start, end) for start, end in chunks]


def _speech_chunks(audio) -> list:
    """
    Speech windows of the 16 kHz audio from the Silero detector, or None when
    silero-vad is not installed (the caller then decodes the whole file).
    """
    try:
        import torch
        from silero_vad import get_speech_timestamps, load_silero_vad
    except ImportError:
        return None
    model = load_silero_vad()
    stamps = get_speech_timestamps(
        torch.from_numpy(audio), model,
        sampling_rate=SAMPLE_RATE,
        max_speech_duration_s=VAD_CHUNK_SECONDS,
    )
    speech = [(s["start"] / SAMPLE_RATE, s["end"] / SAMPLE_RATE) for s in stamps]
    return merge_speech_chunks(speech)


def _whisper_segments(result: dict, offset: float = 0.0, limit: float = None) -> list:
    segments = []
    for seg in result.get("segments", []):
        text = seg.get("text", "").strip()
        if not text:
            continue
        start = offset + float(seg["start"])
        end = offset + float(seg["end"])
        if limit is not None:
            end = min(end, limit)
        segments.append({"start": round(start, 2), "end": round(max(end, start), 2), "text": text})
    return segments


def transcribe_mlx_whisper(audio_path: str, language: str, model_key: str, check_cancel=None) -> list:
    """
    Whisper on the Metal GPU. Returns segments [{start, end, text}].

    Decodes like WhisperX on Linux: only the speech the Silero detector finds,
    in windows of at most 30 s, each decoded on its own (no conditioning on the
    previous window). Decoding the whole file in one sliding pass, as
    mlx_whisper.transcribe does by default, dropped about 7 % of a one-hour
    Czech audiobook and repeated phrases (measured on an M2 Pro).
    """
    import mlx_whisper

    from core.tasks import load_audio_16k

    model_path = _resolve_repo(repo_for(model_key))
    options = {
        "path_or_hf_repo": model_path,
        "language": language or None,
        "verbose": None,
        "condition_on_previous_text": False,
    }
    audio = load_audio_16k(audio_path)
    chunks = _speech_chunks(audio)
    segments = []
    try:
        if chunks is None:
            logger.warning("MLX Whisper: silero-vad is not installed, decoding the whole file in one pass")
            segments = _whisper_segments(mlx_whisper.transcribe(audio, **options))
        else:
            logger.info(f"MLX Whisper: transcribing {len(chunks)} speech windows with {model_key} ({model_path})")
            for start, end in chunks:
                if check_cancel:
                    check_cancel()
                piece = audio[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)]
                segments += _whisper_segments(mlx_whisper.transcribe(piece, **options), start, end)
    finally:
        del audio
        _free_metal_memory()
    return segments


def transcribe_parakeet_mlx(audio_path: str) -> list:
    """Parakeet TDT 0.6B v3 on the Metal GPU. Language is detected by the model."""
    from parakeet_mlx import from_pretrained

    model_path = _resolve_repo(PARAKEET_MLX_REPO)
    logger.info(f"Parakeet MLX: loading {model_path}")
    model = from_pretrained(model_path)
    try:
        result = model.transcribe(
            audio_path,
            chunk_duration=PARAKEET_CHUNK_SECONDS,
            overlap_duration=PARAKEET_OVERLAP_SECONDS,
        )
        segments = [
            {
                "start": round(float(s.start), 2),
                "end": round(float(s.end), 2),
                "text": s.text.strip(),
            }
            for s in result.sentences
            if s.text.strip()
        ]
    finally:
        del model
        _free_metal_memory()
    return segments


def _raise_if_cancelled(transcription):
    """
    The macOS worker runs jobs in a thread that cannot be killed, so a cancel only
    takes effect between steps. Same message the dispatcher treats as a cancel.
    """
    status = type(transcription).objects.filter(pk=transcription.pk).values_list('status', flat=True).first()
    if status == 'cancelled':
        raise RuntimeError("Transcription cancelled by user")


def transcribe(transcription, audio_path: str):
    """
    Entry point used by the Celery dispatcher on a macOS worker.
    Returns (full_text, segments_list) like the Linux backends.
    """
    from core.tasks import diarize_and_merge

    model_key = transcription.whisper_model
    if not is_supported(model_key):
        raise Exception(
            f"Model '{model_key}' is not supported on the macOS worker. "
            f"Supported: {', '.join(sorted(MACOS_LOCAL_MODELS))}."
        )

    if model_key == PARAKEET_MODEL:
        transcription.update_step("Processing with Parakeet (Apple Silicon)...")
        segments = transcribe_parakeet_mlx(audio_path)
        label = "Parakeet MLX"
    elif model_key == PHONON_MODEL:
        transcription.update_step("Processing with Phonon (Apple Silicon)...")
        segments = phonon.transcribe(audio_path, check_cancel=lambda: _raise_if_cancelled(transcription))
        label = "Phonon"
    else:
        transcription.update_step(f"Transcribing with Whisper {model_key} (Apple Silicon)...")
        segments = transcribe_mlx_whisper(
            audio_path, transcription.language, model_key,
            check_cancel=lambda: _raise_if_cancelled(transcription),
        )
        label = "MLX Whisper"

    if model_key in _DIARIZED_MODELS:
        _raise_if_cancelled(transcription)
        transcription.update_step("Running speaker diarization...")
        for seg in segments:
            seg.setdefault("speaker", None)
        segments = diarize_and_merge(segments, audio_path, label)

    full_text = " ".join(s["text"] for s in segments)
    return full_text, segments

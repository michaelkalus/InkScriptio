import os
import shutil
import subprocess
import tempfile
import logging
from celery import shared_task
from django.conf import settings
from django.utils import translation
from django.utils.translation import gettext_noop

from core import gpu_lock
from core import languages as transcription_languages

logger = logging.getLogger(__name__)

# Import cloud utilities
try:
    from core.cloud_utils import transcribe_google_v2
except ImportError:
    pass  # Handle gracefully if google-cloud-speech not installed

# Whisper configuration from environment
WHISPER_DEVICE = getattr(settings, 'WHISPER_DEVICE', 'cpu')
WHISPER_COMPUTE = getattr(settings, 'WHISPER_COMPUTE', 'int8')
WHISPER_MODELS_DIR = getattr(settings, 'WHISPER_MODELS_DIR', None)
WHISPER_LOCAL_FILES_ONLY = getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False)
WHISPERX_HF_TOKEN = getattr(settings, 'WHISPERX_HF_TOKEN', None)
WHISPERX_VAD_METHOD = getattr(settings, 'WHISPERX_VAD_METHOD', 'silero')
PYANNOTE_MODELS_DIR = getattr(settings, 'PYANNOTE_MODELS_DIR', None)
QWEN3_MODELS_DIR = getattr(settings, 'QWEN3_MODELS_DIR', None)
PARAKEET_MODELS_DIR = getattr(settings, 'PARAKEET_MODELS_DIR', None)
CANARY_MODELS_DIR = getattr(settings, 'CANARY_MODELS_DIR', None)

# Model cache - load once per worker
_model_cache = {}


def _create_transcription_log(transcription, status):
    """Create a TranscriptionLog entry. Best-effort - failures don't affect transcription."""
    try:
        from core.models import TranscriptionLog
        media_file = transcription.media_file

        audio_duration = None
        if media_file and media_file.duration_seconds:
            audio_duration = float(media_file.duration_seconds)
        elif transcription.original_duration_snapshot:
            audio_duration = float(transcription.original_duration_snapshot)

        TranscriptionLog.objects.create(
            user=transcription.owner,
            username=transcription.owner.username if transcription.owner else 'unknown',
            created_at=transcription.created_at,
            completed_at=transcription.completed_at,
            audio_duration_seconds=audio_duration,
            processing_duration_seconds=transcription.processing_duration_seconds,
            processing_strategy=transcription.processing_strategy,
            whisper_model=transcription.whisper_model,
            status=status,
            original_filename='' if transcription.is_ephemeral else (transcription.display_filename or ''),
            language=transcription.language or '',
        )
    except Exception as e:
        logger.warning(f"Failed to create TranscriptionLog for {transcription.id}: {e}")


def _create_summary_log(ai_result, transcription, status):
    """Create a SummaryLog entry. Best-effort - failures don't affect summary processing."""
    try:
        from core.models import SummaryLog
        owner = transcription.owner
        SummaryLog.objects.create(
            user=owner,
            username=owner.username if owner else 'unknown',
            created_at=ai_result.created_at,
            llm_provider=ai_result.llm_provider or '',
            model_name=ai_result.model_name or '',
            tokens_used=ai_result.tokens_used,
            generation_time_seconds=ai_result.generation_time_seconds,
            status=status,
            transcription_filename=transcription.display_filename or '',
        )
    except Exception as e:
        logger.warning(f"Failed to create SummaryLog for AIToolResult {ai_result.id}: {e}")


def get_whisper_model(model_size: str):
    """Get or create cached Whisper model."""
    from faster_whisper import WhisperModel

    # Safety check: ensure we are not trying to load a cloud model as a local one
    supported_local_models = [
        'tiny', 'tiny.en', 'base', 'base.en', 'small', 'small.en',
        'medium', 'medium.en', 'large-v1', 'large-v2', 'large-v3', 'large', 'turbo',
        'whisperx-large-v3', 'qwen3-asr-1.7b',
    ]
    if model_size not in supported_local_models:
        raise ValueError(f"Model '{model_size}' is not a valid local Whisper model size.")

    if model_size not in _model_cache:
        print(f"[InkScriptio] Loading Whisper model: {model_size} (device={WHISPER_DEVICE}, compute={WHISPER_COMPUTE}, local_only={WHISPER_LOCAL_FILES_ONLY})")
        
        # Ensure models directory exists if specified
        if WHISPER_MODELS_DIR and not os.path.exists(WHISPER_MODELS_DIR):
            os.makedirs(WHISPER_MODELS_DIR, exist_ok=True)

        # CTranslate2's MPS backend is experimental (crashes on longer audio) - faster-whisper
        # stays on CPU on a Mac; batch jobs there use MLX instead (core/apple_silicon.py).
        ct2_device = 'cpu' if WHISPER_DEVICE == 'mps' else WHISPER_DEVICE
        ct2_compute = 'int8' if WHISPER_DEVICE == 'mps' else WHISPER_COMPUTE
        _model_cache[model_size] = WhisperModel(
            model_size,
            device=ct2_device,
            compute_type=ct2_compute,
            download_root=WHISPER_MODELS_DIR,
            local_files_only=WHISPER_LOCAL_FILES_ONLY
        )
    return _model_cache[model_size]


def _load_whisperx_model(whisperx, model_size: str, device: str, compute_type: str):
    """
    Load the WhisperX model with the configured voice activity detector.

    WhisperX only transcribes the audio its detector marks as speech. Its
    default pyannote detector skipped about 6 % of a one-hour Czech audiobook
    (whole passages of up to 30 s); Silero skipped none. Silero is loaded
    through torch.hub, so when it cannot be loaded (offline server without a
    cached copy) the pyannote detector is used instead of failing the job.
    """
    kwargs = {'compute_type': compute_type, 'download_root': WHISPER_MODELS_DIR,
              'local_files_only': WHISPER_LOCAL_FILES_ONLY}
    if WHISPERX_VAD_METHOD == 'silero':
        try:
            return whisperx.load_model(model_size, device, vad_method='silero', **kwargs)
        except Exception as e:
            logger.warning(
                "WhisperX: Silero voice activity detector could not be loaded (%s); "
                "using the pyannote detector, which may skip quiet passages", e
            )
    return whisperx.load_model(model_size, device, **kwargs)


def _merge_speaker_segments(segments: list) -> list:
    """
    Merge consecutive segments from the same speaker.
    Only used when multiple speakers are detected.
    """
    if not segments:
        return segments

    merged = []
    current = None

    for seg in segments:
        if current is None:
            current = seg.copy()
        elif seg["speaker"] == current["speaker"] and seg["speaker"] is not None:
            # Same speaker - merge
            current["end"] = seg["end"]
            current["text"] = current["text"] + " " + seg["text"]
            if seg.get("flagged"):
                current["flagged"] = True
        else:
            # Different speaker - save current and start new
            merged.append(current)
            current = seg.copy()

    # Don't forget the last segment
    if current is not None:
        merged.append(current)

    return merged


def assign_speakers_to_segments(segments: list, diarize_df) -> list:
    """
    Assign speakers to segments based on maximum time overlap (segment-level).
    Used by Qwen3-ASR which does not have word-level timestamps for Czech.
    """
    if diarize_df is None or len(diarize_df) == 0:
        return segments

    for seg in segments:
        seg_start = seg["start"]
        seg_end = seg["end"]
        best_speaker = None
        best_overlap = 0

        for _, row in diarize_df.iterrows():
            overlap_start = max(seg_start, row["start"])
            overlap_end = min(seg_end, row["end"])
            overlap = max(0, overlap_end - overlap_start)

            if overlap > best_overlap:
                best_overlap = overlap
                best_speaker = row["speaker"]

        seg["speaker"] = best_speaker

    return segments


def _patch_torch_load_for_pyannote():
    """
    Context manager to temporarily allow weights_only=False for pyannote models.
    PyTorch 2.6+ defaults to weights_only=True which breaks loading pyannote checkpoints.

    Security: This patch is only active during transcribe_whisperx() execution,
    and only affects model files from HuggingFace (trusted source).
    """
    import torch
    from contextlib import contextmanager

    @contextmanager
    def patched_load():
        original_load = torch.load

        def safe_load(*args, **kwargs):
            # Always allow weights_only=False within this context
            # Safe because this is only used for loading HuggingFace models
            kwargs['weights_only'] = False
            return original_load(*args, **kwargs)

        torch.load = safe_load
        try:
            yield
        finally:
            torch.load = original_load

    return patched_load()


# qwen-asr stops after 512 new tokens by default, which is about one minute of
# speech, while it accepts up to 20 minutes of audio per call. The limit is
# therefore derived from the audio length. Speech needs about 5-6 tokens per
# second (measured on Czech); the budget is twice that, because on unusual
# audio the model can keep generating after the speech ends and would
# otherwise run to the hard limit on every chunk.
QWEN_MAX_NEW_TOKENS = 8192
QWEN_MIN_NEW_TOKENS = 256
QWEN_TOKENS_PER_SECOND = 12


def _qwen_max_new_tokens(duration_seconds) -> int:
    """Output token limit for one Qwen3-ASR call on audio of the given length."""
    if not duration_seconds or duration_seconds <= 0:
        return QWEN_MAX_NEW_TOKENS
    budget = int(duration_seconds * QWEN_TOKENS_PER_SECOND)
    return max(QWEN_MIN_NEW_TOKENS, min(QWEN_MAX_NEW_TOKENS, budget))


def _whisperx_align(whisperx, result, audio, language, device):
    """Word-level alignment of a WhisperX result.

    WhisperX has an alignment model only for some languages. For the others
    (or when the model cannot be loaded) the result is returned unchanged, with
    segment-level timestamps from Whisper.
    """
    import gc
    try:
        model_a, metadata = whisperx.load_align_model(language_code=language, device=device)
    except Exception as e:
        logger.warning(
            f"WhisperX: no alignment model for language '{language}' ({type(e).__name__}: {e}); "
            f"keeping segment-level timestamps"
        )
        return result
    try:
        return whisperx.align(result["segments"], model_a, metadata, audio, device, return_char_alignments=False)
    finally:
        del model_a
        gc.collect()


def transcribe_whisperx(audio_path: str, language: str, model_size: str = "large-v3"):
    """
    Transcribe using WhisperX for better alignment and potential diarization.
    """
    try:
        import whisperx
        import gc
        import torch
    except ImportError:
        raise Exception("WhisperX or required dependencies not found. Run: pip install whisperx torch")

    device = WHISPER_DEVICE
    compute_type = WHISPER_COMPUTE
    batch_size = 16

    # Release cached faster-whisper model before loading WhisperX to avoid double VRAM load
    if device == "cuda" and _model_cache:
        logger.info("WhisperX: Clearing faster-whisper model cache to free VRAM...")
        _model_cache.clear()
        import gc
        import torch
        gc.collect()
        torch.cuda.empty_cache()

    # Configure HuggingFace cache for pyannote models
    if PYANNOTE_MODELS_DIR:
        os.makedirs(PYANNOTE_MODELS_DIR, exist_ok=True)
        os.environ['HF_HOME'] = PYANNOTE_MODELS_DIR
        os.environ['HUGGINGFACE_HUB_CACHE'] = PYANNOTE_MODELS_DIR
        logger.info(f"Pyannote models cache: {PYANNOTE_MODELS_DIR}")

    # Use patched torch.load to handle PyTorch 2.6+ weights_only default change
    with _patch_torch_load_for_pyannote():
        # 1. Transcribe
        logger.info(f"WhisperX: Loading model {model_size}...")
        model = _load_whisperx_model(whisperx, model_size, device, compute_type)

        logger.info("WhisperX: Transcribing...")
        audio = whisperx.load_audio(audio_path)
        try:
            result = model.transcribe(audio, batch_size=batch_size, language=language)
        except RuntimeError as e:
            if "out of memory" in str(e).lower() and device == "cuda":
                logger.warning(f"WhisperX: OOM at batch_size={batch_size}, retrying with batch_size={batch_size // 2}")
                import torch
                torch.cuda.empty_cache()
                gc.collect()
                result = model.transcribe(audio, batch_size=batch_size // 2, language=language)
            else:
                raise

        # Cleanup model to free VRAM for alignment/diarization
        del model
        gc.collect()

        # 2. Align whisper output
        logger.info("WhisperX: Aligning...")
        result = _whisperx_align(whisperx, result, audio, language, device)

        # 3. Diarization (Optional, only if HF token is present)
        logger.info(f"WhisperX: HF Token present: {bool(WHISPERX_HF_TOKEN)}, length: {len(WHISPERX_HF_TOKEN) if WHISPERX_HF_TOKEN else 0}")
        if WHISPERX_HF_TOKEN:
            logger.info("WhisperX: Starting diarization...")
            try:
                # Use pyannote directly
                from pyannote.audio import Pipeline
                import torch as torch_diarize
                import pandas as pd

                diarize_pipeline = Pipeline.from_pretrained(
                    "pyannote/speaker-diarization-3.1",
                    use_auth_token=WHISPERX_HF_TOKEN
                )
                if device == "cuda":
                    diarize_pipeline.to(torch_diarize.device("cuda"))

                # Pass audio as waveform tensor (pyannote expects mono float32 at any sample rate)
                # whisperx.load_audio returns float32 numpy array at 16kHz
                audio_tensor = torch_diarize.from_numpy(audio).unsqueeze(0)  # Add channel dimension
                audio_input = {"waveform": audio_tensor, "sample_rate": 16000}

                diarization = diarize_pipeline(audio_input)

                # Convert pyannote Annotation to DataFrame for whisperx
                diarize_df = pd.DataFrame([
                    {"start": segment.start, "end": segment.end, "speaker": speaker}
                    for segment, _, speaker in diarization.itertracks(yield_label=True)
                ])

                # Relabel speakers by order of first appearance (SPEAKER_00 = first to speak)
                if len(diarize_df) > 0:
                    first_appearance = diarize_df.groupby('speaker')['start'].min().sort_values()
                    speaker_mapping = {old: f"SPEAKER_{i:02d}" for i, old in enumerate(first_appearance.index)}
                    diarize_df['speaker'] = diarize_df['speaker'].map(speaker_mapping)
                    logger.info(f"WhisperX: Relabeled speakers by appearance order: {speaker_mapping}")

                logger.info(f"WhisperX: Found {len(diarize_df)} diarization segments, speakers: {diarize_df['speaker'].unique().tolist() if len(diarize_df) > 0 else []}")

                # Assign speaker labels to whisperx result
                if len(diarize_df) > 0:
                    result = whisperx.assign_word_speakers(diarize_df, result)
                    logger.info("WhisperX: Diarization completed successfully")
                else:
                    logger.warning("WhisperX: No speakers detected by diarization")

                del diarize_pipeline
                gc.collect()
            except Exception as e:
                import traceback
                logger.error(f"WhisperX Diarization Error: {type(e).__name__}: {e}")
                logger.error(f"Traceback: {traceback.format_exc()}")
        else:
            logger.warning("WhisperX: Skipping diarization (No HF Token in .env)")
    
    segments_list = []
    for segment in result["segments"]:
        segments_list.append({
            "start": round(segment["start"], 2),
            "end": round(segment["end"], 2),
            "text": segment["text"].strip(),
            "speaker": segment.get("speaker")  # Will be None if diarization was skipped
        })

    # Smart merging: merge consecutive same-speaker segments only if multiple speakers
    unique_speakers = set(s["speaker"] for s in segments_list if s["speaker"])
    if len(unique_speakers) > 1:
        logger.info(f"WhisperX: Multiple speakers ({len(unique_speakers)}), merging consecutive same-speaker segments")
        segments_list = _merge_speaker_segments(segments_list)
    elif len(unique_speakers) == 1:
        logger.info("WhisperX: Single speaker detected, keeping original time-based segmentation")

    full_text = " ".join([s["text"] for s in segments_list])
    
    if device == "cuda":
        import torch
        torch.cuda.empty_cache()

    return full_text, segments_list


def transcribe_qwen3(audio_path: str, language: str):
    """
    Transcribe using Qwen3-ASR 1.7B with pyannote diarization.
    Segment-level timestamps and speaker assignment.
    """
    try:
        import torch
        import gc
        from qwen_asr import Qwen3ASRModel
    except ImportError:
        raise Exception("qwen-asr not found. Run: pip install qwen-asr")

    device = WHISPER_DEVICE

    # Language mapping for Qwen3-ASR
    # None lets the model detect the language itself
    qwen_language = transcription_languages.qwen_language(language)

    # Configure pyannote cache
    if PYANNOTE_MODELS_DIR:
        os.makedirs(PYANNOTE_MODELS_DIR, exist_ok=True)
        os.environ['HF_HOME'] = PYANNOTE_MODELS_DIR
        os.environ['HUGGINGFACE_HUB_CACHE'] = PYANNOTE_MODELS_DIR

    # 1. Transcribe with Qwen3-ASR
    model_path = "Qwen/Qwen3-ASR-1.7B"
    if QWEN3_MODELS_DIR:
        os.makedirs(QWEN3_MODELS_DIR, exist_ok=True)
        local_model_path = os.path.join(QWEN3_MODELS_DIR, "Qwen3-ASR-1.7B")
        if os.path.isdir(local_model_path):
            model_path = local_model_path

    logger.info(f"Qwen3-ASR: Loading model from {model_path}...")
    model = Qwen3ASRModel.from_pretrained(
        model_path,
        dtype=torch.bfloat16,
        device_map=f"cuda:0" if device == "cuda" else "cpu",
        max_new_tokens=_qwen_max_new_tokens(get_audio_duration(audio_path)),
    )

    logger.info("Qwen3-ASR: Transcribing...")
    results = model.transcribe(
        audio=audio_path,
        language=qwen_language,
    )

    # Get audio duration for timestamp estimation
    import whisperx
    audio_np = whisperx.load_audio(audio_path)
    audio_duration = len(audio_np) / 16000.0  # whisperx loads at 16kHz

    # Extract text from Qwen3 results and split into sentence-level segments.
    # Qwen3-ASR API only provides result.text (no segments/timestamps).
    # ForcedAligner exists but doesn't support Czech.
    # We estimate timestamps proportionally by character count.
    segments_list = []
    if results:
        result = results[0]
        full_text = result.text.strip()

        if full_text:
            # Split on sentence-ending punctuation, keeping the delimiter
            import re
            sentences = re.split(r'(?<=[.!?])\s+', full_text)
            sentences = [s.strip() for s in sentences if s.strip()]

            if len(sentences) > 1:
                # Estimate timestamps proportionally by character count
                total_chars = sum(len(s) for s in sentences)
                current_time = 0.0
                for sentence in sentences:
                    char_ratio = len(sentence) / total_chars if total_chars > 0 else 1.0 / len(sentences)
                    duration = audio_duration * char_ratio
                    segments_list.append({
                        "start": round(current_time, 2),
                        "end": round(current_time + duration, 2),
                        "text": sentence,
                        "speaker": None,
                    })
                    current_time += duration
            else:
                # Single sentence — one segment spanning full audio
                segments_list.append({
                    "start": 0.0,
                    "end": round(audio_duration, 2),
                    "text": full_text,
                    "speaker": None,
                })

    # Cleanup model VRAM
    del model
    gc.collect()
    if device == "cuda":
        torch.cuda.empty_cache()

    logger.info(f"Qwen3-ASR: Transcription complete, {len(segments_list)} segments")

    # 2. Diarization with pyannote (reuse shared function)
    if WHISPERX_HF_TOKEN:
        logger.info("Qwen3-ASR: Starting diarization...")
        diarize_df = run_diarization_only(audio_path)

        if len(diarize_df) > 0:
            segments_list = assign_speakers_to_segments(segments_list, diarize_df)
            logger.info("Qwen3-ASR: Diarization completed successfully")
        else:
            logger.warning("Qwen3-ASR: No speakers detected by diarization")
    else:
        logger.warning("Qwen3-ASR: Skipping diarization (No HF Token in .env)")

    # 3. Smart merging
    unique_speakers = set(s["speaker"] for s in segments_list if s["speaker"])
    if len(unique_speakers) > 1:
        logger.info(f"Qwen3-ASR: Multiple speakers ({len(unique_speakers)}), merging consecutive same-speaker segments")
        segments_list = _merge_speaker_segments(segments_list)
    elif len(unique_speakers) == 1:
        logger.info("Qwen3-ASR: Single speaker detected, keeping original segmentation")

    full_text = " ".join([s["text"] for s in segments_list])

    if device == "cuda":
        import torch
        torch.cuda.empty_cache()

    return full_text, segments_list


def transcribe_qwen3_chunk(chunk_path: str, language: str) -> list:
    """
    Transcribe a single audio chunk using Qwen3-ASR (without diarization).
    Returns list of segment dicts with chunk-local timestamps.
    """
    try:
        import torch
        import gc
        from qwen_asr import Qwen3ASRModel
    except ImportError:
        raise Exception("qwen-asr not found. Run: pip install qwen-asr")

    device = WHISPER_DEVICE
    # None lets the model detect the language itself
    qwen_language = transcription_languages.qwen_language(language)

    model_path = "Qwen/Qwen3-ASR-1.7B"
    if QWEN3_MODELS_DIR:
        local_model_path = os.path.join(QWEN3_MODELS_DIR, "Qwen3-ASR-1.7B")
        if os.path.isdir(local_model_path):
            model_path = local_model_path

    model = Qwen3ASRModel.from_pretrained(
        model_path,
        dtype=torch.bfloat16,
        device_map=f"cuda:0" if device == "cuda" else "cpu",
        max_new_tokens=_qwen_max_new_tokens(get_audio_duration(chunk_path)),
    )

    results = model.transcribe(audio=chunk_path, language=qwen_language)

    del model
    gc.collect()

    # Get chunk duration for timestamp estimation
    import whisperx
    audio_np = whisperx.load_audio(chunk_path)
    chunk_duration = len(audio_np) / 16000.0

    segments = []
    if results:
        result = results[0]
        full_text = result.text.strip()
        if full_text:
            import re
            sentences = re.split(r'(?<=[.!?])\s+', full_text)
            sentences = [s.strip() for s in sentences if s.strip()]

            if len(sentences) > 1:
                total_chars = sum(len(s) for s in sentences)
                current_time = 0.0
                for sentence in sentences:
                    char_ratio = len(sentence) / total_chars if total_chars > 0 else 1.0 / len(sentences)
                    duration = chunk_duration * char_ratio
                    segments.append({
                        "start": round(current_time, 2),
                        "end": round(current_time + duration, 2),
                        "text": sentence,
                    })
                    current_time += duration
            else:
                segments.append({
                    "start": 0.0,
                    "end": round(chunk_duration, 2),
                    "text": full_text,
                })

    if device == "cuda":
        torch.cuda.empty_cache()

    return segments


def load_audio_16k(audio_path: str):
    """
    Decode any audio/video file to a 16 kHz mono float32 numpy array via ffmpeg.
    Same output as whisperx.load_audio(), without needing whisperx installed
    (the macOS worker does not install it).
    """
    import numpy as np

    cmd = [
        "ffmpeg", "-nostdin", "-threads", "0", "-i", audio_path,
        "-f", "s16le", "-ac", "1", "-acodec", "pcm_s16le", "-ar", "16000", "-",
    ]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.int16).flatten().astype(np.float32) / 32768.0


def _usable_torch_device(requested: str, torch) -> str:
    """The torch device to run on: `requested` when this process can use it, else 'cpu'.

    WHISPER_DEVICE comes from the shared .env, but not every container has the
    GPU it names: celery-cloud runs pyannote for Google STT without a GPU
    reservation, and moving the pipeline to 'cuda' there raised and dropped the
    speakers (#8).
    """
    if requested == 'cuda' and not torch.cuda.is_available():
        logger.warning("WHISPER_DEVICE=cuda but no CUDA device in this process - running on CPU")
        return 'cpu'
    if requested == 'mps':
        mps = getattr(getattr(torch, 'backends', None), 'mps', None)
        if mps is None or not mps.is_available():
            logger.warning("WHISPER_DEVICE=mps but no MPS device in this process - running on CPU")
            return 'cpu'
    return requested


DIARIZATION_FAILED = 'diarization_failed'


def _diarization_failed(pd):
    """Empty diarization result marked as failed (see run_diarization_only)."""
    failed = pd.DataFrame()
    failed.attrs[DIARIZATION_FAILED] = True
    return failed


def run_diarization_only(audio_path: str):
    """
    Run pyannote diarization on full audio file without transcription.

    Returns:
        DataFrame with columns: start, end, speaker (or empty DataFrame if no HF token).
        When diarization was attempted and failed, the empty DataFrame carries
        attrs[DIARIZATION_FAILED] = True so callers can tell the user.
    """
    import pandas as pd

    if not WHISPERX_HF_TOKEN:
        logger.warning("No HF token - skipping diarization")
        return pd.DataFrame()

    # Setup outside the inner try (torch import, the torch.load patch) fails
    # the same way: no speakers and a marker, never the whole transcription.
    try:
        with _patch_torch_load_for_pyannote():
            try:
                import torch
                from pyannote.audio import Pipeline

                # Configure HuggingFace cache for pyannote models
                if PYANNOTE_MODELS_DIR:
                    os.makedirs(PYANNOTE_MODELS_DIR, exist_ok=True)
                    os.environ['HF_HOME'] = PYANNOTE_MODELS_DIR
                    os.environ['HUGGINGFACE_HUB_CACHE'] = PYANNOTE_MODELS_DIR

                logger.info("Loading diarization pipeline...")
                diarize_pipeline = Pipeline.from_pretrained(
                    "pyannote/speaker-diarization-3.1",
                    use_auth_token=WHISPERX_HF_TOKEN
                )

                device = _usable_torch_device(WHISPER_DEVICE, torch)
                if device in ("cuda", "mps"):
                    # mps: Apple Silicon worker, ~8x faster than CPU (core/apple_silicon.py)
                    diarize_pipeline.to(torch.device(device))

                # ffmpeg-based loader, handles all formats including m4a
                audio_np = load_audio_16k(audio_path)
                waveform = torch.from_numpy(audio_np).unsqueeze(0)  # Add channel dimension
                audio_input = {"waveform": waveform, "sample_rate": 16000}

                logger.info("Running diarization on full audio...")
                diarization = diarize_pipeline(audio_input)

                # Convert to DataFrame
                diarize_df = pd.DataFrame([
                    {"start": segment.start, "end": segment.end, "speaker": speaker}
                    for segment, _, speaker in diarization.itertracks(yield_label=True)
                ])

                # Relabel speakers by order of first appearance
                if len(diarize_df) > 0:
                    first_appearance = diarize_df.groupby('speaker')['start'].min().sort_values()
                    speaker_mapping = {old: f"SPEAKER_{i:02d}" for i, old in enumerate(first_appearance.index)}
                    diarize_df['speaker'] = diarize_df['speaker'].map(speaker_mapping)
                    logger.info(f"Diarization complete: {len(diarize_df)} segments, {len(speaker_mapping)} speakers")

                del diarize_pipeline
                import gc
                gc.collect()
                if device == "cuda":
                    torch.cuda.empty_cache()
                elif device == "mps":
                    torch.mps.empty_cache()

                return diarize_df

            except Exception as e:
                logger.error(f"Diarization failed: {e}")
                return _diarization_failed(pd)

    except Exception as e:
        logger.error(f"Diarization setup failed: {e}")
        return _diarization_failed(pd)

def transcribe_chunk(chunk_path: str, language: str, model_size: str = "large-v3") -> list:
    """
    Transcribe a single audio chunk using WhisperX (without diarization).

    Returns:
        List of segment dicts with 'start', 'end', 'text' (chunk-local timestamps)
    """
    import whisperx
    import gc

    device = WHISPER_DEVICE
    compute_type = WHISPER_COMPUTE
    batch_size = 16

    # Patch torch.load for pyannote/whisperx model compatibility (PyTorch 2.6+)
    with _patch_torch_load_for_pyannote():
        # Load and transcribe
        model = _load_whisperx_model(whisperx, model_size, device, compute_type)
        audio = whisperx.load_audio(chunk_path)
        try:
            result = model.transcribe(audio, batch_size=batch_size, language=language)
        except RuntimeError as e:
            if "out of memory" in str(e).lower() and device == "cuda":
                logger.warning(f"WhisperX chunk: OOM at batch_size={batch_size}, retrying with batch_size={batch_size // 2}")
                import torch
                torch.cuda.empty_cache()
                gc.collect()
                result = model.transcribe(audio, batch_size=batch_size // 2, language=language)
            else:
                raise

        del model
        gc.collect()

        # Align
        result = _whisperx_align(whisperx, result, audio, language, device)

    # Extract segments (chunk-local timestamps)
    segments = []
    for seg in result["segments"]:
        segments.append({
            "start": round(seg["start"], 2),
            "end": round(seg["end"], 2),
            "text": seg["text"].strip()
        })

    if device == "cuda":
        import torch
        torch.cuda.empty_cache()

    return segments


def _locked_transcription(transcription):
    """The current database row of the transcription, locked for update, or None."""
    if transcription._state.adding:
        return None
    return type(transcription).objects.select_for_update().filter(pk=transcription.pk).first()


def _store_chunk_result(transcription, chunk_index, chunk_start, segments, chunk_end=None):
    """Store one chunk's segments with its index, replacing an older result of that chunk.

    Works on the locked database row, not on the caller's copy, so results
    stored meanwhile by another task are kept.
    """
    from django.db import transaction
    from core.utils import chunk_result_entry, is_indexed_chunk_result

    with transaction.atomic():
        row = _locked_transcription(transcription)
        if row is None:
            logger.info("_store_chunk_result: transcription is gone, result dropped")
            return
        results = [
            item for item in (row.chunk_results or [])
            if not (is_indexed_chunk_result(item) and item['index'] == chunk_index)
        ]
        results.append(chunk_result_entry(chunk_index, chunk_start, segments, chunk_end))
        row.chunk_results = results
        row.save(update_fields=['chunk_results'])
    transcription.chunk_results = results


def _record_failed_chunk(transcription, failed_info):
    """Record a chunk that failed after all attempts, one entry per chunk.

    Works on the locked database row, so entries and retry marks of other
    chunks written meanwhile are kept. An existing entry of the same chunk is
    replaced; its retry mark stays (the retry that owns it clears it).
    """
    from django.db import transaction

    with transaction.atomic():
        row = _locked_transcription(transcription)
        if row is None:
            logger.info("_record_failed_chunk: transcription is gone, entry dropped")
            return
        entries = []
        info = dict(failed_info)
        for entry in (row.failed_chunks or []):
            if entry.get('index') == info['index']:
                for key in ('retry_requested_at', 'retry_token'):
                    if key in entry:
                        info[key] = entry[key]
            else:
                entries.append(entry)
        entries.append(info)
        row.failed_chunks = entries
        row.save(update_fields=['failed_chunks'])
    transcription.failed_chunks = entries


def process_chunk_with_retry(transcription, chunk_info: tuple, chunk_index: int,
                             diarization_df, language: str, max_retries: int = 3,
                             outcome: dict = None) -> bool:
    """
    Process a single chunk with retry logic.

    Args:
        transcription: Transcription model instance
        chunk_info: Tuple of (chunk_path, start_seconds, end_seconds)
        chunk_index: Index of this chunk
        diarization_df: DataFrame with global speaker info
        language: Language code
        max_retries: Maximum retry attempts
        outcome: when given, nothing is written to the transcription; the
            result entry ('result') or the failure details ('failed_info')
            are put here and the caller stores them (single-chunk retry,
            which may only write while it still owns the chunk)

    Returns:
        True if successful, False if all retries failed
    """
    from django.conf import settings
    from core.utils import chunk_result_entry, map_speakers_to_diarization
    import time

    chunk_path, chunk_start, chunk_end = chunk_info
    backoff_delays = getattr(settings, 'CHUNK_RETRY_BACKOFF', [10, 30, 60])

    for attempt in range(max_retries):
        try:
            transcription.update_step(f"Transcribing chunk {chunk_index + 1}/{transcription.total_chunks}...")

            # Transcribe chunk (returns chunk-local timestamps)
            segments = transcribe_chunk(chunk_path, language)

            # Map speakers from global diarization and adjust timestamps to global
            segments = map_speakers_to_diarization(segments, diarization_df, chunk_start)

            if outcome is not None:
                outcome['result'] = chunk_result_entry(chunk_index, chunk_start, segments, chunk_end)
            else:
                _store_chunk_result(transcription, chunk_index, chunk_start, segments, chunk_end)

            return True

        except Exception as e:
            logger.error(f"Chunk {chunk_index} attempt {attempt + 1} failed: {e}")

            if attempt < max_retries - 1:
                delay = backoff_delays[min(attempt, len(backoff_delays) - 1)]
                transcription.update_step(
                    f"Chunk {chunk_index + 1} failed, retry {attempt + 2}/{max_retries} in {delay}s..."
                )
                time.sleep(delay)
            else:
                # All retries exhausted
                failed_info = {
                    "index": chunk_index,
                    "start": chunk_start,
                    "end": chunk_end,
                    "error": str(e),
                    "retries": max_retries
                }
                if outcome is not None:
                    outcome['failed_info'] = failed_info
                else:
                    _record_failed_chunk(transcription, failed_info)
                return False


def transcribe_whisperx_chunked(transcription, audio_path: str):
    """
    Chunked WhisperX transcription with diarization-first approach.

    Used for files > CHUNKING_THRESHOLD_MINUTES.
    Returns: (full_text, segments_list)
    """
    import tempfile
    import shutil
    from django.conf import settings
    from core.models import SiteSettings
    from core.utils import split_audio, merge_chunk_results, get_audio_duration
    import pandas as pd

    threshold_minutes = getattr(settings, 'CHUNKING_THRESHOLD_MINUTES', 15)
    max_retries = getattr(settings, 'CHUNK_MAX_RETRIES', 3)

    # Check duration - if under threshold, use standard processing
    duration = get_audio_duration(audio_path)
    if duration <= threshold_minutes * 60:
        return transcribe_whisperx(audio_path, transcription.language)

    logger.info(f"Using chunked processing for {duration/60:.1f} minute file")

    # Mark as chunked
    transcription.is_chunked = True
    transcription.save(update_fields=['is_chunked'])

    # Create temp directory for chunks
    chunk_dir = tempfile.mkdtemp(prefix='inkscriptio_chunks_')

    try:
        # 1. Run diarization on full audio
        transcription.update_step("Analyzing speakers (this may take a few minutes)...")
        diarization_df = run_diarization_only(audio_path)

        # Store diarization result as JSON-serializable format
        if len(diarization_df) > 0:
            transcription.diarization_result = diarization_df.to_dict('records')
        else:
            transcription.diarization_result = []
        transcription.save(update_fields=['diarization_result'])

        # 2. Split audio into chunks
        site_settings = SiteSettings.get()
        transcription.update_step("Splitting audio into chunks...")
        chunks = split_audio(
            audio_path,
            site_settings.chunk_duration_minutes,
            site_settings.chunk_overlap_seconds,
            chunk_dir
        )

        # A fresh run starts clean: entries of an earlier run of the same row
        # must not be reported as missing parts of this one.
        transcription.total_chunks = len(chunks)
        transcription.chunk_results = []
        transcription.failed_chunks = []
        transcription.completed_chunks = 0
        transcription.save(update_fields=['total_chunks', 'chunk_results', 'failed_chunks', 'completed_chunks'])

        logger.info(f"Split into {len(chunks)} chunks")

        # 3. Process each chunk
        # Reload diarization as DataFrame for mapping
        diarization_df_loaded = pd.DataFrame(transcription.diarization_result) if transcription.diarization_result else pd.DataFrame()

        for i, chunk_info in enumerate(chunks):
            # Check for cancellation
            transcription.refresh_from_db()
            if transcription.status == 'cancelled':
                logger.info(f"Transcription {transcription.id} cancelled by user. Stopping chunked processing.")
                raise RuntimeError("Transcription cancelled by user")

            success = process_chunk_with_retry(
                transcription, chunk_info, i,
                diarization_df_loaded, transcription.language,
                max_retries=max_retries
            )

            transcription.completed_chunks = i + 1
            transcription.save(update_fields=['completed_chunks'])

            if not success:
                logger.warning(f"Chunk {i} failed after {max_retries} retries")

        # 4. Merge results
        transcription.update_step("Merging chunk results...")

        # Reload chunk_results from DB to ensure we have all data
        transcription.refresh_from_db()

        full_text, merged_segments = merge_chunk_results(
            transcription.chunk_results,
            site_settings.chunk_overlap_seconds
        )

        return full_text, merged_segments

    finally:
        # Cleanup chunk files
        shutil.rmtree(chunk_dir, ignore_errors=True)


def process_qwen3_chunk_with_retry(transcription, chunk_info: tuple, chunk_index: int,
                                    diarization_df, language: str, max_retries: int = 3) -> bool:
    """Process a single chunk with Qwen3-ASR and retry logic."""
    from core.utils import map_speakers_to_diarization
    import time

    chunk_path, chunk_start, chunk_end = chunk_info
    backoff_delays = getattr(settings, 'CHUNK_RETRY_BACKOFF', [10, 30, 60])

    for attempt in range(max_retries):
        try:
            transcription.update_step(f"Transcribing chunk {chunk_index + 1}/{transcription.total_chunks} (Qwen3)...")

            segments = transcribe_qwen3_chunk(chunk_path, language)

            # Use segment-level speaker assignment instead of word-level
            segments_with_global_ts = []
            for seg in segments:
                segments_with_global_ts.append({
                    'start': round(chunk_start + seg['start'], 2),
                    'end': round(chunk_start + seg['end'], 2),
                    'text': seg['text'],
                    'speaker': None,
                })

            if diarization_df is not None and len(diarization_df) > 0:
                segments_with_global_ts = assign_speakers_to_segments(segments_with_global_ts, diarization_df)

            _store_chunk_result(transcription, chunk_index, chunk_start, segments_with_global_ts, chunk_end)

            return True

        except Exception as e:
            logger.error(f"Qwen3 chunk {chunk_index} attempt {attempt + 1} failed: {e}")

            if attempt < max_retries - 1:
                delay = backoff_delays[min(attempt, len(backoff_delays) - 1)]
                transcription.update_step(
                    f"Chunk {chunk_index + 1} failed, retry {attempt + 2}/{max_retries} in {delay}s..."
                )
                time.sleep(delay)
            else:
                failed_info = {
                    "index": chunk_index,
                    "start": chunk_start,
                    "end": chunk_end,
                    "error": str(e),
                    "retries": max_retries,
                    # retry_single_chunk would re-transcribe with WhisperX
                    "retryable": False,
                }
                _record_failed_chunk(transcription, failed_info)
                return False


def transcribe_qwen3_chunked(transcription, audio_path: str):
    """
    Chunked Qwen3-ASR transcription with diarization-first approach.
    Used for files > CHUNKING_THRESHOLD_MINUTES.
    Returns: (full_text, segments_list)
    """
    import tempfile
    import shutil
    from django.conf import settings
    from core.models import SiteSettings
    from core.utils import split_audio, merge_chunk_results, get_audio_duration
    import pandas as pd

    threshold_minutes = getattr(settings, 'CHUNKING_THRESHOLD_MINUTES', 15)
    max_retries = getattr(settings, 'CHUNK_MAX_RETRIES', 3)

    duration = get_audio_duration(audio_path)
    if duration <= threshold_minutes * 60:
        return transcribe_qwen3(audio_path, transcription.language)

    logger.info(f"Qwen3-ASR: Using chunked processing for {duration/60:.1f} minute file")

    transcription.is_chunked = True
    transcription.save(update_fields=['is_chunked'])

    chunk_dir = tempfile.mkdtemp(prefix='inkscriptio_qwen3_chunks_')

    try:
        # 1. Diarization on full audio
        transcription.update_step("Analyzing speakers (this may take a few minutes)...")
        diarization_df = run_diarization_only(audio_path)

        if len(diarization_df) > 0:
            transcription.diarization_result = diarization_df.to_dict('records')
        else:
            transcription.diarization_result = []
        transcription.save(update_fields=['diarization_result'])

        # 2. Split audio
        site_settings = SiteSettings.get()
        transcription.update_step("Splitting audio into chunks...")
        chunks = split_audio(
            audio_path,
            site_settings.chunk_duration_minutes,
            site_settings.chunk_overlap_seconds,
            chunk_dir
        )

        # A fresh run starts clean: entries of an earlier run of the same row
        # must not be reported as missing parts of this one.
        transcription.total_chunks = len(chunks)
        transcription.chunk_results = []
        transcription.failed_chunks = []
        transcription.completed_chunks = 0
        transcription.save(update_fields=['total_chunks', 'chunk_results', 'failed_chunks', 'completed_chunks'])

        logger.info(f"Qwen3-ASR: Split into {len(chunks)} chunks")

        # 3. Process each chunk
        diarization_df_loaded = pd.DataFrame(transcription.diarization_result) if transcription.diarization_result else pd.DataFrame()

        for i, chunk_info in enumerate(chunks):
            transcription.refresh_from_db()
            if transcription.status == 'cancelled':
                logger.info(f"Transcription {transcription.id} cancelled. Stopping.")
                raise RuntimeError("Transcription cancelled by user")

            success = process_qwen3_chunk_with_retry(
                transcription, chunk_info, i,
                diarization_df_loaded, transcription.language,
                max_retries=max_retries
            )

            transcription.completed_chunks = i + 1
            transcription.save(update_fields=['completed_chunks'])

            if not success:
                logger.warning(f"Qwen3-ASR: Chunk {i} failed after {max_retries} retries")

        # 4. Merge results
        transcription.update_step("Merging chunk results...")
        transcription.refresh_from_db()

        full_text, merged_segments = merge_chunk_results(
            transcription.chunk_results,
            site_settings.chunk_overlap_seconds
        )

        return full_text, merged_segments

    finally:
        shutil.rmtree(chunk_dir, ignore_errors=True)


def extract_audio_from_video(video_path: str, output_path: str) -> bool:
    """Extract audio from video file using FFmpeg."""
    cmd = [
        "ffmpeg", "-i", video_path,
        "-vn", "-ar", "16000", "-ac", "1",
        "-c:a", "pcm_s16le", output_path,
        "-y"  # Overwrite output file
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"[InkScriptio] FFmpeg error: {e.stderr.decode()}")
        return False


def get_audio_duration(file_path: str) -> float:
    """Get audio duration in seconds using ffprobe."""
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path
    ]
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return float(result.stdout.strip())
    except (subprocess.CalledProcessError, ValueError) as e:
        print(f"[InkScriptio] ffprobe error: {e}")
        return 0.0


def _nemo_chunk_config():
    """(chunk_minutes, overlap_seconds) from SiteSettings - shared with WhisperX chunking."""
    from core.models import SiteSettings
    site_settings = SiteSettings.get()
    return site_settings.chunk_duration_minutes, site_settings.chunk_overlap_seconds


def _load_nemo_model(label: str, models_dir: str, model_subdir: str, nemo_filename: str, hf_model_id: str):
    """
    Load a NeMo ASR model: local .nemo checkpoint via restore_from(), otherwise HF hub
    via from_pretrained(). from_pretrained() only accepts HF repo ids, never a local path.
    """
    import nemo.collections.asr as nemo_asr

    local_nemo_file = None
    if models_dir:
        os.makedirs(models_dir, exist_ok=True)
        candidate = os.path.join(models_dir, model_subdir, nemo_filename)
        if os.path.isfile(candidate):
            local_nemo_file = candidate

    if local_nemo_file:
        logger.info(f"{label}: Loading model from {local_nemo_file}...")
        return nemo_asr.models.ASRModel.restore_from(local_nemo_file)
    if not hf_model_id:
        raise Exception(f"{label}: model file {model_subdir}/{nemo_filename} not found in the models directory")
    logger.info(f"{label}: Loading model from HF hub ({hf_model_id})...")
    return nemo_asr.models.ASRModel.from_pretrained(hf_model_id)


def _clear_nemo_instance_caches(model) -> int:
    """
    Empty functools.lru_cache caches defined on the classes of a model's modules.

    NeMo decorates RelPositionMultiHeadAttentionLongformer._get_invalid_locations_mask
    (an instance method) with lru_cache, so the cache keeps `self` alive: after
    Parakeet has run with local attention, its 24 attention layers (about 0.5 GB
    of GPU memory) stay allocated in the worker although the model was deleted.
    The cache holds 128 entries, so a few runs add up to more than 2.5 GB and
    the next large model runs out of memory.

    Returns the number of caches cleared.
    """
    import functools

    cleared = 0
    seen = set()
    for module in model.modules():
        for cls in type(module).__mro__:
            if cls in seen:
                continue
            seen.add(cls)
            for attr in vars(cls).values():
                if isinstance(attr, functools._lru_cache_wrapper):
                    attr.cache_clear()
                    cleared += 1
    return cleared


def _words_to_segments(word_timestamps: list, full_text_raw: str, audio_duration) -> list:
    """Group word-level timestamps into sentence segments (punctuation .!? or pause > 0.5 s)."""
    import re

    segments_list = []
    if word_timestamps:
        PAUSE_THRESHOLD = 0.5
        current_words = []
        current_start = None

        for i, word_info in enumerate(word_timestamps):
            word = word_info.get('word', '').strip()
            start = word_info.get('start', 0.0)
            end = word_info.get('end', 0.0)

            if current_start is None:
                current_start = start
            current_words.append(word)

            is_last = (i == len(word_timestamps) - 1)
            ends_sentence = bool(re.search(r'[.!?]$', word))
            next_start = word_timestamps[i + 1].get('start', end) if not is_last else end
            has_pause = (next_start - end) > PAUSE_THRESHOLD

            if ends_sentence or has_pause or is_last:
                segment_text = ' '.join(current_words).strip()
                if segment_text:
                    segments_list.append({
                        "start": round(current_start, 2),
                        "end": round(end, 2),
                        "text": segment_text,
                        "speaker": None,
                    })
                current_words = []
                current_start = None

    elif full_text_raw:
        # Fallback: no word timestamps - single segment
        segments_list.append({
            "start": 0.0,
            "end": round(audio_duration or 0.0, 2),
            "text": full_text_raw,
            "speaker": None,
        })
    return segments_list


# Fixed error text of a NeMo chunk for which the model returned no output
# (stored in Transcription.failed_chunks, translated when displayed).
NEMO_EMPTY_CHUNK_ERROR = gettext_noop("The model returned no output for this part")


def _record_nemo_chunk_report(transcription, chunk_report):
    """Store the chunk state of a split Parakeet/Canary run on the transcription.

    Only for runs split into more than one chunk: total_chunks plus the chunks
    that returned no output in failed_chunks (marked retryable=False, because
    retry_single_chunk re-transcribes with WhisperX and merges chunk_results,
    which NeMo runs never store). is_chunked is left False on purpose: it means
    "WhisperX/Qwen3 chunked pipeline" to the progress display, the ETA and the
    "all chunks failed" check.
    """
    total = chunk_report.get('total') or 0
    if total <= 1:
        return
    transcription.total_chunks = total
    transcription.failed_chunks = list(chunk_report.get('failed') or [])
    transcription.save(update_fields=['total_chunks', 'failed_chunks'])


# Canary decodes short speech windows instead of whole chunks: given minutes of
# audio, its decoder sometimes ends a window early and whole passages of quick
# turn-taking are lost (issue #9).
CANARY_WINDOW_SECONDS = 20.0
SPEECH_WINDOW_BATCH = 8


def _speech_window_files(wav_path: str, max_seconds: float, out_dir: str, prefix: str) -> list:
    """
    Cut the speech of a 16 kHz WAV into windows of at most max_seconds, found by
    the Silero detector that ships with faster-whisper, and write each window to
    its own WAV. Returns [(path, start, end)] with times relative to wav_path;
    empty when the file has no speech.
    """
    import wave
    import numpy as np
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    from core.apple_silicon import merge_speech_chunks

    sr = 16000
    audio = decode_audio(wav_path, sampling_rate=sr)
    stamps = get_speech_timestamps(audio, VadOptions(max_speech_duration_s=max_seconds), sampling_rate=sr)
    windows = merge_speech_chunks([(s["start"] / sr, s["end"] / sr) for s in stamps], max_seconds)
    files = []
    for n, (start, end) in enumerate(windows):
        path = os.path.join(out_dir, f"{prefix}_{n:05d}.wav")
        pcm = (np.clip(audio[int(start * sr):int(end * sr)], -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm.tobytes())
        files.append((path, start, end))
    return files


def _transcribe_nemo(audio_path: str, *, label: str, models_dir, model_subdir: str, nemo_filename: str,
                     hf_model_id: str, transcribe_kwargs: dict, attention_switching: bool,
                     chunk_report: dict = None, speech_window_seconds: float = None):
    """
    Shared NeMo pipeline for Parakeet and Canary.

    - Input is converted to 16 kHz mono WAV: NeMo (lhotse) loads audio through
      torchaudio's FFmpeg extension, which our image lacks (m4a/mp3/webm fail with
      AudioLoadingError).
    - Files longer than SiteSettings.chunk_duration_minutes are split into
      overlapping chunks (same settings as WhisperX); a 12 GB GPU cannot run a
      30 min single pass. One model load for all chunks; word timestamps are
      offset by the chunk start and de-duplicated in the overlap.
    - attention_switching (Parakeet/FastConformer only): local attention above
      5 min and a one-shot local-attention retry on CUDA OOM.
    - Word-level timestamps -> sentence segments, pyannote diarization on the
      original file, smart speaker merging.
    - speech_window_seconds (Canary): each chunk is cut into speech windows of at
      most this length (Silero detector) and the windows are decoded in batches
      of SPEECH_WINDOW_BATCH; word times are offset by chunk + window start.
      Silence between windows is not sent to the model.
    - chunk_report (optional dict, filled in place): 'total' = number of chunks,
      'failed' = chunks for which the model returned no output at all, in the
      Transcription.failed_chunks shape. A chunk with empty text (silence) is
      not a failure. An exception in a chunk still fails the whole run.
    """
    try:
        import torch
        import gc
        import nemo.collections.asr  # noqa: F401 - availability check
    except ImportError:
        raise Exception("NeMo not found. Run: pip install nemo_toolkit[asr]")

    device = WHISPER_DEVICE

    # Configure pyannote cache
    if PYANNOTE_MODELS_DIR:
        os.makedirs(PYANNOTE_MODELS_DIR, exist_ok=True)
        os.environ['HF_HOME'] = PYANNOTE_MODELS_DIR
        os.environ['HUGGINGFACE_HUB_CACHE'] = PYANNOTE_MODELS_DIR

    from core.utils import split_audio

    # Determine audio duration (ffprobe, works for any container format)
    audio_duration = get_audio_duration(audio_path) or None

    chunk_minutes, overlap_seconds = _nemo_chunk_config()
    chunk_seconds = chunk_minutes * 60
    work_dir = tempfile.mkdtemp(prefix="nemo_")
    try:
        if audio_duration and audio_duration > chunk_seconds:
            chunks = split_audio(audio_path, chunk_minutes, overlap_seconds, work_dir)
            logger.info(f"{label}: Audio {audio_duration:.0f}s split into {len(chunks)} chunks of {chunk_minutes} min")
        else:
            wav_path = os.path.join(work_dir, "audio.wav")
            if not extract_audio_from_video(audio_path, wav_path):
                raise Exception(f"{label}: failed to convert audio to WAV (ffmpeg)")
            chunks = [(wav_path, 0.0, audio_duration or 0.0)]

        asr_model = _load_nemo_model(label, models_dir, model_subdir, nemo_filename, hf_model_id)
        try:
            if device == "cuda":
                asr_model = asr_model.cuda()

            # Full attention is quadratic in audio length: 5 min already peaks at ~6 GB
            # on top of the 5 GB model, 10 min no longer fits a 12 GB GPU. Switch to
            # local (linear) attention above that; NVIDIA reports negligible WER impact.
            FULL_ATTENTION_MAX_SECONDS = 5 * 60
            longest_chunk = max((end - start) for _, start, end in chunks)
            local_attention = False

            def _use_local_attention(reason):
                nonlocal local_attention
                logger.info(f"{label}: switching to local attention mode ({reason})")
                asr_model.change_attention_model(
                    self_attention_model="rel_pos_local_attn",
                    att_context_size=[256, 256],
                )
                local_attention = True

            if attention_switching and longest_chunk > FULL_ATTENTION_MAX_SECONDS:
                _use_local_attention(f"chunk {longest_chunk:.0f}s > {FULL_ATTENTION_MAX_SECONDS}s")

            word_timestamps = []
            text_parts = []
            failed_chunks = []
            if chunk_report is not None:
                chunk_report['total'] = len(chunks)
                chunk_report['failed'] = failed_chunks
            half_overlap = overlap_seconds / 2.0
            for i, (chunk_path, chunk_start, chunk_end) in enumerate(chunks):
                logger.info(f"{label}: Transcribing chunk {i + 1}/{len(chunks)} ({chunk_start:.0f}-{chunk_end:.0f}s)...")
                if speech_window_seconds:
                    windows = _speech_window_files(chunk_path, speech_window_seconds, work_dir, f"win{i:03d}")
                    output = []
                    for b in range(0, len(windows), SPEECH_WINDOW_BATCH):
                        batch = windows[b:b + SPEECH_WINDOW_BATCH]
                        kwargs = {**transcribe_kwargs, "batch_size": len(batch)}
                        part = asr_model.transcribe([w[0] for w in batch], **kwargs) or []
                        # A window the model returned nothing for counts as silence
                        output.extend(zip(part, (w[1] for w in batch)))
                    if not windows:
                        continue
                else:
                    try:
                        output = asr_model.transcribe([chunk_path], **transcribe_kwargs)
                    except torch.OutOfMemoryError:
                        if not attention_switching or local_attention:
                            raise
                        # Last resort for a GPU shared with other models (e.g. Ollama)
                        logger.warning(f"{label}: CUDA out of memory with full attention - retrying chunk with local attention")
                        gc.collect()
                        torch.cuda.empty_cache()
                        _use_local_attention("CUDA OOM fallback")
                        output = asr_model.transcribe([chunk_path], **transcribe_kwargs)
                    output = [(output[0], 0.0)] if output else []
                if not output:
                    logger.warning(f"{label}: no output for chunk {i + 1}/{len(chunks)} "
                                   f"({chunk_start:.0f}-{chunk_end:.0f}s)")
                    failed_chunks.append({
                        "index": i,
                        "start": chunk_start,
                        "end": chunk_end,
                        "error": NEMO_EMPTY_CHUNK_ERROR,
                        "retryable": False,
                    })
                    continue
                # Overlap de-duplication: consecutive chunks share `overlap_seconds` of
                # audio; each chunk keeps the words whose midpoint lies on its side of
                # the middle of that shared region.
                lower = chunk_start + half_overlap if i > 0 else None
                upper = chunk_end - half_overlap if i < len(chunks) - 1 else None
                for result, window_start in output:
                    offset = chunk_start + window_start
                    chunk_text = getattr(result, 'text', '').strip()
                    chunk_words = list(getattr(result, 'timestamp', {}).get('word', []))
                    if not chunk_words:
                        if chunk_text:
                            text_parts.append(chunk_text)
                        continue
                    kept = []
                    for w in chunk_words:
                        start = w.get('start', 0.0) + offset
                        end = w.get('end', 0.0) + offset
                        mid = (start + end) / 2.0
                        if lower is not None and mid < lower:
                            continue
                        if upper is not None and mid >= upper:
                            continue
                        kept.append({**w, 'start': start, 'end': end})
                    word_timestamps.extend(kept)
                    text_parts.append(' '.join(w.get('word', '') for w in kept).strip())

        finally:
            # Unload model VRAM, also when a chunk failed. The class-level caches
            # must be emptied first or they keep the attention layers on the GPU.
            try:
                _clear_nemo_instance_caches(asr_model)
            except Exception as e:
                logger.warning(f"{label}: could not clear model caches: {e}")
            del asr_model
            gc.collect()
            if device == "cuda":
                torch.cuda.empty_cache()
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    logger.info(f"{label}: Transcription complete")

    full_text_raw = ' '.join(t for t in text_parts if t).strip()
    segments_list = _words_to_segments(word_timestamps, full_text_raw, audio_duration)
    logger.info(f"{label}: {len(segments_list)} segments built")

    segments_list = diarize_and_merge(segments_list, audio_path, label)
    full_text = " ".join([s["text"] for s in segments_list])

    return full_text, segments_list


def diarize_and_merge(segments_list: list, audio_path: str, label: str) -> list:
    """
    Pyannote diarization on the original file + smart merging (2+ speakers merge
    consecutive same-speaker segments). Segments need a 'speaker' key (None ok).
    Shared by the NeMo pipeline and the Apple Silicon backend.
    """
    if WHISPERX_HF_TOKEN:
        logger.info(f"{label}: Starting diarization...")
        diarize_df = run_diarization_only(audio_path)
        if len(diarize_df) > 0:
            segments_list = assign_speakers_to_segments(segments_list, diarize_df)
            logger.info(f"{label}: Diarization completed")
        else:
            logger.warning(f"{label}: No speakers detected by diarization")
    else:
        logger.warning(f"{label}: Skipping diarization (No HF Token in .env)")

    # Smart merging
    unique_speakers = set(s["speaker"] for s in segments_list if s["speaker"])
    if len(unique_speakers) > 1:
        logger.info(f"{label}: Multiple speakers ({len(unique_speakers)}), merging consecutive same-speaker segments")
        segments_list = _merge_speaker_segments(segments_list)
    elif len(unique_speakers) == 1:
        logger.info(f"{label}: Single speaker detected, keeping original segmentation")

    return segments_list


def transcribe_parakeet(audio_path: str, language: str, chunk_report: dict = None):
    """
    NVIDIA Parakeet TDT 0.6B v3 (NeMo). Language is detected automatically by the
    model; `language` is accepted only for interface parity. See _transcribe_nemo().
    """
    return _transcribe_nemo(
        audio_path,
        label="Parakeet",
        models_dir=PARAKEET_MODELS_DIR,
        model_subdir="parakeet-tdt-0.6b-v3",
        nemo_filename="parakeet-tdt-0.6b-v3.nemo",
        hf_model_id="nvidia/parakeet-tdt-0.6b-v3",
        transcribe_kwargs={"timestamps": True},
        attention_switching=True,
        chunk_report=chunk_report,
    )


def transcribe_parakeet_ultra(audio_path: str, language: str, chunk_report: dict = None):
    """
    Moondream Parakeet Ultra: a post-trained Parakeet TDT 0.6B v3 (same architecture,
    CC-BY-4.0), run through the same NeMo pipeline. Its weights are published only in
    the transformers layout, so there is no hub fallback: the .nemo file is built by
    scripts/download_parakeet_ultra_models.py (core/parakeet_convert.py).
    """
    return _transcribe_nemo(
        audio_path,
        label="Parakeet Ultra",
        models_dir=PARAKEET_MODELS_DIR,
        model_subdir="parakeet-ultra",
        nemo_filename="parakeet-ultra.nemo",
        hf_model_id=None,
        transcribe_kwargs={"timestamps": True},
        attention_switching=True,
        chunk_report=chunk_report,
    )


def transcribe_canary(audio_path: str, language: str, chunk_report: dict = None):
    """
    NVIDIA Canary 1B v2 (NeMo, EncDecMultiTask). Needs an explicit language:
    source_lang == target_lang gives plain transcription (no translation).
    No attention switching. Each chunk is decoded as speech windows of at most
    CANARY_WINDOW_SECONDS: on whole chunks Canary dropped passages of quick
    turn-taking (issue #9). See _transcribe_nemo().
    """
    return _transcribe_nemo(
        audio_path,
        label="Canary",
        models_dir=CANARY_MODELS_DIR,
        model_subdir="canary-1b-v2",
        nemo_filename="canary-1b-v2.nemo",
        hf_model_id="nvidia/canary-1b-v2",
        transcribe_kwargs={"source_lang": language, "target_lang": language, "timestamps": True, "batch_size": 1},
        attention_switching=False,
        chunk_report=chunk_report,
        speech_window_seconds=CANARY_WINDOW_SECONDS,
    )


def transcribe_openai(audio_path: str, language: str):
    """Transcribe using OpenAI Whisper API."""
    import os
    try:
        from openai import OpenAI
    except ImportError:
        raise Exception("OpenAI library not found. Run: pip install openai")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key or "your_openai_key" in api_key:
        raise Exception("OpenAI API key is missing. Add it to your .env file.")

    client = OpenAI(api_key=api_key)

    # Check file size (OpenAI limit is 25MB)
    file_size_mb = os.path.getsize(audio_path) / (1024 * 1024)
    if file_size_mb > 25:
        raise Exception(f"File is too large ({file_size_mb:.1f}MB) for OpenAI API. Limit is 25MB. Please use a local model.")

    print(f"[InkScriptio] Transcribing with OpenAI (Language: {language})...")
    
    with open(audio_path, "rb") as audio_file:
        response = client.audio.transcriptions.create(
            model="whisper-1",
            file=audio_file,
            language=language,
            response_format="verbose_json"
        )

    segments_list = []
    if hasattr(response, 'segments'):
        for segment in response.segments:
            segments_list.append({
                "start": round(segment['start'], 2),
                "end": round(segment['end'], 2),
                "text": segment['text'].strip()
            })
    
    return response.text, segments_list


@shared_task(bind=True, queue='local_queue')
@gpu_lock.holding('transcribe')
def transcribe_local_task(self, transcription_id: str):
    """
    Dedicated task for LOCAL Whisper transcription.
    Runs in 'local_queue' to prevent resource exhaustion.
    """
    return transcribe_audio_logic(self, transcription_id, force_local=True)


@shared_task(bind=True, queue='celery')
def transcribe_cloud_task(self, transcription_id: str):
    """Dedicated task for CLOUD transcription (OpenAI, Google)."""
    return transcribe_audio_logic(self, transcription_id, force_cloud=True)


@shared_task(bind=True, queue='celery')
def transcribe_audio(self, transcription_id: str):
    """
    Router task. Decides whether to send to local or cloud queue.
    """
    from core.models import Transcription
    try:
        t = Transcription.objects.get(id=transcription_id)

        # Debug logging
        print(f"[InkScriptio] ROUTER: Received task for {t.id}")
        print(f"[InkScriptio] ROUTER: Strategy={t.processing_strategy!r}, Model={t.whisper_model!r}")
        print(f"[InkScriptio] ROUTER: Expected CLOUD value={Transcription.Strategy.CLOUD!r}")
        print(f"[InkScriptio] ROUTER: Comparison result: {t.processing_strategy == Transcription.Strategy.CLOUD}")

        # Routing logic
        if t.processing_strategy == Transcription.Strategy.CLOUD:
            print(f"[InkScriptio] ROUTER: -> CLOUD queue")
            transcribe_cloud_task.delay(transcription_id)
        else:
            print(f"[InkScriptio] ROUTER: -> LOCAL queue")
            transcribe_local_task.delay(transcription_id)

    except Transcription.DoesNotExist:
        print(f"[InkScriptio] ROUTER: Transcription {transcription_id} not found")


def _retention_notice(transcription):
    """When the media file and the transcription will be deleted, for the email.

    Dates are ISO strings (the context travels through Celery as JSON). Keys are
    present only when something is going to be deleted.
    """
    from datetime import timedelta

    notice = {}
    profile = getattr(transcription.owner, 'profile', None)
    media_file = transcription.media_file
    if transcription.delete_file_after_transcription:
        notice['media_deleted_after_transcription'] = True
    elif media_file and profile and profile.effective_retention_files_days is not None:
        expires = media_file.created_at + timedelta(days=profile.effective_retention_files_days)
        notice['media_expires'] = expires.isoformat()
    if profile and profile.effective_retention_transcriptions_days is not None:
        expires = transcription.created_at + timedelta(days=profile.effective_retention_transcriptions_days)
        notice['transcription_expires'] = expires.isoformat()
    return notice


def _send_transcription_notification(transcription, notification_type, error_message=None):
    """Send email notification for transcription events if enabled."""
    try:
        if not transcription.notify_on_completion:
            return
        from core.notifications import send_notification_email
        ctx = {
            'transcription_id': str(transcription.id),
            'filename': transcription.display_filename,
            'model': transcription.get_whisper_model_display(),
        }
        if notification_type == 'transcription_completed':
            ctx.update(_retention_notice(transcription))
        if error_message:
            ctx['error_message'] = error_message
        send_notification_email.delay(notification_type, transcription.owner_id, ctx)
    except Exception as e:
        logger.warning(f"Could not queue {notification_type} email for transcription {transcription.id}: {e}")


def _fire_automation_triggers(transcription):
    """Start matching automations for a completed transcription. Never raises."""
    try:
        from core.automations import engine
        engine.evaluate_triggers(transcription)
    except Exception:
        logger.exception('Automation triggers failed for transcription %s', transcription.pk)


def _notify_automation(automation_run_id, result_id, success):
    """Tell the automation engine a summary reached a terminal state. Never raises.

    Call only after the AIToolResult row holds its final status.
    """
    if not automation_run_id:
        return
    try:
        from core.automations import engine
        engine.on_summary_finished(automation_run_id, str(result_id), success)
    except Exception:
        logger.exception('Automation callback failed for run %s', automation_run_id)


def _notify_if_terminal(automation_run_id, result_id, missing_is_failure=False):
    """Callback for a result owned by another delivery: only when it is already final."""
    from core.models import AIToolResult
    existing = AIToolResult.objects.filter(id=result_id).first()
    if existing is None:
        if missing_is_failure:
            _notify_automation(automation_run_id, result_id, False)
        return
    state = (existing.result or {}).get('status')
    if state in ('completed', 'failed'):
        _notify_automation(automation_run_id, result_id, state == 'completed')


def _owner_language_of(transcription_id):
    """Language of the transcription owner for fixed reasons stored by the summary task.

    Falls back to the site default; never raises.
    """
    from core.models import Transcription
    from core.notifications import get_user_language
    try:
        transcription = (Transcription.objects.select_related('owner__profile')
                         .filter(id=transcription_id).first())
        if transcription is not None and transcription.owner_id:
            return get_user_language(transcription.owner)
    except Exception:
        logger.exception('Could not read the owner language of transcription %s', transcription_id)
    return settings.LANGUAGE_CODE


@shared_task
def advance_run(run_id):
    """Execute the next step of an automation run (the engine commits between phases)."""
    from core.automations import engine
    engine.advance(run_id)


@shared_task
def reconcile_automation_runs():
    """Repair automation runs whose callback or task was lost (beat, every 15 min)."""
    from core.automations import engine
    return engine.reconcile_runs()


def _job_owner(transcription):
    """The user a queued job belongs to: its owner, else its media file's owner (or None)."""
    if transcription.owner_id:
        return transcription.owner
    if transcription.media_file_id and transcription.media_file:
        return transcription.media_file.owner
    return None


def transcribe_audio_logic(self, transcription_id: str, force_local=False, force_cloud=False):
    """Core transcription logic for both local and cloud processing."""
    from core.models import Transcription
    from core.transcription_policy import CLOUD_MODELS
    from core.utils import is_whisper_model_available

    try:
        transcription = Transcription.objects.select_related('media_file').get(id=transcription_id)
    except Transcription.DoesNotExist:
        return

    # Check if local model is available before starting
    if force_local and not is_whisper_model_available(transcription.whisper_model):
        transcription.fail(error_message=f"Model '{transcription.whisper_model}' is not available locally.")
        _create_transcription_log(transcription, 'failed')
        return

    # Update status to processing
    if transcription.status == Transcription.Status.PENDING:
        transcription.start_processing()

    transcription.celery_task_id = self.request.id
    transcription.save(update_fields=['celery_task_id'])

    file_path = transcription.media_file.file.path

    # Get audio duration if not already set
    if not transcription.media_file.duration_seconds:
        duration = get_audio_duration(file_path)
        if duration > 0:
            transcription.media_file.duration_seconds = int(duration)
            transcription.media_file.save(update_fields=['duration_seconds'])

    audio_path = file_path
    temp_audio = None
    processing_notes = None  # Track any processing issues (e.g., fallback chunks)

    try:
        # Check if video - extract audio first
        if transcription.media_file.mime_type.startswith('video/'):
            transcription.update_step("Extracting audio from video...")
            temp_audio = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            temp_audio.close()
            if not extract_audio_from_video(file_path, temp_audio.name):
                raise Exception("Failed to extract audio from video")
            audio_path = temp_audio.name

        # DISPATCHER
        model_choice = transcription.whisper_model
        is_cloud_model = model_choice in CLOUD_MODELS
        is_cloud_strategy = transcription.processing_strategy == Transcription.Strategy.CLOUD
        
        # Cloud Logic
        if force_cloud or (is_cloud_strategy and is_cloud_model):
            print(f"[InkScriptio] DISPATCHER: Selected CLOUD branch for {model_choice}")
            # Re-check the method policy right before audio goes to a provider
            # (secure mode or the model lists may have changed since queueing).
            # A job without a resolvable owner or profile fails closed with the same fixed message.
            from core.transcription_policy import allowed_methods
            owner = _job_owner(transcription)
            profile = getattr(owner, 'profile', None) if owner is not None else None
            if profile is None or profile.is_transcription_secure:
                logger.warning(f"Transcription {transcription.id} denied at execution time: secure_mode")
                raise Exception("Cloud processing is no longer allowed for this account.")
            if is_cloud_model and model_choice not in allowed_methods(owner)['cloud']:
                logger.warning(f"Transcription {transcription.id} denied at execution time: model_not_allowed")
                raise Exception("This cloud model is no longer enabled.")
            if model_choice in ['openai-whisper', Transcription.WhisperModel.OPENAI]:
                transcription.update_step("Processing with OpenAI Whisper...")
                full_text, segments_list = transcribe_openai(audio_path, transcription.language)
            elif model_choice in ['google-stt', Transcription.WhisperModel.GOOGLE]:
                transcription.update_step("Processing with Google Cloud STT (Chirp 3)...")
                from core.cloud_utils import transcribe_google_v2

                def status_update(message):
                    transcription.update_step(message)

                full_text, segments_list = transcribe_google_v2(
                    audio_path,
                    transcription.language,
                    status_callback=status_update
                )

                # Run pyannote diarization (same as WhisperX/Qwen3)
                if segments_list:
                    transcription.update_step("Running speaker diarization...")
                    diarize_df = run_diarization_only(audio_path)
                    if getattr(diarize_df, 'attrs', {}).get(DIARIZATION_FAILED):
                        # shown on the detail page (Transcription.get_processing_warnings)
                        processing_notes = (processing_notes or []) + [{'kind': DIARIZATION_FAILED}]
                    if len(diarize_df) > 0:
                        segments_list = assign_speakers_to_segments(segments_list, diarize_df)
                        unique_speakers = diarize_df['speaker'].nunique()
                        logger.info(f"[InkScriptio] Google STT: Diarization assigned {unique_speakers} speakers")
                        # Merge consecutive same-speaker segments
                        if unique_speakers > 1:
                            segments_list = _merge_speaker_segments(segments_list)
            elif model_choice in ['elevenlabs-stt', Transcription.WhisperModel.ELEVENLABS]:
                transcription.update_step("Processing with ElevenLabs Scribe v2...")
                from core.cloud_utils import transcribe_elevenlabs
                full_text, segments_list = transcribe_elevenlabs(audio_path, transcription.language)
            elif model_choice in ['deepgram-nova3', Transcription.WhisperModel.DEEPGRAM]:
                transcription.update_step("Processing with Deepgram Nova-3...")
                from core.cloud_utils import transcribe_deepgram
                full_text, segments_list = transcribe_deepgram(audio_path, transcription.language)
            else:
                raise Exception(f"Model {model_choice} not supported in Cloud strategy")

        # Local Logic
        else:
            print(f"[InkScriptio] DISPATCHER: Selected LOCAL branch for {model_choice}")
            # Final safety check: if we got here with a cloud model string, it's an error
            if is_cloud_model:
                raise Exception(f"Cloud model '{model_choice}' cannot be processed locally (Strategy: {transcription.processing_strategy}). Please check your configuration.")
            # Re-check the administrator's enabled local list before inference (the model
            # may have been disabled since queueing). Only known local models of a job
            # with an owner; availability and fallbacks are handled below as before.
            from core.transcription_policy import is_local_model_enabled
            if _job_owner(transcription) is not None and not is_local_model_enabled(model_choice):
                logger.warning(f"Transcription {transcription.id} denied at execution time: model_not_allowed")
                raise Exception("This model is no longer enabled.")

            from core import apple_silicon
            if apple_silicon.is_mps_worker():
                # Native macOS worker: MLX on the Metal GPU (core/apple_silicon.py)
                full_text, segments_list = apple_silicon.transcribe(transcription, audio_path)
            elif model_choice == Transcription.WhisperModel.WHISPERX or model_choice == 'whisperx-large-v3':
                transcription.update_step("Processing with WhisperX...")
                full_text, segments_list = transcribe_whisperx_chunked(transcription, audio_path)
            elif model_choice == Transcription.WhisperModel.QWEN3_ASR or model_choice == 'qwen3-asr-1.7b':
                transcription.update_step("Processing with Qwen3-ASR...")
                full_text, segments_list = transcribe_qwen3_chunked(transcription, audio_path)
            elif model_choice == Transcription.WhisperModel.PARAKEET or model_choice == 'nvidia-parakeet':
                transcription.update_step("Processing with Parakeet...")
                chunk_report = {}
                full_text, segments_list = transcribe_parakeet(
                    audio_path, transcription.language, chunk_report=chunk_report)
                _record_nemo_chunk_report(transcription, chunk_report)
            elif model_choice == Transcription.WhisperModel.PARAKEET_ULTRA:
                transcription.update_step("Processing with Parakeet Ultra...")
                chunk_report = {}
                full_text, segments_list = transcribe_parakeet_ultra(
                    audio_path, transcription.language, chunk_report=chunk_report)
                _record_nemo_chunk_report(transcription, chunk_report)
            elif model_choice == Transcription.WhisperModel.CANARY or model_choice == 'nvidia-canary-1b-v2':
                transcription.update_step("Processing with Canary...")
                chunk_report = {}
                full_text, segments_list = transcribe_canary(
                    audio_path, transcription.language, chunk_report=chunk_report)
                _record_nemo_chunk_report(transcription, chunk_report)
            else:
                transcription.update_step(f"Loading Whisper model ({model_choice})...")
                model = get_whisper_model(model_choice)
                transcription.update_step("Transcribing locally...")
                segments, info = model.transcribe(audio_path, language=transcription.language, beam_size=5)
                
                segments_list = []
                text_parts = []
                for segment in segments:
                    segments_list.append({
                        "start": round(segment.start, 2),
                        "end": round(segment.end, 2),
                        "text": segment.text.strip()
                    })
                    text_parts.append(segment.text.strip())
                full_text = " ".join(text_parts)

        # Complete or fail based on results
        transcription.refresh_from_db()
        if transcription.status != 'cancelled':
            # A chunked run with failed chunks and no text at all is a failure:
            # there is nothing to deliver, the source file must stay for a
            # retry and no automation may run on it. Only the message tells
            # "every chunk failed" from "some failed, the rest was silent".
            if transcription.is_chunked and transcription.failed_chunks and not full_text.strip():
                failed_count = len(transcription.failed_chunks)
                total = transcription.total_chunks
                first_error = str(transcription.failed_chunks[0].get('error', 'Unknown'))[:200]
                if total and failed_count < total:
                    error_msg = (f"{failed_count} of {total} chunks failed to transcribe and the rest "
                                 f"contained no speech. First error: {first_error}")
                else:
                    error_msg = f"All {failed_count} chunks failed to transcribe. First error: {first_error}"
                transcription.fail(error_message=error_msg)
                _create_transcription_log(transcription, 'failed')
                _send_transcription_notification(transcription, 'transcription_failed', error_message=error_msg)
                return

            transcription.complete(text=full_text, segments=segments_list, processing_notes=processing_notes)

            _create_transcription_log(transcription, 'completed')

            # Send completion notification
            _send_transcription_notification(transcription, 'transcription_completed')

            # Start automations while the media file still exists (its source is a condition)
            _fire_automation_triggers(transcription)

            # Delete file if requested
            if transcription.delete_file_after_transcription and transcription.media_file:
                media_file = transcription.media_file
                # Snapshot metadata before deletion
                transcription.snapshot_media_metadata(Transcription.MediaDeletedReason.AFTER_TRANSCRIPTION)
                if media_file.file:
                    logger.info(f"[InkScriptio] Deleting file after transcription: {media_file.original_filename}")
                    media_file.file.delete(save=False)
                media_file.delete()
        else:
            logger.info(f"Transcription {transcription.id} was cancelled. Skipping completion.")

    except Exception as e:
        transcription.refresh_from_db()
        if transcription.status == 'cancelled' or str(e) == "Transcription cancelled by user":
            logger.info(f"Transcription {transcription.id} cancelled. Ignoring failure.")
        else:
            transcription.fail(error_message=str(e))
            _create_transcription_log(transcription, 'failed')
            _send_transcription_notification(transcription, 'transcription_failed', error_message=str(e))
    finally:
        if temp_audio and os.path.exists(temp_audio.name):
            os.unlink(temp_audio.name)


@shared_task(bind=True, max_retries=0)
def extract_audio_task(self, file_id, action, user_id):
    """
    Extract audio from a video file as MP3.
    action: 'save' creates a new MediaFile, 'download' creates a temp file.
    """
    from core.models import MediaFile
    from django.contrib.auth.models import User
    from django.core.files.base import ContentFile
    from pathlib import Path

    try:
        media_file = MediaFile.objects.get(pk=file_id)
    except MediaFile.DoesNotExist:
        logger.error(f"[InkScriptio] extract_audio_task: MediaFile {file_id} not found")
        return

    if media_file.owner_id != user_id:
        logger.error(f"[InkScriptio] extract_audio_task: User {user_id} does not own MediaFile {file_id}")
        return

    if not media_file.file or not media_file.mime_type.startswith('video/'):
        logger.error(f"[InkScriptio] extract_audio_task: {file_id} is not a video file")
        media_file.extraction_task_id = None
        media_file.save(update_fields=['extraction_task_id'])
        return

    # Extract audio via FFmpeg
    tmp = tempfile.NamedTemporaryFile(suffix='.mp3', delete=False)
    tmp.close()

    cmd = [
        'ffmpeg', '-i', media_file.file.path,
        '-vn', '-c:a', 'libmp3lame', '-q:a', '4',
        tmp.name, '-y'
    ]

    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        logger.error(f"[InkScriptio] FFmpeg audio extraction failed for {file_id}: {e}")
        media_file.extraction_task_id = None
        media_file.save(update_fields=['extraction_task_id'])
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        return

    audio_filename = Path(media_file.original_filename).stem + '.mp3'

    if action == 'save':
        # Create a new MediaFile with the extracted audio
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            os.unlink(tmp.name)
            return

        with open(tmp.name, 'rb') as f:
            audio_content = f.read()

        new_file = MediaFile(
            owner=user,
            original_filename=audio_filename,
            mime_type='audio/mpeg',
            file_size=len(audio_content),
            extracted_from=media_file,
        )
        new_file.file.save(audio_filename, ContentFile(audio_content), save=True)

        # Extract duration
        try:
            result = subprocess.run(
                ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
                 '-of', 'default=noprint_wrappers=1:nokey=1', new_file.file.path],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0 and result.stdout.strip():
                new_file.duration_seconds = int(float(result.stdout.strip()))
                new_file.save(update_fields=['duration_seconds'])
        except Exception:
            pass

        logger.info(f"[InkScriptio] Audio extracted and saved: {audio_filename} from {media_file.original_filename}")

    else:  # action == 'download'
        # Move temp file to a known location for download
        download_dir = os.path.join(settings.MEDIA_ROOT, 'temp', 'extractions')
        os.makedirs(download_dir, exist_ok=True)
        download_path = os.path.join(download_dir, f'{file_id}.mp3')
        shutil.move(tmp.name, download_path)
        logger.info(f"[InkScriptio] Audio extracted for download: {audio_filename} from {media_file.original_filename}")

    # Clean up temp file if it still exists (save action)
    try:
        os.unlink(tmp.name)
    except OSError:
        pass

    # Clear extraction_task_id
    media_file.extraction_task_id = None
    media_file.save(update_fields=['extraction_task_id'])


@shared_task(bind=True, queue='celery')
def download_url_task(self, media_file_id: str, transcription_id: str = None, microsoft_token: str = None):
    """
    Download a file from URL asynchronously.

    Creates a real MediaFile from a placeholder (is_downloading=True).
    If transcription_id is provided, transitions it from DOWNLOADING → PENDING
    and dispatches transcribe_audio.
    """
    import os
    from django.core.files import File
    from core.models import MediaFile, Transcription

    logger.info(f"download_url_task: starting for media_file={media_file_id}")

    # Load placeholder MediaFile
    try:
        media_file = MediaFile.objects.get(pk=media_file_id)
    except MediaFile.DoesNotExist:
        logger.warning(f"download_url_task: MediaFile {media_file_id} no longer exists, aborting")
        return

    transcription = None
    if transcription_id:
        try:
            transcription = Transcription.objects.get(pk=transcription_id)
        except Transcription.DoesNotExist:
            logger.warning(f"download_url_task: Transcription {transcription_id} no longer exists")
            # Still delete the placeholder MediaFile
            media_file.delete()
            return

    # Perform the download (streaming to disk with progress updates on media_file)
    from core.utils import download_file_from_url_streaming
    download_result = download_file_from_url_streaming(
        media_file.download_url,
        media_file=media_file,
        microsoft_token=microsoft_token,
    )

    if not download_result['success']:
        error_msg = download_result.get('error', 'Download failed')
        logger.error(f"download_url_task: download failed for {media_file_id}: {error_msg}")
        media_file.delete()
        if transcription:
            transcription.fail(error_msg)
        return

    # Save the real file into the placeholder (read from temp file, delete when done)
    filename = download_result['filename']
    tmp_path = download_result['file_path']
    mime_type = download_result['mime_type']
    file_size = download_result['file_size']

    try:
        with open(tmp_path, 'rb') as f:
            media_file.file.save(filename, File(f), save=False)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    media_file.original_filename = filename
    media_file.mime_type = mime_type
    media_file.file_size = file_size
    media_file.is_downloading = False
    media_file.download_url = ''  # Clear URL after successful download
    media_file.save(update_fields=[
        'original_filename', 'mime_type', 'file_size',
        'is_downloading', 'download_url', 'file',
    ])

    logger.info(f"download_url_task: file saved for media_file={media_file_id} ({filename}, {file_size} bytes)")

    # Trigger transcription if applicable
    if transcription:
        # Reload to avoid race with cancellation — only proceed if still DOWNLOADING
        transcription.refresh_from_db(fields=['status'])
        if transcription.status != Transcription.Status.DOWNLOADING:
            logger.info(f"download_url_task: transcription {transcription_id} is {transcription.status}, not queuing")
            return
        transcription.status = Transcription.Status.PENDING
        transcription.save(update_fields=['status'])
        transcribe_audio.delay(str(transcription.pk))
        logger.info(f"download_url_task: queued transcription {transcription_id}")


@shared_task(bind=True, queue='local_queue')
@gpu_lock.holding('diarization')
def post_process_live_recording(self, transcription_id: str):
    """
    Post-process a live recording: run pyannote diarization on complete audio,
    assign speakers to existing streaming segments.
    """
    from core.models import Transcription, LiveSession
    from django.utils import timezone

    try:
        transcription = Transcription.objects.select_related('media_file').get(id=transcription_id)
    except Transcription.DoesNotExist:
        logger.error(f'Transcription {transcription_id} not found for post-processing')
        return

    if not transcription.media_file:
        transcription.diarization_pending = False
        transcription.save(update_fields=['diarization_pending'])
        _fire_automation_triggers(transcription)
        return

    temp_audio = None
    try:
        audio_path = transcription.media_file.file.path
        transcription.current_step = 'Running speaker diarization...'
        transcription.save(update_fields=['current_step'])

        # Extract audio if video
        if transcription.media_file.mime_type and transcription.media_file.mime_type.startswith('video/'):
            temp_audio = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            temp_audio.close()
            if not extract_audio_from_video(audio_path, temp_audio.name):
                raise Exception('Failed to extract audio from video')
            audio_path = temp_audio.name

        # Run pyannote diarization
        diarize_df = run_diarization_only(audio_path)

        # The transcription is already completed and editable: diarization took a
        # while, so speakers go onto the sentences as they are now, under the lock.
        from django.db import transaction
        from core import revisions
        with transaction.atomic():
            # of=self: PostgreSQL refuses to lock the nullable media_file join.
            transcription = (Transcription.objects.select_for_update(of=('self',))
                             .select_related('media_file').get(id=transcription_id))
            before_segments = transcription.segments or []
            segments = before_segments

            if diarize_df is not None and len(diarize_df) > 0:
                segments = assign_speakers_to_segments(segments, diarize_df)
                unique_speakers = diarize_df['speaker'].nunique()
                logger.info(f'[InkScriptio] Live post-process: {unique_speakers} speakers found')

                if unique_speakers > 1:
                    segments = _merge_speaker_segments(segments)

            # Update segments with speaker info (status already completed)
            transcription.segments = segments
            transcription.diarization_pending = False
            transcription.current_step = ''
            transcription.save(update_fields=['segments', 'diarization_pending', 'current_step'])
            revisions.record_system_rewrite(transcription, before_segments, transcription.text)

        # Update LiveSession
        try:
            session = LiveSession.objects.get(transcription=transcription)
            session.status = 'completed'
            session.completed_at = timezone.now()
            session.save()
        except LiveSession.DoesNotExist:
            pass

        _create_transcription_log(transcription, 'completed')

        logger.info(f'[InkScriptio] Live post-processing completed: {transcription.id}')

    except Exception as e:
        logger.error(f'[InkScriptio] Live post-processing failed: {e}')
        # Clear pending flag — transcription stays completed without speakers
        transcription.diarization_pending = False
        transcription.current_step = ''
        transcription.save(update_fields=['diarization_pending', 'current_step'])
        try:
            session = LiveSession.objects.get(transcription=transcription)
            session.status = 'completed'
            session.completed_at = timezone.now()
            session.save()
        except LiveSession.DoesNotExist:
            pass

    finally:
        if temp_audio:
            try:
                os.unlink(temp_audio.name)
            except OSError:
                pass
        # Streaming recordings were saved as completed before diarization; automations
        # wait for the speaker labels but run even when diarization failed.
        _fire_automation_triggers(transcription)


@shared_task
def cleanup_orphaned_transcriptions(on_startup=False, worker_queues=None, worker_ready_at=None):
    """
    Reconcile transcriptions and summaries whose Celery task no longer exists.
    Called on worker startup (with delay) and periodically.

    The summary cleanup runs on every invocation, also when the transcription
    part returns early (nothing in flight, worker inspection failed) or raises.
    """
    try:
        _reconcile_orphaned_transcriptions(on_startup)
    finally:
        # Summaries (queued/processing with no active Celery task)
        cleanup_orphaned_summaries(on_startup=on_startup, worker_queues=worker_queues,
                                   worker_ready_at=worker_ready_at)


def _reconcile_orphaned_transcriptions(on_startup):
    """
    - PROCESSING with no active/reserved task -> marked failed. The task started
      then died mid-run; re-running from scratch is not assumed safe here.
    - PENDING with no active/reserved task -> re-dispatched. A pending task never
      started, so re-running is safe. Done ONLY on worker startup: a legitimately
      queued PENDING is not visible via inspect active/reserved, so a periodic
      re-dispatch would double-run the backlog. On startup the surviving queued
      messages are already reserved by the time this runs (15s delay), so a
      still-PENDING one is genuinely orphaned (its prefetched message was lost
      with the old worker).
    """
    from core.models import Transcription

    processing = Transcription.objects.filter(status=Transcription.Status.PROCESSING).exclude(celery_task_id='')
    pending = (
        Transcription.objects.filter(status=Transcription.Status.PENDING).exclude(celery_task_id='')
        if on_startup else Transcription.objects.none()
    )
    if not processing.exists() and not pending.exists():
        return

    # Collect all active + reserved task IDs across all workers
    try:
        from inkscriptio.celery import app as celery_app
        inspector = celery_app.control.inspect(timeout=2.0)
        active = inspector.active() or {}
        reserved = inspector.reserved() or {}
        active_task_ids = set()
        for tasks in active.values():
            for task in tasks:
                active_task_ids.add(task['id'])
        for tasks in reserved.values():
            for task in tasks:
                active_task_ids.add(task['id'])
    except Exception as e:
        logger.warning(f"cleanup_orphaned_transcriptions: could not inspect workers, skipping ({e})")
        return

    # PROCESSING orphans -> failed
    orphaned = processing.exclude(celery_task_id__in=active_task_ids)
    count = orphaned.count()
    if count:
        # Snapshot the ephemeral rows before the bulk update below - bulk
        # QuerySet.update() bypasses fail() and its call to
        # _purge_ephemeral_media(), so ephemeral audio must be purged here
        # explicitly (regular rows are left untouched).
        ephemeral_orphaned = list(orphaned.filter(is_ephemeral=True))
        orphaned.update(
            status=Transcription.Status.FAILED,
            error_message='Task was interrupted (worker restart or crash)',
        )
        for t in ephemeral_orphaned:
            t._purge_ephemeral_media()
        logger.warning(f"cleanup_orphaned_transcriptions: marked {count} orphaned transcription(s) as failed")

    # PENDING orphans -> re-dispatch (never started, safe to re-run)
    pending_orphaned = list(pending.exclude(celery_task_id__in=active_task_ids))
    for t in pending_orphaned:
        result = transcribe_audio.delay(str(t.pk))
        # Point the record at the fresh task so a concurrent cleanup pass (another
        # worker starting at the same time) does not re-dispatch it a second time.
        Transcription.objects.filter(pk=t.pk).update(celery_task_id=result.id)
    if pending_orphaned:
        logger.warning(f"cleanup_orphaned_transcriptions: re-dispatched {len(pending_orphaned)} orphaned pending transcription(s)")

    if not count and not pending_orphaned:
        logger.info("cleanup_orphaned_transcriptions: no orphaned transcriptions found")


# A summary still 'queued' this long is no longer waiting in the broker.
SUMMARY_QUEUED_TIMEOUT_HOURS = 6
# A summary 'processing' this long is assumed dead (periodic check).
SUMMARY_PROCESSING_TIMEOUT_MINUTES = 30


def _parse_aware_datetime(value):
    """Timezone-aware datetime from an ISO string, or None when missing,
    malformed or naive. Never raises."""
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = parse_datetime(value)
    except (ValueError, TypeError):
        return None
    if parsed is None or timezone.is_naive(parsed):
        return None
    return parsed


def cleanup_orphaned_summaries(on_startup=False, worker_queues=None, worker_ready_at=None):
    """
    Find AIToolResults stuck in 'queued' or 'processing' state and mark them
    as failed. Summaries don't store celery_task_id, so we use time thresholds.

    'processing' is measured from result['processing_started_at'] (written when
    the task claims the row; created_at for rows claimed before that key existed):
      - periodic (every 10 min): failed after 30 minutes of processing;
      - on startup (after a worker restart): failed regardless of age only
        when the restarted worker consumes the summary's queue
        (summary_queue_for(llm_provider) in worker_queues), because only then
        was the task lost, and only when processing started BEFORE
        worker_ready_at (ISO time the worker became ready). The cleanup runs
        with a countdown, so a summary the restarted worker claimed in the
        meantime is alive and spared. Unknown worker_queues, a missing or
        unparseable worker_ready_at, or an unparseable processing_started_at
        fail nothing here; the periodic timeout handles those.
    'queued' rows may legitimately wait in the broker behind other summaries
    (summary_queue runs one at a time), so both paths fail them only after
    6 hours.

    Called from cleanup_orphaned_transcriptions (on worker startup + every 10 min).

    Automation runs waiting on a summary failed here are not notified directly:
    automations.engine.reconcile_runs (beat, every 15 min) fails those runs.
    """
    from datetime import timedelta

    from django.utils import timezone

    from core.models import AIToolResult
    from core.summary_service import summary_queue_for

    ready_at = _parse_aware_datetime(worker_ready_at) if on_startup else None
    worker_queues = set(worker_queues or []) if ready_at else set()
    now = timezone.now()
    queued_cutoff = now - timedelta(hours=SUMMARY_QUEUED_TIMEOUT_HOURS)
    processing_cutoff = now - timedelta(minutes=SUMMARY_PROCESSING_TIMEOUT_MINUTES)

    count = 0
    candidates = AIToolResult.objects.filter(result__status__in=['queued', 'processing'])
    for r in candidates:
        status = r.result.get('status')
        if status == 'queued':
            stale = r.created_at < queued_cutoff
        elif status == 'processing':
            raw_started = r.result.get('processing_started_at')
            parsed_started = _parse_aware_datetime(raw_started)
            started = parsed_started or r.created_at
            # Startup rule: a row without the key falls back to created_at; a
            # present but unparseable value is never failed on startup.
            startup_started = parsed_started if raw_started else r.created_at
            lost_with_worker = (
                summary_queue_for(r.llm_provider) in worker_queues
                and startup_started is not None
                and startup_started < ready_at
            )
            stale = lost_with_worker or started < processing_cutoff
        else:
            stale = False
        if stale:
            r.result['status'] = 'failed'
            r.result['error'] = 'Task was interrupted (worker restart or crash)'
            r.save(update_fields=['result'])
            count += 1

    if count:
        logger.warning(f"cleanup_orphaned_summaries: marked {count} orphaned summary(ies) as failed")
    else:
        logger.info("cleanup_orphaned_summaries: no orphaned summaries found")


# Cap per-user item lists in the retention audit event (counts stay exact)
RETENTION_AUDIT_MAX_ITEMS = 500

# Live sessions without a transcription (abandoned/failed) are purged after this many days
LIVE_SESSION_ORPHAN_DAYS = 2
# Webhook delivery rows are kept this many days after readable_until.
WEBHOOK_DELIVERY_KEEP_DAYS = 30


@shared_task
def cleanup_expired_files(dry_run=False, report=None):
    """
    Delete expired files and transcriptions based on retention settings.
    Run daily via Celery Beat.

    With dry_run=True nothing is deleted or written (no snapshots, no audit
    events, no files removed); the same selection is only counted and the
    result says "Would delete". A dict passed as report receives the
    breakdown: 'users' (one entry per affected user) and
    'transcription_ids' (transcriptions the cleanup selects).
    """
    from django.utils import timezone
    from datetime import timedelta
    from django.db import transaction
    from django.db.models import Q
    from accounts.models import AuditEvent
    from core.models import MediaFile, Transcription, UserProfile

    now = timezone.now()
    deleted_files = 0
    deleted_transcriptions = 0
    if report is None:
        report = {}
    report['users'] = []
    report['transcription_ids'] = set()
    verb = 'Would delete' if dry_run else 'Deleting'

    for profile in UserProfile.objects.select_related('user'):
        user = profile.user
        audit_files = []
        audit_transcriptions = []

        # Delete expired media files
        retention_files = profile.effective_retention_files_days
        files_count = 0
        if retention_files is not None:
            cutoff = now - timedelta(days=retention_files)
            expired = MediaFile.objects.filter(
                owner=user,
                created_at__lt=cutoff
            )
            files_count = expired.count()
            if files_count > 0:
                logger.info(f"[InkScriptio] {verb} {files_count} expired files for user {user.username}")
                audit_files = [
                    {'id': str(pk), 'filename': name}
                    for pk, name in expired.values_list('pk', 'original_filename')[:RETENTION_AUDIT_MAX_ITEMS]
                ]
                if not dry_run:
                    # One file at a time, decided again on the locked row: a file
                    # that got another owner meanwhile (transfer of ownership)
                    # follows that owner's retention, not this one
                    files_count = 0
                    for file_id in list(expired.values_list('pk', flat=True)):
                        with transaction.atomic():
                            media = MediaFile.objects.select_for_update().filter(
                                pk=file_id, owner=user, created_at__lt=cutoff).first()
                            if media is None:
                                continue
                            # Transcriptions survive (SET_NULL) - keep file metadata on them first
                            for t in Transcription.objects.filter(media_file=media):
                                t.snapshot_media_metadata(Transcription.MediaDeletedReason.RETENTION)
                            media.delete()
                            files_count += 1
                deleted_files += files_count

        # Delete expired transcriptions (keeps file, deletes transcription record)
        retention_trans = profile.effective_retention_transcriptions_days
        trans_count = 0
        if retention_trans is not None:
            cutoff = now - timedelta(days=retention_trans)
            # Match by owner: transcriptions whose file was already deleted have media_file=NULL
            expired = Transcription.objects.filter(
                Q(owner=user) | Q(owner__isnull=True, media_file__owner=user),
                created_at__lt=cutoff
            ).select_related('media_file')
            trans_count = expired.count()
            if trans_count > 0:
                logger.info(f"[InkScriptio] {verb} {trans_count} expired transcriptions for user {user.username}")
                audit_transcriptions = [
                    {'id': str(t.pk), 'filename': str(t.display_filename)}
                    for t in expired[:RETENTION_AUDIT_MAX_ITEMS]
                ]
                expired_ids = list(expired.values_list('pk', flat=True))
                if not dry_run:
                    # As with files: each row decided again under its lock
                    remaining = []
                    for transcription_id in expired_ids:
                        with transaction.atomic():
                            row = Transcription.objects.select_for_update(of=('self',)).filter(
                                Q(owner=user) | Q(owner__isnull=True, media_file__owner=user),
                                pk=transcription_id, created_at__lt=cutoff).first()
                            if row is None:
                                continue
                            row.delete()
                            remaining.append(transcription_id)
                    expired_ids = remaining
                    trans_count = len(expired_ids)
                report['transcription_ids'].update(expired_ids)
                deleted_transcriptions += trans_count

        if files_count or trans_count:
            report['users'].append({
                'username': user.username,
                'retention_files_days': retention_files,
                'retention_transcriptions_days': retention_trans,
                'files': files_count,
                'transcriptions': trans_count,
            })
        if (files_count or trans_count) and not dry_run:
            AuditEvent.log(
                AuditEvent.EventType.RETENTION_CLEANUP,
                user=user,
                details={
                    'retention_files_days': retention_files,
                    'retention_transcriptions_days': retention_trans,
                    'files_deleted': files_count,
                    'transcriptions_deleted': trans_count,
                    'files': audit_files,
                    'transcriptions': audit_transcriptions,
                },
            )

    # Delete expired AI summaries (global setting, not per-user)
    deleted_summaries = 0
    try:
        from core.models import AIToolResult, SiteSettings
        site = SiteSettings.get()
        if site.default_retention_summaries_days is not None:
            cutoff = now - timedelta(days=site.default_retention_summaries_days)
            expired_summaries = AIToolResult.objects.filter(created_at__lt=cutoff)
            if dry_run:
                # A real run deletes the transcriptions above first and their
                # summaries go with them (CASCADE), so they are not counted here
                expired_summaries = expired_summaries.exclude(
                    transcription_id__in=report['transcription_ids'])
            count = expired_summaries.count()
            if count > 0:
                logger.info(f"[InkScriptio] {verb} {count} expired AI summaries")
                if not dry_run:
                    expired_summaries.delete()
                deleted_summaries = count
    except Exception as e:
        logger.warning(f"[InkScriptio] Failed to clean up expired summaries: {e}")

    # Delete orphaned live sessions: their streaming_segments hold transcript text.
    # Sessions linked to a transcription go away with it (CASCADE); unlinked ones
    # (abandoned / failed uploads) are kept only briefly.
    deleted_live_sessions = 0
    try:
        from core.models import LiveSession
        orphan_cutoff = now - timedelta(days=LIVE_SESSION_ORPHAN_DAYS)
        orphaned_sessions = LiveSession.objects.filter(
            transcription__isnull=True, started_at__lt=orphan_cutoff
        )
        if dry_run:
            deleted_live_sessions = orphaned_sessions.count()
        else:
            deleted_live_sessions = orphaned_sessions.delete()[0]
        if deleted_live_sessions:
            logger.info(f"[InkScriptio] {verb} {deleted_live_sessions} orphaned live sessions")
    except Exception as e:
        logger.warning(f"[InkScriptio] Failed to clean up orphaned live sessions: {e}")

    # Delete webhook delivery rows 30 days after their read grant ended. Done here,
    # not by the audit cleanup, which can be switched off. Logged on its own line:
    # the returned counts string stays as it is.
    try:
        from core.models import WebhookDelivery
        old_deliveries = WebhookDelivery.objects.filter(
            readable_until__lt=now - timedelta(days=WEBHOOK_DELIVERY_KEEP_DAYS))
        if dry_run:
            deleted_deliveries = old_deliveries.count()
        else:
            deleted_deliveries = old_deliveries.delete()[0]
        if deleted_deliveries:
            logger.info(f"[InkScriptio] {verb} {deleted_deliveries} old webhook delivery rows")
    except Exception as e:
        logger.warning(f"[InkScriptio] Failed to clean up webhook delivery rows "
                       f"({type(e).__name__})")

    # Delete expired temporary audio extractions (older than 1 hour)
    deleted_extractions = 0
    try:
        extractions_dir = os.path.join(settings.MEDIA_ROOT, 'temp', 'extractions')
        if os.path.isdir(extractions_dir):
            one_hour_ago = now.timestamp() - 3600
            for filename in os.listdir(extractions_dir):
                filepath = os.path.join(extractions_dir, filename)
                if os.path.isfile(filepath) and os.path.getmtime(filepath) < one_hour_ago:
                    if not dry_run:
                        os.unlink(filepath)
                    deleted_extractions += 1
            if deleted_extractions:
                logger.info(f"[InkScriptio] {verb} {deleted_extractions} expired audio extractions")
    except Exception as e:
        logger.warning(f"[InkScriptio] Failed to clean up temp extractions: {e}")

    counts = (f"{deleted_files} files, {deleted_transcriptions} transcriptions, {deleted_summaries} summaries, "
              f"{deleted_live_sessions} live sessions, {deleted_extractions} extractions")
    if dry_run:
        logger.info(f"[InkScriptio] Cleanup dry run, nothing deleted: would delete {counts}")
        return f"Would delete {counts}"
    logger.info(f"[InkScriptio] Cleanup complete: {counts} deleted")
    return f"Deleted {counts}"


@shared_task
def cleanup_audit_logs():
    """
    Enforce SiteSettings.audit_retention_days on audit trails (GDPR minimisation,
    NIS2 keeps logs for a defined period): delete auditlog LogEntry and AuditEvent
    rows older than the cutoff and strip filenames from usage statistics
    (TranscriptionLog / SummaryLog keep their numbers for reports).
    The cleanup itself is recorded as an AUDIT_LOG_CLEANUP event.
    Run daily via Celery Beat.
    """
    from django.utils import timezone
    from datetime import timedelta
    from auditlog.models import LogEntry
    from accounts.models import AuditEvent
    from core.models import SiteSettings, SummaryLog, TranscriptionLog

    days = SiteSettings.get().audit_retention_days
    if days is None:
        return "Audit retention disabled"

    cutoff = timezone.now() - timedelta(days=days)
    deleted_log_entries = LogEntry.objects.filter(timestamp__lt=cutoff).delete()[0]
    deleted_events = AuditEvent.objects.filter(timestamp__lt=cutoff).delete()[0]
    anonymized_transcription_logs = (TranscriptionLog.objects
                                     .filter(created_at__lt=cutoff)
                                     .exclude(original_filename='')
                                     .update(original_filename=''))
    anonymized_summary_logs = (SummaryLog.objects
                               .filter(created_at__lt=cutoff)
                               .exclude(transcription_filename='')
                               .update(transcription_filename=''))

    counts = {
        'audit_retention_days': days,
        'log_entries_deleted': deleted_log_entries,
        'audit_events_deleted': deleted_events,
        'transcription_logs_anonymized': anonymized_transcription_logs,
        'summary_logs_anonymized': anonymized_summary_logs,
    }
    try:
        from core.automations import engine
        counts['automation_runs_deleted'] = engine.purge_old_runs(days)
    except Exception:
        logger.exception('Automation run purge failed')
    if any(v for k, v in counts.items() if k != 'audit_retention_days'):
        AuditEvent.log(AuditEvent.EventType.AUDIT_LOG_CLEANUP, details=counts)
    logger.info(f"[InkScriptio] Audit log cleanup: {counts}")
    return counts


@shared_task
def cleanup_expired_notes(dry_run=False, exclude_ids=()):
    """Purge ephemeral device notes older than SiteSettings.note_retention_hours.

    Terminal notes are deleted outright. Non-terminal notes past the full TTL are
    genuinely stuck (real note transcription takes seconds/minutes) - revoke the
    Celery task first, then delete, so a live worker never hits a deleted row.

    With dry_run=True the notes are only counted: no task is revoked and
    nothing is deleted. exclude_ids skips notes already counted elsewhere
    (the retention dry run reports them as transcriptions).
    """
    from datetime import timedelta
    from django.utils import timezone
    from core.models import Transcription, SiteSettings
    from inkscriptio.celery import app as celery_app

    hours = SiteSettings.get().note_retention_hours
    cutoff = timezone.now() - timedelta(hours=hours)
    terminal = {Transcription.Status.COMPLETED, Transcription.Status.FAILED,
                Transcription.Status.CANCELLED}
    expired = Transcription.objects.filter(is_ephemeral=True, created_at__lt=cutoff)
    if dry_run:
        count = expired.exclude(pk__in=list(exclude_ids)).count()
        logger.info('[InkScriptio] Note cleanup dry run, nothing deleted: would purge %d notes', count)
        return f"Would delete {count} expired notes"
    deleted = 0
    for note in expired:
        if note.status not in terminal and note.celery_task_id:
            celery_app.control.revoke(note.celery_task_id, terminate=True, signal='SIGKILL')
        if note.media_file is not None:
            note.media_file.delete()
        note.delete()
        deleted += 1
    logger.info('[InkScriptio] Purged %d expired ephemeral notes', deleted)
    return f"Deleted {deleted} expired notes"



def _owns_chunk_retry(entry, retry_token):
    """True when the failed entry is marked for this retry request (or for none, for a task without a token)."""
    return entry.get('retry_token') == retry_token


def _chunk_retry_range(entry):
    """(start, end) of a failed entry; None when it has no range; False when the range is unusable."""
    import math

    start, end = entry.get('start'), entry.get('end')
    if start is None and end is None:
        return None
    try:
        for value in (start, end):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                return False
        if not 0 <= start < end:
            return False
    except OverflowError:
        return False
    return start, end


def _finish_chunk_retry(transcription_id, chunk_index, recovered, overlap_seconds=0, retry_token=None,
                        result=None, failed_info=None):
    """Store and publish the outcome of a single-chunk retry in one transaction.

    The chunk result (or the new failure details) is written only here, after
    the ownership check on the locked row, so a retry that lost the chunk to a
    newer request leaves no trace a later retry could publish.

    Recovered: the merged text and segments are written together with the
    removal of the failed entry, so the gap never disappears before the text
    is there. Not recovered: the failed entry stays (one per chunk) and the
    "being retried" mark of this request is cleared. Only the fields the
    retry owns are written. Returns True when the automation triggers should
    fire: the last gap was closed, or a failed transcription became completed.
    """
    from django.db import transaction
    from django.utils import timezone
    from core.models import Transcription
    from core.utils import is_indexed_chunk_result, merge_chunk_results

    with transaction.atomic():
        row = Transcription.objects.select_for_update().filter(id=transcription_id).first()
        if row is None:
            logger.info("retry_single_chunk: transcription was deleted during the retry")
            return False

        failed = list(row.failed_chunks or [])
        positions = [i for i, c in enumerate(failed) if c.get('index') == chunk_index]
        if not positions:
            # Nothing to publish against: the gap was closed or removed meanwhile.
            return False
        if not _owns_chunk_retry(failed[positions[-1]], retry_token):
            # A newer request took the chunk over (this task waited longer
            # than the mark lasts): its outcome belongs to that request.
            logger.info(f"retry_single_chunk: chunk {chunk_index} belongs to a newer request, leaving it")
            return False

        if not recovered:
            entries = []
            for i, entry in enumerate(failed):
                if entry.get('index') == chunk_index:
                    if i != positions[-1]:
                        continue  # older duplicate of the same chunk
                    entry = {k: v for k, v in entry.items()
                             if k not in ('retry_requested_at', 'retry_token')}
                    if failed_info:
                        # Latest error of this retry; the stored range stays.
                        entry.update({k: failed_info[k] for k in ('error', 'retries') if k in failed_info})
                entries.append(entry)
            row.failed_chunks = entries
            row.save(update_fields=['failed_chunks'])
            return False

        others = [c for c in failed if c.get('index') != chunk_index]
        fields = ['failed_chunks', 'text', 'segments']
        if result is not None:
            row.chunk_results = [
                item for item in (row.chunk_results or [])
                if not (is_indexed_chunk_result(item) and item['index'] == chunk_index)
            ] + [result]
            fields.append('chunk_results')
        full_text, merged_segments = merge_chunk_results(row.chunk_results, overlap_seconds)
        before_segments, before_text = row.segments, row.text
        row.failed_chunks = others
        row.text = full_text
        row.segments = merged_segments

        # Same rule as the first run: a chunked transcription with usable
        # text is completed. A cancelled one is left alone.
        promoted = row.status == Transcription.Status.FAILED and bool(full_text.strip())
        if promoted:
            row.status = Transcription.Status.COMPLETED
            row.error_message = ''
            fields += ['status', 'error_message']
        complete = row.status == Transcription.Status.COMPLETED and not others
        if promoted or complete:
            row.completed_at = timezone.now()
            fields.append('completed_at')
        row.save(update_fields=fields)
        # The sentences were rebuilt from the chunks: edits made meanwhile are kept
        # in the history and open pages get a conflict instead of a wrong sentence.
        from core import revisions
        revisions.record_system_rewrite(row, before_segments, before_text)
        # A failed transcription that now has usable text is completed the
        # same way a first run with gaps is, so the triggers fire here too;
        # one run per automation and transcription keeps a later call (when
        # the last gap closes) from running anything twice.
        return complete or promoted

@shared_task(bind=True, queue='local_queue')
@gpu_lock.holding('chunk-retry')
def retry_single_chunk(self, transcription_id: str, chunk_index: int, retry_token: str = None):
    """Retry a specific failed chunk (WhisperX chunked transcriptions).

    The transcription keeps its status while the chunk is retried: it stays
    usable, the orphan cleanup and running automations are not affected and a
    cancel or delete by the user is never overwritten. The failed entry is
    removed in the same transaction that publishes the recovered text; on any
    failure it stays and the "being retried" mark of this request is cleared.
    """
    from core.models import Transcription, SiteSettings
    from core.utils import split_audio, extract_audio_range
    import tempfile
    import shutil
    import pandas as pd

    try:
        transcription = Transcription.objects.get(id=transcription_id)
    except Transcription.DoesNotExist:
        logger.info("retry_single_chunk: transcription is gone, skipping")
        return

    # The view keeps the failed entry until the chunk is recovered. A task for
    # a chunk that is no longer listed (already recovered, or queued twice)
    # must not split, transcribe and store the chunk again.
    # The newest entry of the chunk is the valid one (same rule as the view
    # and _finish_chunk_retry).
    entry = next((c for c in reversed(transcription.failed_chunks or []) if c.get('index') == chunk_index), None)
    if entry is None:
        logger.info(f"retry_single_chunk: chunk {chunk_index} is not marked as failed, skipping")
        return

    if not _owns_chunk_retry(entry, retry_token):
        logger.info(f"retry_single_chunk: chunk {chunk_index} is marked for another request, skipping")
        return

    def give_up():
        try:
            _finish_chunk_retry(transcription_id, chunk_index, recovered=False, retry_token=retry_token)
        except Exception:
            logger.exception("retry_single_chunk: could not clear the retry mark")

    chunk_dir = None
    try:
        if not transcription.media_file:
            logger.warning("retry_single_chunk: media file is gone, cannot retry")
            give_up()
            return

        if not transcription.supports_chunk_retry:
            logger.warning("retry_single_chunk: single-chunk retry is not supported for this transcription")
            give_up()
            return

        # WhisperX may have been disabled since the retry was queued (same
        # re-check as in transcribe_audio_logic).
        from core.transcription_policy import is_local_model_enabled
        if _job_owner(transcription) is not None and not is_local_model_enabled(
                Transcription.WhisperModel.WHISPERX):
            logger.warning(f"retry_single_chunk: transcription {transcription_id} denied at execution time: "
                           "model_not_allowed")
            give_up()
            return

        chunk_range = _chunk_retry_range(entry)
        if chunk_range is False:
            logger.error(f"retry_single_chunk: chunk {chunk_index} has an unusable range, cannot retry")
            give_up()
            return

        audio_path = transcription.media_file.file.path
        site_settings = SiteSettings.get()
        chunk_dir = tempfile.mkdtemp(prefix='inkscriptio_retry_')

        if chunk_range:
            start, end = chunk_range
            # Cut exactly the range recorded as missing. Re-splitting with the
            # current chunk settings would retry another range when the
            # settings changed since the transcription ran.
            chunk_path = extract_audio_range(
                audio_path, start, end, os.path.join(chunk_dir, f"chunk_{chunk_index:03d}.wav"))
            chunk_info = (chunk_path, start, end)
        else:
            chunks = split_audio(
                audio_path,
                site_settings.chunk_duration_minutes,
                site_settings.chunk_overlap_seconds,
                chunk_dir
            )
            if chunk_index >= len(chunks):
                logger.error(f"Chunk index {chunk_index} out of range")
                give_up()
                return
            chunk_info = chunks[chunk_index]

        diarization_df = pd.DataFrame(transcription.diarization_result) if transcription.diarization_result else pd.DataFrame()

        outcome = {}
        recovered = process_chunk_with_retry(
            transcription, chunk_info, chunk_index,
            diarization_df, transcription.language,
            max_retries=3, outcome=outcome
        )
        fire = _finish_chunk_retry(
            transcription_id, chunk_index, recovered=recovered,
            overlap_seconds=site_settings.chunk_overlap_seconds, retry_token=retry_token,
            result=outcome.get('result'), failed_info=outcome.get('failed_info'))

    except Exception:
        # Splitting, transcription or publishing failed: the gap stays listed
        # and can be retried again right away.
        give_up()
        raise

    finally:
        if chunk_dir:
            shutil.rmtree(chunk_dir, ignore_errors=True)

    if fire:
        completed = Transcription.objects.filter(id=transcription_id).first()
        if completed is not None:
            _fire_automation_triggers(completed)


@shared_task(bind=True, max_retries=0)
def generate_summary_task(self, transcription_id, template_id, provider="ollama", result_id=None,
                          automation_run_id=None):
    """
    Vygeneruje sumarizaci přepisu pomocí AI modelu.

    Args:
        transcription_id: UUID transcription (string)
        template_id: UUID summary template (string)
        provider: "ollama" | "openai" | "anthropic"
        result_id: UUID of pre-created AIToolResult (None = create new, for backward compat)
        automation_run_id: UUID of the AutomationRun that started this summary (called back when final)

    Returns:
        dict: {"success": True, "result_id": uuid}

    Raises:
        Exception: Pokud generování selže
    """
    from django.utils import timezone
    from core.models import Transcription, SiteSettings, SummaryTemplate, AIToolResult
    from core.ollama_utils import generate_summary_with_ollama
    from accounts.api_auth import SIGN_IN_REASON, outward_blocked
    from core.summary_service import SummaryNotAllowed, check_summary_policy

    logger.info(
        f"Starting summary generation: transcription={transcription_id}, "
        f"template={template_id}, provider={provider}"
    )

    try:
        # 1. Load objects
        transcription = Transcription.objects.get(id=transcription_id)
        template = SummaryTemplate.objects.get(id=template_id)
        site_settings = SiteSettings.get()

        # Validate transcription is completed
        if transcription.status != Transcription.Status.COMPLETED:
            raise ValueError(
                f"Transcription must be completed (current status: {transcription.status})"
            )

        # Validate transcription has text
        if not transcription.text:
            raise ValueError("Transcription has no text content")

        # 2. Load existing AIToolResult (created by view with status="queued")
        #    or create one for backward compatibility (direct task calls)
        if result_id:
            # Claim the result once: only a still-queued result is processed, so a
            # duplicate task delivery cannot send the text to a provider twice.
            # processing_started_at lets the orphan cleanup tell a long-running summary
            # from one that is still waiting in the broker.
            processing_started_at = timezone.now().isoformat()
            claimed = AIToolResult.objects.filter(
                id=result_id, result__status='queued'
            ).update(result={"status": "processing",
                             "processing_started_at": processing_started_at})
            if not claimed:
                if not AIToolResult.objects.filter(id=result_id).exists():
                    logger.warning(f"AIToolResult {result_id} not found (may have been deleted), skipping")
                    _notify_automation(automation_run_id, result_id, False)
                    return {"success": False, "error": "AIToolResult not found"}
                logger.warning(f"AIToolResult {result_id} is not queued, skipping duplicate delivery")
                # The first delivery owns the outcome; only repeat it when already final.
                _notify_if_terminal(automation_run_id, result_id)
                return {"success": False, "error": "AIToolResult already claimed"}
            result = AIToolResult.objects.get(id=result_id)
            logger.info(f"Loaded AIToolResult {result.id}, status: queued -> processing")
        else:
            processing_started_at = timezone.now().isoformat()
            result = AIToolResult.objects.create(
                transcription=transcription,
                tool_type=AIToolResult.ToolType.SUMMARY,
                template=template,
                llm_provider=provider,
                result={"status": "processing", "processing_started_at": processing_started_at}
            )
            logger.info(f"Created AIToolResult {result.id} for summary generation")

        # 2b. Re-check authorization right before any text goes to a provider
        #     (settings, secure mode or template access may have changed since queueing)
        try:
            # The denial message is stored on the result: render it in the owner's language.
            with translation.override(_owner_language_of(transcription.id)):
                check_summary_policy(transcription.owner, transcription, template, provider,
                                     site_settings)
                # Automation summaries to a cloud provider need a recent web sign-in
                # (manual summaries are started by a signed-in person).
                checked_last_login = transcription.owner.last_login
                if (automation_run_id and provider != 'ollama'
                        and outward_blocked(transcription.owner, site_settings)):
                    from core.automations.actions import notify_outward_skipped
                    notify_outward_skipped(transcription.owner, checked_last_login)
                    raise SummaryNotAllowed(
                        str(SIGN_IN_REASON), 'sign_in_expired', 403)
        except SummaryNotAllowed as denied:
            logger.warning(f"Summary {result.id} denied at execution time: {denied.code}")
            result.result = {"status": "failed", "error": denied.message}
            result.save(update_fields=['result'])
            _create_summary_log(result, transcription, 'failed')
            _notify_automation(automation_run_id, result.id, False)
            return {"success": False, "error": denied.message, "error_code": denied.code}

        # Construct progress key for Redis tracking
        progress_key = f"summary_progress:{result.id}"

        # 3. Select model: use large (CPU) model for long texts, default (GPU) otherwise
        ollama_model_name = site_settings.ollama_model
        if site_settings.ollama_model_large:
            # Czech averages ~2.5 chars/token; reserve 4k tokens for prompt+response
            estimated_tokens = len(transcription.text) / 2.5
            gpu_context_limit = 45000  # 48k context window - 3k buffer for system prompt + output
            if estimated_tokens > gpu_context_limit:
                ollama_model_name = site_settings.ollama_model_large
                logger.info(
                    f"Text ~{int(estimated_tokens)} tokens exceeds GPU limit ({gpu_context_limit}), "
                    f"using large model: {ollama_model_name}"
                )

        # 3b. Save model info early so polling endpoint can return it
        if provider == "anthropic":
            result.model_name = site_settings.anthropic_model
            result.result = {
                "status": "processing",
                "processing_started_at": processing_started_at,
                "model": site_settings.anthropic_model,
            }
        else:
            is_large = (
                site_settings.ollama_model_large
                and ollama_model_name == site_settings.ollama_model_large
            )
            result.model_name = ollama_model_name
            result.result = {
                "status": "processing",
                "processing_started_at": processing_started_at,
                "model": ollama_model_name,
                "is_large_model": is_large,
            }
        result.save(update_fields=['model_name', 'result'])

        # 4. Generate summary based on provider
        if provider == "ollama":
            # optional shared GPU lock: evict foreign models so the summary model gets the GPU
            with gpu_lock.held('summary', ollama_url=site_settings.ollama_base_url,
                               enabled=settings.GPU_LOCK_SUMMARY):
                summary_data = generate_summary_with_ollama(
                    text=transcription.text,
                    template_prompt=template.prompt,
                    model_name=ollama_model_name,
                    base_url=site_settings.ollama_base_url,
                    language=transcription.language,
                    progress_key=progress_key
                )
            result.model_name = summary_data["model"]
            result.tokens_used = summary_data["tokens"]
            result.generation_time_seconds = summary_data["generation_time"]
            result.result = {
                "status": "completed",
                "text": summary_data["text"]
            }

        elif provider == "openai":
            # TODO: Implementovat v budoucnu
            raise NotImplementedError("OpenAI provider not yet implemented")

        elif provider == "anthropic":
            from core.anthropic_utils import generate_summary_with_anthropic
            api_key = site_settings.effective_anthropic_api_key
            if not api_key:
                raise ValueError("Anthropic API key is not configured")
            summary_data = generate_summary_with_anthropic(
                prompt=template.prompt,
                text=transcription.text,
                model_name=site_settings.anthropic_model,
                api_key=api_key,
                language=transcription.language,
            )
            result.model_name = summary_data["model"]
            result.tokens_used = summary_data["tokens"]
            result.generation_time_seconds = summary_data["generation_time"]
            result.result = {
                "status": "completed",
                "text": summary_data["text"],
                "input_tokens": summary_data.get("input_tokens"),
                "output_tokens": summary_data.get("output_tokens"),
                "max_output_tokens": summary_data.get("max_output_tokens"),
                "truncated": summary_data.get("truncated", False),
            }

        else:
            raise ValueError(f"Unknown provider: {provider}")

        # 5. Save result
        result.save()
        _create_summary_log(result, transcription, 'completed')

        logger.info(
            f"Summary generated successfully: {result.id} "
            f"({result.tokens_used} tokens, {result.generation_time_seconds:.1f}s)"
        )
        _notify_automation(automation_run_id, result.id, True)

        return {
            "success": True,
            "result_id": str(result.id),
            "tokens": result.tokens_used,
            "generation_time": result.generation_time_seconds
        }

    except Exception as e:
        logger.error(f"Failed to generate summary: {e}", exc_info=True)

        # Mark result as failed - frontend will show error and auto-delete
        if 'result' in locals():
            result.result = {
                "status": "failed",
                "error": str(e)
            }
            result.save()
            if 'transcription' in locals():
                _create_summary_log(result, transcription, 'failed')
            logger.info(f"Marked AIToolResult {result.id} as failed")
            _notify_automation(automation_run_id, result.id, False)
        elif result_id:
            # Failed before the result was claimed (no text, template deleted, transcription
            # not completed): the row would stay queued, so fail it here (compare-and-set).
            try:
                from django.utils.translation import gettext as _
                with translation.override(_owner_language_of(transcription_id)):
                    reason = _("The summary could not be started")
                moved = AIToolResult.objects.filter(id=result_id, result__status='queued').update(
                    result={"status": "failed", "error": reason})
                if moved:
                    logger.info(f"Marked unclaimed AIToolResult {result_id} as failed")
                    _notify_automation(automation_run_id, result_id, False)
                else:
                    # Owned by another delivery: report only a final state
                    _notify_if_terminal(automation_run_id, result_id, missing_is_failure=True)
            except Exception:
                logger.exception('Could not fail unclaimed summary %s', result_id)

        # Re-raise to mark Celery task as failed
        raise


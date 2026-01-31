import os
import subprocess
import tempfile
import logging
from celery import shared_task
from django.conf import settings

logger = logging.getLogger(__name__)

# Import cloud utilities
try:
    from core.cloud_utils import transcribe_google_v2
except ImportError:
    pass # Handle gracefully if pydub/google not installed yet

# Whisper configuration from environment
WHISPER_DEVICE = getattr(settings, 'WHISPER_DEVICE', 'cpu')
WHISPER_COMPUTE = getattr(settings, 'WHISPER_COMPUTE', 'int8')
WHISPER_MODELS_DIR = getattr(settings, 'WHISPER_MODELS_DIR', None)
WHISPER_LOCAL_FILES_ONLY = getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False)
WHISPERX_HF_TOKEN = getattr(settings, 'WHISPERX_HF_TOKEN', None)
PYANNOTE_MODELS_DIR = getattr(settings, 'PYANNOTE_MODELS_DIR', None)

# Model cache - load once per worker
_model_cache = {}


def get_whisper_model(model_size: str):
    """Get or create cached Whisper model."""
    from faster_whisper import WhisperModel

    # Safety check: ensure we are not trying to load a cloud model as a local one
    supported_local_models = [
        'tiny', 'tiny.en', 'base', 'base.en', 'small', 'small.en', 
        'medium', 'medium.en', 'large-v1', 'large-v2', 'large-v3', 'large', 'turbo',
        'whisperx-large-v3'
    ]
    if model_size not in supported_local_models:
        raise ValueError(f"Model '{model_size}' is not a valid local Whisper model size.")

    if model_size not in _model_cache:
        print(f"[Inkscriptio] Loading Whisper model: {model_size} (device={WHISPER_DEVICE}, compute={WHISPER_COMPUTE}, local_only={WHISPER_LOCAL_FILES_ONLY})")
        
        # Ensure models directory exists if specified
        if WHISPER_MODELS_DIR and not os.path.exists(WHISPER_MODELS_DIR):
            os.makedirs(WHISPER_MODELS_DIR, exist_ok=True)

        _model_cache[model_size] = WhisperModel(
            model_size,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE,
            download_root=WHISPER_MODELS_DIR,
            local_files_only=WHISPER_LOCAL_FILES_ONLY
        )
    return _model_cache[model_size]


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
        else:
            # Different speaker - save current and start new
            merged.append(current)
            current = seg.copy()

    # Don't forget the last segment
    if current is not None:
        merged.append(current)

    return merged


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
    batch_size = 16  # reduce if low on GPU mem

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
        model = whisperx.load_model(model_size, device, compute_type=compute_type, download_root=WHISPER_MODELS_DIR)

        logger.info("WhisperX: Transcribing...")
        audio = whisperx.load_audio(audio_path)
        result = model.transcribe(audio, batch_size=batch_size, language=language)

        # Cleanup model to free VRAM for alignment/diarization
        del model
        gc.collect()

        # 2. Align whisper output
        logger.info("WhisperX: Aligning...")
        model_a, metadata = whisperx.load_align_model(language_code=language, device=device)
        result = whisperx.align(result["segments"], model_a, metadata, audio, device, return_char_alignments=False)

        del model_a
        gc.collect()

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
        print(f"[Inkscriptio] FFmpeg error: {e.stderr.decode()}")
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
        print(f"[Inkscriptio] ffprobe error: {e}")
        return 0.0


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

    print(f"[Inkscriptio] Transcribing with OpenAI (Language: {language})...")
    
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
        print(f"[Inkscriptio] ROUTER: Received task for {t.id}")
        print(f"[Inkscriptio] ROUTER: Strategy={t.processing_strategy!r}, Model={t.whisper_model!r}")
        print(f"[Inkscriptio] ROUTER: Expected CLOUD value={Transcription.Strategy.CLOUD!r}")
        print(f"[Inkscriptio] ROUTER: Comparison result: {t.processing_strategy == Transcription.Strategy.CLOUD}")

        # Routing logic
        if t.processing_strategy == Transcription.Strategy.CLOUD:
            print(f"[Inkscriptio] ROUTER: -> CLOUD queue")
            transcribe_cloud_task.delay(transcription_id)
        else:
            print(f"[Inkscriptio] ROUTER: -> LOCAL queue")
            transcribe_local_task.delay(transcription_id)

    except Transcription.DoesNotExist:
        print(f"[Inkscriptio] ROUTER: Transcription {transcription_id} not found")


def transcribe_audio_logic(self, transcription_id: str, force_local=False, force_cloud=False):
    """Core transcription logic for both local and cloud processing."""
    from core.models import Transcription
    from core.utils import is_whisper_model_available

    try:
        transcription = Transcription.objects.select_related('media_file').get(id=transcription_id)
    except Transcription.DoesNotExist:
        return

    # Check if local model is available before starting
    if force_local and not is_whisper_model_available(transcription.whisper_model):
        transcription.fail(error_message=f"Model '{transcription.whisper_model}' is not available locally.")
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
        is_cloud_model = model_choice in ['openai-whisper', 'google-stt', Transcription.WhisperModel.OPENAI, Transcription.WhisperModel.GOOGLE]
        is_cloud_strategy = transcription.processing_strategy == Transcription.Strategy.CLOUD
        
        # Cloud Logic
        if force_cloud or (is_cloud_strategy and is_cloud_model):
            print(f"[Inkscriptio] DISPATCHER: Selected CLOUD branch for {model_choice}")
            if model_choice in ['openai-whisper', Transcription.WhisperModel.OPENAI]:
                transcription.update_step("Processing with OpenAI Whisper...")
                full_text, segments_list = transcribe_openai(audio_path, transcription.language)
            elif model_choice in ['google-stt', Transcription.WhisperModel.GOOGLE]:
                transcription.update_step("Processing with Google Cloud STT...")
                from core.cloud_utils import transcribe_google_v2

                def status_update(message):
                    transcription.update_step(message)

                full_text, segments_list, fallback_chunks = transcribe_google_v2(
                    audio_path,
                    transcription.language,
                    status_callback=status_update
                )

                # Store fallback info as processing notes
                if fallback_chunks:
                    processing_notes = fallback_chunks
                    # Update step to inform about fallback
                    transcription.update_step(
                        f"Completed with {len(fallback_chunks)} segment(s) transcribed locally (Google Cloud failed)"
                    )
            else:
                raise Exception(f"Model {model_choice} not supported in Cloud strategy")

        # Local Logic
        else:
            print(f"[Inkscriptio] DISPATCHER: Selected LOCAL branch for {model_choice}")
            # Final safety check: if we got here with a cloud model string, it's an error
            if is_cloud_model:
                raise Exception(f"Cloud model '{model_choice}' cannot be processed locally (Strategy: {transcription.processing_strategy}). Please check your configuration.")

            if model_choice == Transcription.WhisperModel.WHISPERX or model_choice == 'whisperx-large-v3':
                transcription.update_step("Processing with WhisperX (Alignment)...")
                full_text, segments_list = transcribe_whisperx(audio_path, transcription.language, model_size="large-v3")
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

        # Complete
        transcription.complete(text=full_text, segments=segments_list, processing_notes=processing_notes)

        # Delete file if requested
        if transcription.delete_file_after_transcription:
            media_file = transcription.media_file
            if media_file.file:
                logger.info(f"[Inkscriptio] Deleting file after transcription: {media_file.original_filename}")
                media_file.file.delete(save=False)
                media_file.file = None
                media_file.save(update_fields=['file'])

    except Exception as e:
        transcription.fail(error_message=str(e))
    finally:
        if temp_audio and os.path.exists(temp_audio.name):
            os.unlink(temp_audio.name)


@shared_task
def cleanup_expired_files():
    """
    Delete expired files and transcriptions based on retention settings.
    Run daily via Celery Beat.
    """
    from django.utils import timezone
    from datetime import timedelta
    from core.models import MediaFile, Transcription, UserProfile

    now = timezone.now()
    deleted_files = 0
    deleted_transcriptions = 0

    for profile in UserProfile.objects.select_related('user'):
        user = profile.user

        # Delete expired media files
        retention_files = profile.effective_retention_files_days
        if retention_files is not None:
            cutoff = now - timedelta(days=retention_files)
            expired = MediaFile.objects.filter(
                owner=user,
                created_at__lt=cutoff
            )
            count = expired.count()
            if count > 0:
                logger.info(f"[Inkscriptio] Deleting {count} expired files for user {user.username}")
                expired.delete()  # Cascades to Transcription
                deleted_files += count

        # Delete expired transcriptions (keeps file, deletes transcription record)
        retention_trans = profile.effective_retention_transcriptions_days
        if retention_trans is not None:
            cutoff = now - timedelta(days=retention_trans)
            expired = Transcription.objects.filter(
                media_file__owner=user,
                created_at__lt=cutoff
            )
            count = expired.count()
            if count > 0:
                logger.info(f"[Inkscriptio] Deleting {count} expired transcriptions for user {user.username}")
                expired.delete()
                deleted_transcriptions += count

    logger.info(f"[Inkscriptio] Cleanup complete: {deleted_files} files, {deleted_transcriptions} transcriptions deleted")
    return f"Deleted {deleted_files} files, {deleted_transcriptions} transcriptions"


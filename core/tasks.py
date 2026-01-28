import os
import subprocess
import tempfile
from celery import shared_task
from django.conf import settings
from django.utils import timezone

# Whisper configuration from environment
WHISPER_DEVICE = getattr(settings, 'WHISPER_DEVICE', 'cpu')
WHISPER_COMPUTE = getattr(settings, 'WHISPER_COMPUTE', 'int8')
WHISPER_MODELS_DIR = getattr(settings, 'WHISPER_MODELS_DIR', None)
WHISPER_LOCAL_FILES_ONLY = getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False)

# Model cache - load once per worker
_model_cache = {}


def get_whisper_model(model_size: str):
    """Get or create cached Whisper model."""
    from faster_whisper import WhisperModel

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


@shared_task(bind=True, max_retries=3)
def transcribe_audio(self, transcription_id: str):
    """
    Celery task to transcribe audio/video file using faster-whisper.
    """
    from core.models import Transcription
    from core.utils import is_whisper_model_available, check_whisper_configuration

    try:
        transcription = Transcription.objects.select_related('media_file').get(id=transcription_id)
    except Transcription.DoesNotExist:
        print(f"[Inkscriptio] Transcription {transcription_id} not found")
        return

    # Check if model is available before starting
    if not is_whisper_model_available(transcription.whisper_model):
        status = check_whisper_configuration()
        error_msg = (
            f'Model "{transcription.whisper_model}" is not available locally. '
            f'Available: {", ".join(status["available_models"]) or "none"}. '
            f'Run: python scripts/download_models.py {transcription.whisper_model}'
        )
        print(f"[Inkscriptio] {error_msg}")
        transcription.fail(error_message=error_msg)
        return

    # Update status to processing
    transcription.start_processing()
    print(f"[Inkscriptio] Starting transcription: {transcription.media_file.original_filename}")

    file_path = transcription.media_file.file.path

    # Update duration if missing
    if not transcription.media_file.duration_seconds:
        duration = get_audio_duration(file_path)
        if duration > 0:
            transcription.media_file.duration_seconds = int(duration)
            transcription.media_file.save(update_fields=['duration_seconds'])

    audio_path = file_path
    temp_audio = None

    try:
        # Check if video - extract audio first
        if transcription.media_file.mime_type.startswith('video/'):
            transcription.update_step("Extracting audio from video...")
            print(f"[Inkscriptio] Extracting audio from video...")
            temp_audio = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            temp_audio.close()

            if not extract_audio_from_video(file_path, temp_audio.name):
                raise Exception("Failed to extract audio from video")

            audio_path = temp_audio.name

        # Load model and transcribe
        transcription.update_step(f"Loading Whisper model ({transcription.whisper_model})...")
        model = get_whisper_model(transcription.whisper_model)

        transcription.update_step("Transcribing audio...")
        print(f"[Inkscriptio] Transcribing with language={transcription.language}...")
        segments, info = model.transcribe(
            audio_path,
            language=transcription.language,
            beam_size=5,
            word_timestamps=False
        )

        # Collect segments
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

        # Update transcription with results
        transcription.complete(text=full_text, segments=segments_list)
        print(f"[Inkscriptio] Transcription completed: {len(segments_list)} segments, {len(full_text)} chars")

    except Exception as e:
        error_msg = str(e)
        print(f"[Inkscriptio] Transcription failed: {error_msg}")
        transcription.fail(error_message=error_msg)

        # Retry on certain errors
        if "out of memory" in error_msg.lower():
            raise self.retry(exc=e, countdown=60)

    finally:
        # Clean up temp file
        if temp_audio and os.path.exists(temp_audio.name):
            os.unlink(temp_audio.name)

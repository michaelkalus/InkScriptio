import os
import subprocess
import tempfile
from celery import shared_task, current_app
from django.conf import settings
from django.utils import timezone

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

# Model cache - load once per worker
_model_cache = {}


def get_whisper_model(model_size: str):
    """Get or create cached Whisper model."""
    from faster_whisper import WhisperModel

    # Safety check: ensure we are not trying to load a cloud model as a local one
    supported_local_models = [
        'tiny', 'tiny.en', 'base', 'base.en', 'small', 'small.en', 
        'medium', 'medium.en', 'large-v1', 'large-v2', 'large-v3', 'large', 'turbo'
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


def transcribe_google(audio_path: str, language: str):
    """Transcribe using Google Cloud Speech-to-Text API."""
    import os
    try:
        from google.cloud import speech
    except ImportError:
        raise Exception("Google Cloud Speech library not found. Run: pip install google-cloud-speech")

    if not os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
        raise Exception("Google Cloud credentials path missing. Add GOOGLE_APPLICATION_CREDENTIALS to .env")

    print(f"[Inkscriptio] Transcribing with Google Cloud (Language: {language})...")
    client = speech.SpeechClient()

    with open(audio_path, "rb") as audio_file:
        content = audio_file.read()

    audio = speech.RecognitionAudio(content=content)
    config = speech.RecognitionConfig(
        encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
        sample_rate_hertz=16000,
        language_code=f"{language}-CZ" if language == "cs" else "en-US",
        enable_word_time_offsets=True,
    )

    response = client.recognize(config=config, audio=audio)

    text_parts = []
    segments_list = []
    
    for result in response.results:
        alternative = result.alternatives[0]
        text_parts.append(alternative.transcript)
        
        # Approximate segments from results
        segments_list.append({
            "start": 0.0, # Google API structure is different, would need more parsing for exact timestamps
            "end": 0.0,
            "text": alternative.transcript.strip()
        })

    return " ".join(text_parts), segments_list


@shared_task(bind=True, queue='local_queue')
def transcribe_local_task(self, transcription_id: str):
    """
    Dedicated task for LOCAL Whisper transcription.
    Runs in 'local_queue' to prevent resource exhaustion.
    """
    return transcribe_audio_logic(self, transcription_id, force_local=True)


@shared_task(bind=True, queue='celery')
def transcribe_cloud_task(self, transcription_id: str):
    """
    Dedicated task for CLOUD transcription.
    Runs in default queue. Handles fallback to local if needed.
    """
    try:
        return transcribe_audio_logic(self, transcription_id, force_cloud=True)
    except Exception as e:
        print(f"[Inkscriptio] Cloud transcription failed: {e}. Falling back to local...")
        from core.models import Transcription
        try:
            t = Transcription.objects.get(id=transcription_id)
            t.update_step("Cloud failed. Falling back to local queue...")
            t.processing_strategy = Transcription.Strategy.LOCAL
            t.save()
            # Re-queue to local queue
            transcribe_local_task.delay(transcription_id)
        except Exception as fallback_error:
            print(f"[Inkscriptio] Fallback failed: {fallback_error}")
            raise e


@shared_task(bind=True, queue='celery')
def transcribe_audio(self, transcription_id: str):
    """
    Router task. Decides whether to send to local or cloud queue.
    """
    from core.models import Transcription
    try:
        t = Transcription.objects.get(id=transcription_id)
        
        # Routing logic
        if t.processing_strategy == Transcription.Strategy.CLOUD:
            print(f"[Inkscriptio] ROUTER: SUCCESS! Routing {t.id} to CLOUD queue (Model: {t.whisper_model})")
            transcribe_cloud_task.delay(transcription_id)
        else:
            print(f"[Inkscriptio] ROUTER: Routing {t.id} to LOCAL queue (Model: {t.whisper_model}, Strategy: {t.processing_strategy})")
            transcribe_local_task.delay(transcription_id)
            
    except Transcription.DoesNotExist:
        print(f"Transcription {transcription_id} not found")


def transcribe_audio_logic(self, transcription_id: str, force_local=False, force_cloud=False):
    """
    Core logic for transcription (previously transcribe_audio).
    """
    from core.models import Transcription
    from core.utils import is_whisper_model_available, check_whisper_configuration

    try:
        transcription = Transcription.objects.select_related('media_file').get(id=transcription_id)
    except Transcription.DoesNotExist:
        return

    # ... (rest of the logic largely same, but using strategy)
    
    # Check if model is available before starting (only for local)
    if force_local and not is_whisper_model_available(transcription.whisper_model):
        # ... error handling ...
        pass

    # Update status to processing
    if transcription.status == Transcription.Status.PENDING:
        transcription.start_processing()

    transcription.celery_task_id = self.request.id
    transcription.save(update_fields=['celery_task_id'])

    file_path = transcription.media_file.file.path
    
    # ... extraction logic ...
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
                full_text, segments_list = transcribe_google_v2(audio_path, transcription.language)
            else:
                raise Exception(f"Model {model_choice} not supported in Cloud strategy")

        # Local Logic
        else:
            print(f"[Inkscriptio] DISPATCHER: Selected LOCAL branch for {model_choice}")
            # Final safety check: if we got here with a cloud model string, it's an error
            if is_cloud_model:
                raise Exception(f"Cloud model '{model_choice}' cannot be processed locally (Strategy: {transcription.processing_strategy}). Please check your configuration.")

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
        transcription.complete(text=full_text, segments=segments_list)

    except Exception as e:
        # If this was a cloud attempt, re-raise to trigger fallback in the wrapper task
        if force_cloud:
            raise e
        
        transcription.fail(error_message=str(e))
    finally:
        if temp_audio and os.path.exists(temp_audio.name):
            os.unlink(temp_audio.name)

# Keep old transcribe_audio for backward compatibility if needed, but the router replaces it.


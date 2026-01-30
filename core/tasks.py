import os
import subprocess
import tempfile
from celery import shared_task
from django.conf import settings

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


def transcribe_whisperx(audio_path: str, language: str, model_size: str = "large-v3"):
    """
    Transcribe using WhisperX for better alignment and potential diarization.
    """
    try:
        import whisperx
        import gc
    except ImportError:
        raise Exception("WhisperX library not found. Run: pip install whisperx")

    device = WHISPER_DEVICE
    compute_type = WHISPER_COMPUTE
    batch_size = 16 # reduce if low on GPU mem
    
    print(f"[Inkscriptio] WhisperX: Loading model {model_size}...")
    model = whisperx.load_model(model_size, device, compute_type=compute_type, download_root=WHISPER_MODELS_DIR)

    print(f"[Inkscriptio] WhisperX: Transcribing...")
    audio = whisperx.load_audio(audio_path)
    result = model.transcribe(audio, batch_size=batch_size, language=language)
    
    # 2. Align whisper output
    print(f"[Inkscriptio] WhisperX: Aligning...")
    model_a, metadata = whisperx.load_align_model(language_code=language, device=device)
    result = whisperx.align(result["segments"], model_a, metadata, audio, device, return_char_alignments=False)

    # Optional: Diarization could be added here if WHISPERX_HF_TOKEN is present
    
    segments_list = []
    for segment in result["segments"]:
        segments_list.append({
            "start": round(segment["start"], 2),
            "end": round(segment["end"], 2),
            "text": segment["text"].strip(),
            # "speaker": segment.get("speaker", "Unknown") # If diarization enabled
        })
    
    full_text = " ".join([s["text"] for s in segments_list])
    
    # Cleanup to free memory
    del model
    del model_a
    gc.collect()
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

    except Exception as e:
        transcription.fail(error_message=str(e))
    finally:
        if temp_audio and os.path.exists(temp_audio.name):
            os.unlink(temp_audio.name)



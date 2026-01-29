import os
import subprocess
import tempfile
import logging
from pydub import AudioSegment

logger = logging.getLogger(__name__)


def convert_to_wav(input_path: str) -> str:
    """Convert audio file to WAV format (16kHz, mono) for Google Cloud Speech."""
    output_file = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
    output_file.close()

    cmd = [
        "ffmpeg", "-i", input_path,
        "-ar", "16000",  # 16kHz sample rate
        "-ac", "1",      # Mono
        "-c:a", "pcm_s16le",  # 16-bit PCM
        output_file.name,
        "-y"  # Overwrite
    ]

    try:
        subprocess.run(cmd, check=True, capture_output=True)
        return output_file.name
    except subprocess.CalledProcessError as e:
        if os.path.exists(output_file.name):
            os.unlink(output_file.name)
        raise Exception(f"Failed to convert audio: {e.stderr.decode()}")


def split_audio(file_path: str, chunk_length_ms: int = 59000, output_dir: str = None) -> list:

    """
    Split audio file into chunks of specified length (default 59s for safety).
    Returns list of paths to chunk files.
    """
    if not output_dir:
        output_dir = os.path.dirname(file_path)

    try:
        audio = AudioSegment.from_file(file_path)
    except Exception as e:
        # Fallback for formats pydub might struggle with directly (use ffmpeg via system if needed)
        logger.error(f"Error loading audio for splitting: {e}")
        return [file_path] # Return original if split fails (let the API handle/fail it)

    duration_ms = len(audio)
    chunks = []
    
    # If file is short enough, return it directly
    if duration_ms <= chunk_length_ms:
        return [file_path]

    filename = os.path.basename(file_path)
    base_name, ext = os.path.splitext(filename)

    for i in range(0, duration_ms, chunk_length_ms):
        chunk = audio[i:i + chunk_length_ms]
        chunk_name = f"{base_name}_part{i//chunk_length_ms}{ext}"
        chunk_path = os.path.join(output_dir, chunk_name)
        
        # Export chunk
        chunk.export(chunk_path, format=ext.replace('.', ''))
        chunks.append(chunk_path)
        
    return chunks

def transcribe_google_v2(audio_path: str, language: str):
    """
    Transcribe using Google Cloud Speech-to-Text V2 API.
    Uses AutoDetectDecodingConfig for automatic format detection.
    """
    import json

    try:
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech
    except ImportError:
        raise Exception("Google Cloud Speech V2 library not found. Run: pip install google-cloud-speech")

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if not creds_path:
        raise Exception("GOOGLE_APPLICATION_CREDENTIALS not set in .env")

    # Get project ID from credentials file
    try:
        with open(creds_path, 'r') as f:
            creds = json.load(f)
            project_id = creds.get('project_id')
            if not project_id:
                raise Exception("No project_id in credentials file")
    except Exception as e:
        raise Exception(f"Could not read project_id from credentials: {e}")

    logger.info(f"[Inkscriptio] Google STT V2: Project={project_id}, Language={language}")
    logger.info(f"[Inkscriptio] Google STT V2: Input file={audio_path}")

    # Verify file exists and has size
    if not os.path.exists(audio_path):
        raise Exception(f"Audio file not found: {audio_path}")
    
    file_size = os.path.getsize(audio_path)
    logger.info(f"[Inkscriptio] Google STT V2: Input file size={file_size} bytes")
    
    if file_size == 0:
        raise Exception("Audio file is empty (0 bytes)")

    # Ensure audio is in a supported format (WAV PCM 16kHz Mono)
    # This avoids issues with formats like M4A/AAC which might not be supported by AutoDetect
    converted_audio_path = None
    final_audio_path = audio_path
    
    # Always convert if it looks like m4a or if we want to be safe
    # Actually, let's always convert to ensure 16kHz mono which improves accuracy
    logger.info(f"[Inkscriptio] Google STT V2: Converting to standard WAV (16kHz, Mono)...")
    try:
        converted_audio_path = convert_to_wav(audio_path)
        final_audio_path = converted_audio_path
        
        converted_size = os.path.getsize(final_audio_path)
        logger.info(f"[Inkscriptio] Google STT V2: Converted file size={converted_size} bytes")
        
        if converted_size == 0:
             raise Exception("Converted audio file is empty")
             
    except Exception as e:
        logger.error(f"[Inkscriptio] Google STT V2: Conversion failed: {e}")
        # Clean up if partial
        if converted_audio_path and os.path.exists(converted_audio_path):
            os.unlink(converted_audio_path)
        raise

    try:
        # Read audio file
        with open(final_audio_path, "rb") as f:
            audio_content = f.read()

        logger.info(f"[Inkscriptio] Google STT V2: Audio content read. Length={len(audio_content)} bytes")

        # Language code mapping
        language_code = "cs-CZ" if language == "cs" else "en-US"

        # Create client and config
        client = SpeechClient()

        config = cloud_speech.RecognitionConfig(
            auto_decoding_config=cloud_speech.AutoDetectDecodingConfig(),
            language_codes=[language_code],
            model="long",
            features=cloud_speech.RecognitionFeatures(
                enable_word_time_offsets=True,
                enable_automatic_punctuation=True,
            ),
        )

        request = cloud_speech.RecognizeRequest(
            recognizer=f"projects/{project_id}/locations/global/recognizers/_",
            config=config,
            content=audio_content,
        )

        logger.info(f"[Inkscriptio] Google STT V2: Sending request...")
        response = client.recognize(request=request)

        full_transcript = []
        all_segments = []

        for result in response.results:
            if not result.alternatives:
                continue
            alt = result.alternatives[0]
            full_transcript.append(alt.transcript)

            start_time = 0.0
            end_time = 10.0
            if alt.words:
                start_time = alt.words[0].start_offset.total_seconds() if hasattr(alt.words[0], 'start_offset') else 0.0
                end_time = alt.words[-1].end_offset.total_seconds() if hasattr(alt.words[-1], 'end_offset') else 10.0

            all_segments.append({
                "start": round(start_time, 2),
                "end": round(end_time, 2),
                "text": alt.transcript.strip()
            })

        if not full_transcript:
            # It's possible to get no results if audio is silent
            logger.warning(f"[Inkscriptio] Google STT V2: Warning - No transcription returned.")
            return "", []

        logger.info(f"[Inkscriptio] Google STT V2: Success! Got {len(all_segments)} segments")
        return " ".join(full_transcript), all_segments

    finally:
        # Clean up temp file
        if converted_audio_path and os.path.exists(converted_audio_path):
            logger.info(f"[Inkscriptio] Google STT V2: Cleaning up temp file {converted_audio_path}")
            os.unlink(converted_audio_path)

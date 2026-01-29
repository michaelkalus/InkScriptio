import os
import json
import math
from pydub import AudioSegment
from django.conf import settings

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
        print(f"Error loading audio for splitting: {e}")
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
    Transcribe using Google Cloud Speech-to-Text V2.
    Uses auto-splitting for files larger than API limits.
    """
    try:
        from google.cloud import speech_v2
        from google.cloud.speech_v2.types import cloud_speech
    except ImportError:
        raise Exception("Google Cloud Speech V2 library not found. Run: pip install google-cloud-speech")

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if not creds_path:
        raise Exception("GOOGLE_APPLICATION_CREDENTIALS not set in .env")

    # Client instantiation
    client = speech_v2.SpeechClient()
    
    # Need Project ID for V2 - try to extract from JSON creds
    try:
        with open(creds_path, 'r') as f:
            creds = json.load(f)
            project_id = creds.get('project_id')
    except Exception:
        raise Exception("Could not read project_id from Google Credentials file.")

    # Recognizer configuration (V2 concept)
    # We use a standard recognizer for simplicity
    recognizer_id = "inkscriptio-recognizer"
    parent = f"projects/{project_id}/locations/global"
    recognizer_path = f"{parent}/recognizers/{recognizer_id}"
    
    # Check if recognizer exists or create one (simplified logic: assume global standard)
    # For V2 direct usage without recognizer management, we construct the request directly
    
    # Split audio if necessary (approx > 10MB check logic or just duration based)
    # Google sync limit is ~1 min / 10MB. We use the splitter.
    chunks = split_audio(audio_path, chunk_length_ms=59000) # 59 seconds chunks
    
    full_transcript = []
    all_segments = []
    time_offset = 0.0

    for chunk_path in chunks:
        with open(chunk_path, "rb") as f:
            content = f.read()

        # Config
        config = cloud_speech.RecognitionConfig(
            auto_decoding_config=cloud_speech.AutoDecodingConfig(),
            language_codes=[f"{language}-CZ" if language == "cs" else "en-US"],
            model="long" if language == 'en' else "latest_long", # V2 models
            features=cloud_speech.RecognitionFeatures(
                enable_word_time_offsets=True,
                enable_automatic_punctuation=True,
            ),
        )

        request = cloud_speech.RecognizeRequest(
            recognizer=f"projects/{project_id}/locations/global/recognizers/_", # Use dynamic/default
            config=config,
            content=content,
        )
        
        # Call API
        response = client.recognize(request=request)

        for result in response.results:
            if not result.alternatives:
                continue
            alt = result.alternatives[0]
            full_transcript.append(alt.transcript)
            
            # Re-calculate timestamps based on chunk offset
            # V2 doesn't always give segment level timestamps easily in simple response
            # We approximate segment start/end from words if available or just chunk it
            segment_text = alt.transcript
            
            # Simple segmenting by result
            all_segments.append({
                "start": round(time_offset, 2),
                "end": round(time_offset + 10.0, 2), # Fallback end time if not parsed
                "text": segment_text.strip()
            })
        
        # Cleanup chunk
        if chunk_path != audio_path:
            os.remove(chunk_path)
            
        time_offset += 59.0 # Increment offset

    return " ".join(full_transcript), all_segments

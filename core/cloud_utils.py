import os
import json
import logging
import tempfile
from pydub import AudioSegment

logger = logging.getLogger(__name__)

def prepare_audio_chunks(file_path: str, chunk_length_ms: int = 59000):
    """
    Loads audio, converts to 16kHz Mono WAV (Linear16), and splits into chunks if needed.
    Returns a list of tuples: (start_offset_seconds, path_to_temp_wav)
    """
    try:
        logger.info(f"[Inkscriptio] processing audio: {file_path}")
        # Load audio using pydub (handles various formats via ffmpeg)
        audio = AudioSegment.from_file(file_path)
        
        # Convert to standard format for Google STT: 16kHz, Mono, 16-bit
        audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
        
        duration_ms = len(audio)
        chunks = []
        
        logger.info(f"[Inkscriptio] Audio duration: {duration_ms}ms. Preparing chunks...")

        for i in range(0, duration_ms, chunk_length_ms):
            chunk = audio[i:i + chunk_length_ms]
            
            # Create temp file
            # We use delete=False to keep it for the API call, then we must clean it up
            temp_chunk = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            chunk.export(temp_chunk.name, format="wav")
            temp_chunk.close()
            
            start_offset_sec = i / 1000.0
            chunks.append((start_offset_sec, temp_chunk.name))
            
        logger.info(f"[Inkscriptio] Created {len(chunks)} chunks.")
        return chunks

    except Exception as e:
        logger.error(f"Failed to process audio for Google STT: {e}")
        raise


def transcribe_google_v2(audio_path: str, language: str, progress_callback=None):
    """
    Transcribe using Google Cloud Speech-to-Text V2 API.
    Handles long audio files by splitting them into chunks.
    progress_callback: optional function taking (current_chunk, total_chunks)
    """
    try:
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech
    except ImportError:
        raise Exception("Google Cloud Speech V2 library not found. Run: pip install google-cloud-speech")

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if not creds_path:
        raise Exception("GOOGLE_APPLICATION_CREDENTIALS not set in .env")

    # Get project ID
    try:
        with open(creds_path, 'r') as f:
            creds = json.load(f)
            project_id = creds.get('project_id')
            if not project_id:
                raise Exception("No project_id in credentials file")
    except Exception as e:
        raise Exception(f"Could not read project_id from credentials: {e}")

    logger.info(f"[Inkscriptio] Google STT V2: Project={project_id}, Language={language}")

    # Prepare chunks (convert & split)
    chunks = prepare_audio_chunks(audio_path)
    
    full_transcript_parts = []
    all_segments = []
    
    # Initialize Client once
    client = SpeechClient()
    
    language_code = "cs-CZ" if language == "cs" else "en-US"
    
    # Config is constant for all chunks since we normalized them
    config = cloud_speech.RecognitionConfig(
        explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
            encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=16000,
            audio_channel_count=1,
        ),
        language_codes=[language_code],
        model="long",
        features=cloud_speech.RecognitionFeatures(
            enable_word_time_offsets=True,
            enable_automatic_punctuation=True,
        ),
    )
    
    recognizer_path = f"projects/{project_id}/locations/global/recognizers/_"

    try:
        total_chunks = len(chunks)
        for chunk_idx, (start_offset, chunk_path) in enumerate(chunks):
            current_num = chunk_idx + 1
            logger.info(f"[Inkscriptio] Processing chunk {current_num}/{total_chunks} (Offset: {start_offset}s)...")
            
            if progress_callback:
                progress_callback(current_num, total_chunks)

            with open(chunk_path, "rb") as f:
                audio_content = f.read()

            request = cloud_speech.RecognizeRequest(
                recognizer=recognizer_path,
                config=config,
                content=audio_content,
            )

            try:
                response = client.recognize(request=request)
                
                if not response.results:
                    logger.warning(f"[Inkscriptio] Chunk {current_num}: Google returned NO results. (Silent or unrecognized?)")
                    continue

                logger.info(f"[Inkscriptio] Chunk {current_num}: Received {len(response.results)} results.")
                
                for result in response.results:
                    if not result.alternatives:
                        continue
                    alt = result.alternatives[0]
                    
                    # Append text to full transcript
                    full_transcript_parts.append(alt.transcript.strip())

                    # Granular segmentation based on words
                    if alt.words:
                        current_segment_words = []
                        segment_start = None
                        
                        max_words_per_segment = 12
                        max_gap_seconds = 1.0
                        
                        for i, word_info in enumerate(alt.words):
                            w_start = word_info.start_offset.total_seconds() if hasattr(word_info, 'start_offset') else 0.0
                            w_end = word_info.end_offset.total_seconds() if hasattr(word_info, 'end_offset') else 0.0
                            
                            if segment_start is None:
                                segment_start = w_start
                            
                            current_segment_words.append(word_info.word)
                            
                            # Determine if we should close this segment
                            should_close = False
                            
                            # 1. Word count limit
                            if len(current_segment_words) >= max_words_per_segment:
                                should_close = True
                            
                            # 2. Significant gap to next word
                            if i < len(alt.words) - 1:
                                next_start = alt.words[i+1].start_offset.total_seconds() if hasattr(alt.words[i+1], 'start_offset') else w_end
                                if (next_start - w_end) > max_gap_seconds:
                                    should_close = True
                            
                            # 3. Last word in alternative
                            if i == len(alt.words) - 1:
                                should_close = True
                                
                            if should_close:
                                all_segments.append({
                                    "start": round(start_offset + segment_start, 2),
                                    "end": round(start_offset + w_end, 2),
                                    "text": " ".join(current_segment_words).strip()
                                })
                                # Reset for next segment
                                current_segment_words = []
                                segment_start = None
                    else:
                        # Fallback if no word timing (unlikely) - take the whole alternative
                        all_segments.append({
                            "start": round(start_offset, 2),
                            "end": round(start_offset + 10.0, 2),
                            "text": alt.transcript.strip()
                        })
                    
            except Exception as e:
                logger.error(f"[Inkscriptio] CRITICAL: Error processing chunk {current_num} (Offset {start_offset}s): {str(e)}")
                # We continue to next chunk to try to salvage at least partial transcript

    finally:
        # Cleanup temp files
        for _, chunk_path in chunks:
            if os.path.exists(chunk_path):
                try:
                    os.unlink(chunk_path)
                except Exception as e:
                    logger.warning(f"Failed to delete temp chunk {chunk_path}: {e}")

    full_text = " ".join(full_transcript_parts)
    
    if not full_text and not all_segments:
        logger.warning("[Inkscriptio] Google STT V2: No transcription returned.")
        return "", []

    logger.info(f"[Inkscriptio] Google STT V2: Success! Total segments: {len(all_segments)}")
    return full_text, all_segments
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
            temp_chunk = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            chunk.export(temp_chunk.name, format="wav")
            temp_chunk.close()
            
            start_offset_sec = i / 1000.0
            
            # LOGGING VOLUME FOR DEBUG
            msg = f"[Inkscriptio] Chunk {len(chunks)+1} created: {temp_chunk.name} (Volume: {chunk.dBFS:.2f} dBFS)"
            logger.info(msg)
            print(msg)
            
            chunks.append((start_offset_sec, temp_chunk.name))
            
        logger.info(f"[Inkscriptio] Created {len(chunks)} chunks.")
        return chunks

    except Exception as e:
        logger.error(f"Failed to process audio for Google STT: {e}")
        raise


def transcribe_google_v2(audio_path: str, language: str, progress_callback=None, status_callback=None):
    """
    Transcribe using Google Cloud Speech-to-Text V2 API.
    Handles long audio files by splitting them into chunks.
    progress_callback: optional function taking (current_chunk, total_chunks) - DEPRECATED
    status_callback: optional function taking (message: str) - preferred
    """
    def update_status(message: str):
        """Helper to update status via callback."""
        if status_callback:
            status_callback(message)
        logger.info(f"[Inkscriptio] Status: {message}")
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
    
    # Initialize full transcript and segments
    full_transcript_parts = []
    all_segments = []
    fallback_chunks = []  # Track chunks that needed Whisper fallback
    fallback_count = 0  # Running count for status display
    
    language_code = "cs-CZ" if language == "cs" else "en-US"
    recognizer_path = f"projects/{project_id}/locations/global/recognizers/_"

    # Initialize Client ONCE outside the loop to prevent DNS spam/handshake overhead
    client = SpeechClient()

    try:
        total_chunks = len(chunks)
        for chunk_idx, (start_offset, chunk_path) in enumerate(chunks):
            current_num = chunk_idx + 1
            file_size = os.path.getsize(chunk_path)
            
            msg = f"[Inkscriptio] >>> START CHUNK {current_num}/{total_chunks} (Offset: {start_offset}s, Size: {file_size} bytes)"
            logger.info(msg)

            # Update status for user (include fallback info if any)
            if fallback_count > 0:
                update_status(f"Google Cloud: Processing part {current_num} of {total_chunks}... ({fallback_count} part(s) processed locally)")
            else:
                update_status(f"Google Cloud: Processing part {current_num} of {total_chunks}...")

            # Legacy callback support
            if progress_callback:
                progress_callback(current_num, total_chunks)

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

            with open(chunk_path, "rb") as f:
                audio_content = f.read()

            request = cloud_speech.RecognizeRequest(
                recognizer=recognizer_path,
                config=config,
                content=audio_content,
            )

            # Retry logic for transient network/DNS issues
            max_retries = 3
            response = None
            
            for attempt in range(max_retries):
                try:
                    print(f"[Inkscriptio] Chunk {current_num}: Sending to Google (Attempt {attempt+1})...")
                    response = client.recognize(request=request)
                    break # Success!
                except Exception as e:
                    if "DNS resolution failed" in str(e) or "503" in str(e):
                        print(f"[Inkscriptio] DNS/Network glitch in chunk {current_num}, retrying in 2s...")
                        import time
                        time.sleep(2)
                        continue
                    else:
                        raise # Re-raise if it's not a transient network error

            try:
                # Debug: log raw response structure
                logger.info(f"[Inkscriptio] Chunk {current_num} RAW response type: {type(response)}")
                if response:
                    logger.info(f"[Inkscriptio] Chunk {current_num} RAW response: results_count={len(response.results) if response.results else 0}")
                    if hasattr(response, 'metadata'):
                        logger.info(f"[Inkscriptio] Chunk {current_num} metadata: {response.metadata}")
                    # Log each result even if empty
                    for idx, res in enumerate(response.results or []):
                        logger.info(f"[Inkscriptio] Chunk {current_num} result[{idx}]: alternatives={len(res.alternatives) if res.alternatives else 0}, channel={getattr(res, 'channel_tag', 'N/A')}")
                        if res.alternatives:
                            for alt_idx, alt in enumerate(res.alternatives):
                                conf = getattr(alt, 'confidence', 'N/A')
                                logger.info(f"[Inkscriptio] Chunk {current_num} alt[{alt_idx}]: confidence={conf}, text_len={len(alt.transcript) if alt.transcript else 0}")

                if response is None or not response.results:
                    # Calculate chunk time range
                    try:
                        # Get actual duration of the chunk file
                        chunk_seg = AudioSegment.from_file(chunk_path)
                        chunk_duration = len(chunk_seg) / 1000.0
                    except Exception:
                        chunk_duration = 59.0  # Fallback to default max chunk size if read fails

                    chunk_end = start_offset + chunk_duration

                    # Format time for display
                    start_fmt = f"{int(start_offset)//60}:{int(start_offset)%60:02d}"
                    end_fmt = f"{int(chunk_end)//60}:{int(chunk_end)%60:02d}"

                    logger.warning(f"[Inkscriptio] !!! Chunk {current_num} ({start_offset:.0f}s - {chunk_end:.0f}s): Google returned EMPTY - falling back to local Whisper")

                    # Notify user about fallback
                    update_status(f"Part {current_num}/{total_chunks}: Google Cloud failed ({start_fmt}-{end_fmt}), switching to local Whisper...")

                    # Track this chunk for user notification
                    fallback_info = {
                        "chunk": current_num,
                        "start": start_offset,
                        "end": chunk_end,
                        "recovered": False
                    }

                    # Fallback to local Whisper for this chunk
                    try:
                        from faster_whisper import WhisperModel
                        from django.conf import settings

                        whisper_models_dir = getattr(settings, 'WHISPER_MODELS_DIR', None)
                        whisper_local_only = getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False)

                        update_status(f"Part {current_num}/{total_chunks}: Loading local Whisper model (this may take longer)...")
                        logger.info(f"[Inkscriptio] Chunk {current_num}: Loading Whisper turbo model for fallback (local_only={whisper_local_only})...")
                        fallback_model = WhisperModel(
                            "turbo",
                            device="cpu",
                            compute_type="int8",
                            download_root=whisper_models_dir,
                            local_files_only=whisper_local_only
                        )

                        update_status(f"Part {current_num}/{total_chunks}: Transcribing locally with Whisper ({start_fmt}-{end_fmt})...")
                        segments_iter, _ = fallback_model.transcribe(chunk_path, language=language, beam_size=5)

                        fallback_text_parts = []
                        for seg in segments_iter:
                            fallback_text_parts.append(seg.text.strip())
                            all_segments.append({
                                "start": round(start_offset + seg.start, 2),
                                "end": round(start_offset + seg.end, 2),
                                "text": seg.text.strip()
                            })

                        if fallback_text_parts:
                            fallback_text = " ".join(fallback_text_parts)
                            full_transcript_parts.append(fallback_text)
                            fallback_info["recovered"] = True
                            fallback_info["chars_recovered"] = len(fallback_text)
                            logger.info(f"[Inkscriptio] Chunk {current_num}: Whisper fallback recovered {len(fallback_text)} chars")
                            update_status(f"Part {current_num}/{total_chunks}: Local transcription complete, continuing...")
                        else:
                            logger.warning(f"[Inkscriptio] Chunk {current_num}: Whisper fallback also returned empty")
                            update_status(f"Part {current_num}/{total_chunks}: No speech detected, continuing...")
                    except Exception as fallback_err:
                        fallback_info["error"] = str(fallback_err)
                        logger.error(f"[Inkscriptio] Chunk {current_num}: Whisper fallback failed: {fallback_err}")
                        update_status(f"Part {current_num}/{total_chunks}: Local fallback failed, continuing...")

                    fallback_chunks.append(fallback_info)
                    fallback_count += 1
                    continue

                msg = f"[Inkscriptio] <<< Chunk {current_num}: Received {len(response.results)} results."
                logger.info(msg)
                print(msg)
                
                for result_idx, result in enumerate(response.results):
                    if not result.alternatives:
                        continue
                    alt = result.alternatives[0]
                    
                    # Log a bit of text for debugging
                    print(f"  Result {result_idx}: {alt.transcript[:60]}...")
                    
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
                            
                            should_close = False
                            if len(current_segment_words) >= max_words_per_segment:
                                should_close = True
                            if i < len(alt.words) - 1:
                                next_start = alt.words[i+1].start_offset.total_seconds() if hasattr(alt.words[i+1], 'start_offset') else w_end
                                if (next_start - w_end) > max_gap_seconds:
                                    should_close = True
                            if i == len(alt.words) - 1:
                                should_close = True
                                
                            if should_close:
                                all_segments.append({
                                    "start": round(start_offset + segment_start, 2),
                                    "end": round(start_offset + w_end, 2),
                                    "text": " ".join(current_segment_words).strip()
                                })
                                current_segment_words = []
                                segment_start = None
                    else:
                        all_segments.append({
                            "start": round(start_offset, 2),
                            "end": round(start_offset + 10.0, 2),
                            "text": alt.transcript.strip()
                        })
                    
            except Exception as e:
                msg = f"[Inkscriptio] !!! ERROR processing response in Chunk {current_num}: {str(e)}"
                logger.error(msg)
                print(msg)
                pass

    finally:
        # Cleanup temp files
        logger.info("[Inkscriptio] Cleaning up temp chunks...")
        for _, chunk_path in chunks:
            if os.path.exists(chunk_path):
                try:
                    os.unlink(chunk_path)
                except Exception as e:
                    logger.warning(f"Failed to delete temp chunk {chunk_path}: {e}")

    full_text = " ".join(full_transcript_parts)

    if not full_text and not all_segments:
        logger.warning("[Inkscriptio] Google STT V2: No transcription returned.")
        return "", [], []

    if fallback_chunks:
        logger.warning(f"[Inkscriptio] Google STT V2: Completed with {len(fallback_chunks)} chunk(s) using Whisper fallback")
    else:
        logger.info(f"[Inkscriptio] Google STT V2: Success! Total segments: {len(all_segments)}")

    return full_text, all_segments, fallback_chunks


def transcribe_elevenlabs(audio_path: str, language: str):
    """Transcribe using ElevenLabs Scribe v2 API with speaker diarization."""
    try:
        from elevenlabs import ElevenLabs
    except ImportError:
        raise Exception("ElevenLabs library not found. Run: pip install elevenlabs")

    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        raise Exception("ELEVENLABS_API_KEY is not configured in .env")

    client = ElevenLabs(api_key=api_key)

    # ElevenLabs accepts up to 3GB
    file_size_mb = os.path.getsize(audio_path) / (1024 * 1024)
    if file_size_mb > 3000:
        raise Exception(f"File is too large ({file_size_mb:.0f}MB) for ElevenLabs API. Limit is 3GB.")

    # ElevenLabs accepts ISO-639-1 codes (cs, en, etc.) or auto-detects if None
    lang_code = language if language else None

    logger.info(f"[Inkscriptio] Transcribing with ElevenLabs Scribe v2 (Language: {lang_code or 'auto'})...")

    with open(audio_path, "rb") as audio_file:
        response = client.speech_to_text.convert(
            model_id="scribe_v2",
            file=audio_file,
            language_code=lang_code,
            diarize=True,
            timestamps_granularity="word",
            tag_audio_events=False,
        )

    full_text = response.text or ""
    segments_list = _build_segments_from_words(response.words or [])

    logger.info(f"[Inkscriptio] ElevenLabs Scribe v2: Success! {len(segments_list)} segments, {len(full_text)} chars")

    return full_text, segments_list


def _build_segments_from_words(words):
    """
    Aggregate ElevenLabs word-level data into sentence segments.
    Split on .!? punctuation and on speaker changes.
    """
    segments = []
    current_words = []
    current_speaker = None

    for word in words:
        if hasattr(word, 'type') and word.type in ('spacing', 'audio_event'):
            continue

        word_text = word.text or ""
        word_speaker = getattr(word, 'speaker_id', None)

        # Speaker change -> flush current segment
        if current_speaker is not None and word_speaker != current_speaker and current_words:
            segments.append(_flush_segment(current_words, current_speaker))
            current_words = []

        current_speaker = word_speaker
        current_words.append(word)

        # Sentence boundary -> flush
        stripped = word_text.rstrip()
        if stripped and stripped[-1] in '.!?':
            segments.append(_flush_segment(current_words, current_speaker))
            current_words = []

    # Flush remaining words
    if current_words:
        segments.append(_flush_segment(current_words, current_speaker))

    return segments


def _flush_segment(words, speaker):
    """Create a segment dict from accumulated words."""
    text = " ".join(w.text.strip() for w in words if w.text).strip()
    start = words[0].start if hasattr(words[0], 'start') and words[0].start is not None else 0.0
    end = words[-1].end if hasattr(words[-1], 'end') and words[-1].end is not None else start

    segment = {
        "start": round(start, 2),
        "end": round(end, 2),
        "text": text,
    }

    if speaker:
        # ElevenLabs returns "speaker_0", normalize to "SPEAKER_0" format
        if speaker.startswith("speaker_"):
            segment["speaker"] = f"SPEAKER_{speaker.split('_', 1)[1]}"
        elif not speaker.startswith("SPEAKER_"):
            segment["speaker"] = f"SPEAKER_{speaker}"
        else:
            segment["speaker"] = speaker

    return segment

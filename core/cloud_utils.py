import os
import json
import logging
import time
import uuid

from core import languages as transcription_languages

logger = logging.getLogger(__name__)


def transcribe_google_v2(audio_path: str, language: str, status_callback=None):
    """
    Transcribe using Google Cloud Speech-to-Text V2 API with Chirp 3 model.

    Uses BatchRecognize with GCS bucket for long audio support (up to 8 hours).
    Diarization is handled separately via pyannote in tasks.py.

    Returns: (full_text, segments_list)
    """
    def update_status(message: str):
        if status_callback:
            status_callback(message)
        logger.info(f"[InkScriptio] Status: {message}")

    try:
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech
    except ImportError:
        raise Exception("Google Cloud Speech V2 library not found. Run: pip install google-cloud-speech")

    try:
        from google.cloud import storage as gcs
    except ImportError:
        raise Exception("Google Cloud Storage library not found. Run: pip install google-cloud-storage")

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if not creds_path:
        raise Exception("GOOGLE_APPLICATION_CREDENTIALS not set in .env")

    bucket_name = os.getenv("GOOGLE_STT_BUCKET")
    if not bucket_name:
        raise Exception(
            "GOOGLE_STT_BUCKET not set in .env. "
            "Create a GCS bucket and set GOOGLE_STT_BUCKET=your-bucket-name"
        )

    # Get project ID from credentials
    try:
        with open(creds_path, 'r') as f:
            creds = json.load(f)
            project_id = creds.get('project_id')
            if not project_id:
                raise Exception("No project_id in credentials file")
    except Exception as e:
        raise Exception(f"Could not read project_id from credentials: {e}")

    # Map language code
    language_code = transcription_languages.google_locale(language) or "auto"

    logger.info(f"[InkScriptio] Google STT V2 (Chirp 3): Project={project_id}, Language={language_code}, Bucket={bucket_name}")

    # Upload audio to GCS
    update_status("Uploading audio to Google Cloud Storage...")
    gcs_client = gcs.Client()
    bucket = gcs_client.bucket(bucket_name)
    blob_name = f"inkscriptio-temp/{uuid.uuid4()}{os.path.splitext(audio_path)[1]}"
    blob = bucket.blob(blob_name)

    try:
        blob.upload_from_filename(audio_path)
        gcs_uri = f"gs://{bucket_name}/{blob_name}"
        logger.info(f"[InkScriptio] Uploaded to {gcs_uri}")

        # Configure BatchRecognize
        update_status("Sending to Google Cloud Chirp 3 for transcription...")

        # Chirp 3 requires a specific region (not "global")
        stt_region = os.getenv("GOOGLE_STT_REGION", "eu")
        speech_client = SpeechClient(
            client_options={"api_endpoint": f"{stt_region}-speech.googleapis.com"}
        )
        recognizer_path = f"projects/{project_id}/locations/{stt_region}/recognizers/_"

        config = cloud_speech.RecognitionConfig(
            auto_decoding_config=cloud_speech.AutoDetectDecodingConfig(),
            language_codes=[language_code],
            model="chirp_3",
            features=cloud_speech.RecognitionFeatures(
                enable_word_time_offsets=True,
                enable_automatic_punctuation=True,
            ),
        )

        file_metadata = cloud_speech.BatchRecognizeFileMetadata(
            uri=gcs_uri,
        )

        request = cloud_speech.BatchRecognizeRequest(
            recognizer=recognizer_path,
            config=config,
            files=[file_metadata],
            recognition_output_config=cloud_speech.RecognitionOutputConfig(
                inline_response_config=cloud_speech.InlineOutputConfig(),
            ),
        )

        # Start BatchRecognize (returns long-running operation)
        operation = speech_client.batch_recognize(request=request)
        logger.info(f"[InkScriptio] BatchRecognize started, operation: {operation.operation.name}")

        # Poll for completion
        update_status("Google Cloud: Transcribing with Chirp 3...")
        poll_interval = 5
        poll_count = 0
        max_polls = 2160  # 3 hours max (5s * 2160)

        while not operation.done():
            poll_count += 1
            if poll_count > max_polls:
                raise Exception("BatchRecognize timed out after 3 hours")

            if poll_count % 12 == 0:  # Update status every minute
                minutes = (poll_count * poll_interval) // 60
                update_status(f"Google Cloud: Transcribing with Chirp 3... ({minutes} min)")

            time.sleep(poll_interval)

        response = operation.result()
        logger.info("[InkScriptio] BatchRecognize completed")

        # Parse results
        update_status("Processing transcription results...")
        full_transcript_parts = []
        all_segments = []

        # BatchRecognize returns results keyed by GCS URI
        if gcs_uri not in response.results:
            logger.warning(f"[InkScriptio] No results for {gcs_uri}")
            return "", []

        file_result = response.results[gcs_uri]
        transcript = file_result.transcript

        for result in transcript.results:
            if not result.alternatives:
                continue
            alt = result.alternatives[0]
            full_transcript_parts.append(alt.transcript.strip())

            # Build segments from word timestamps
            if alt.words:
                current_words = []
                segment_start = None

                for i, word_info in enumerate(alt.words):
                    w_start = word_info.start_offset.total_seconds() if hasattr(word_info.start_offset, 'total_seconds') else 0.0
                    w_end = word_info.end_offset.total_seconds() if hasattr(word_info.end_offset, 'total_seconds') else 0.0

                    if segment_start is None:
                        segment_start = w_start

                    current_words.append(word_info.word)

                    # Close segment on sentence boundary or max words
                    should_close = False
                    word_text = word_info.word.rstrip()
                    if word_text and word_text[-1] in '.!?':
                        should_close = True
                    elif len(current_words) >= 15:
                        should_close = True
                    elif i < len(alt.words) - 1:
                        next_start = alt.words[i + 1].start_offset.total_seconds() if hasattr(alt.words[i + 1].start_offset, 'total_seconds') else w_end
                        if (next_start - w_end) > 1.5:
                            should_close = True
                    if i == len(alt.words) - 1:
                        should_close = True

                    if should_close and current_words:
                        all_segments.append({
                            "start": round(segment_start, 2),
                            "end": round(w_end, 2),
                            "text": " ".join(current_words).strip()
                        })
                        current_words = []
                        segment_start = None
            else:
                # No word timestamps — use result-level timing
                all_segments.append({
                    "start": 0.0,
                    "end": 0.0,
                    "text": alt.transcript.strip()
                })

        full_text = " ".join(full_transcript_parts)

        if not full_text and not all_segments:
            logger.warning("[InkScriptio] Google STT V2 (Chirp 3): No transcription returned.")
            return "", []

        logger.info(f"[InkScriptio] Google STT V2 (Chirp 3): Success! {len(all_segments)} segments, {len(full_text)} chars")
        return full_text, all_segments

    finally:
        # Always cleanup GCS temp file
        try:
            blob.delete()
            logger.info(f"[InkScriptio] Cleaned up GCS temp file: {blob_name}")
        except Exception as e:
            logger.warning(f"[InkScriptio] Failed to delete GCS temp file {blob_name}: {e}")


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

    logger.info(f"[InkScriptio] Transcribing with ElevenLabs Scribe v2 (Language: {lang_code or 'auto'})...")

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

    logger.info(f"[InkScriptio] ElevenLabs Scribe v2: Success! {len(segments_list)} segments, {len(full_text)} chars")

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


def transcribe_deepgram(audio_path: str, language: str):
    """
    Transcribe using Deepgram Nova-3 batch (pre-recorded) API with speaker diarization.
    Returns: (full_text, segments_list)
    """
    api_key = os.getenv('DEEPGRAM_API_KEY', '')
    if not api_key:
        raise Exception('DEEPGRAM_API_KEY is not configured in .env')

    try:
        from deepgram import DeepgramClient, PrerecordedOptions
    except ImportError:
        raise Exception('Deepgram SDK not found. Run: pip install deepgram-sdk')

    region = os.getenv('DEEPGRAM_REGION', 'eu')

    config = {}
    if region == 'eu':
        config['url'] = 'https://api.eu.deepgram.com'

    client = DeepgramClient(api_key, config)

    logger.info(f'[InkScriptio] Transcribing with Deepgram Nova-3 (region={region})...')

    with open(audio_path, 'rb') as audio_file:
        buffer_data = audio_file.read()

    payload = {'buffer': buffer_data}

    options = PrerecordedOptions(
        model='nova-3',
        language=language if language else None,
        smart_format=True,
        diarize=True,
        punctuate=True,
        utterances=True,
    )

    response = client.listen.rest.v('1').transcribe_file(payload, options)

    # Build full text
    full_text = ''
    if response.results and response.results.channels:
        channel = response.results.channels[0]
        if channel.alternatives:
            full_text = channel.alternatives[0].transcript or ''

    # Build segments from utterances
    segments_list = []
    if hasattr(response.results, 'utterances') and response.results.utterances:
        for utt in response.results.utterances:
            segments_list.append({
                'start': round(utt.start, 2),
                'end': round(utt.end, 2),
                'text': utt.transcript.strip(),
                'speaker': f'Speaker {utt.speaker + 1}' if hasattr(utt, 'speaker') and utt.speaker is not None else None,
            })
    elif response.results and response.results.channels:
        # Fallback: build from words
        channel = response.results.channels[0]
        if channel.alternatives and channel.alternatives[0].words:
            segments_list = _build_deepgram_segments(channel.alternatives[0].words)

    logger.info(f'[InkScriptio] Deepgram: {len(segments_list)} segments, {len(full_text)} chars')
    return full_text, segments_list


def _build_deepgram_segments(words):
    """Build sentence segments from Deepgram word-level data."""
    segments = []
    current_words = []
    current_speaker = None

    for word in words:
        word_text = word.punctuated_word if hasattr(word, 'punctuated_word') else word.word
        word_speaker = getattr(word, 'speaker', None)

        if current_speaker is not None and word_speaker != current_speaker and current_words:
            segments.append(_flush_deepgram_segment(current_words, current_speaker))
            current_words = []

        current_speaker = word_speaker
        current_words.append(word)

        if word_text and word_text.rstrip()[-1] in '.!?':
            segments.append(_flush_deepgram_segment(current_words, current_speaker))
            current_words = []

    if current_words:
        segments.append(_flush_deepgram_segment(current_words, current_speaker))

    return segments


def _flush_deepgram_segment(words, speaker):
    """Create a segment dict from accumulated words."""
    text = ' '.join(
        w.punctuated_word if hasattr(w, 'punctuated_word') else w.word
        for w in words
    ).strip()
    return {
        'start': round(words[0].start, 2),
        'end': round(words[-1].end, 2),
        'text': text,
        'speaker': f'Speaker {speaker + 1}' if speaker is not None else None,
    }

import os
import re
import uuid
from datetime import timedelta
from django.conf import settings as django_settings
from django.db import models
from django.views.decorators.debug import sensitive_variables
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.text import get_valid_filename
from django.utils.translation import gettext, gettext_lazy as _
from auditlog.registry import auditlog


# Characters that XML 1.0 does not allow (control characters, surrogates, U+FFFE/U+FFFF).
_XML_INVALID_CHARS = re.compile(r'[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]')


def _media_upload_to(instance, filename):
    """
    Return upload path, truncating filename if needed.

    FileField default max_length=100 is too short for long filenames combined
    with the uploads/YYYY/MM/ prefix. Cap the stem at 80 chars so the full
    path comfortably fits within max_length=500 even after Django appends
    uniqueness suffixes (_abc12345).
    """
    today = timezone.now().strftime('%Y/%m')
    filename = get_valid_filename(filename)
    stem, ext = os.path.splitext(filename)
    ext = ext[:20]           # cap extension (e.g. long double extensions)
    stem = stem[:80]         # cap stem — leaves room for prefix + suffix
    return f'uploads/{today}/{stem}{ext}'

from core import languages as transcription_languages


def _default_transcription_languages():
    return list(transcription_languages.DEFAULT_ENABLED)


class MediaFile(models.Model):
    """Uploaded audio/video file."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='media_files')
    file = models.FileField(upload_to=_media_upload_to, max_length=500, blank=True)
    original_filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100)
    file_size = models.PositiveIntegerField(help_text=_('Size in bytes'))
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    extraction_task_id = models.CharField(
        max_length=255, null=True, blank=True,
        help_text=_('Celery task ID for audio extraction in progress')
    )
    extracted_from = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='extracted_files',
        help_text=_('Source video file this audio was extracted from')
    )

    class Source(models.TextChoices):
        UPLOAD = 'upload', _('File Upload')
        URL = 'url', _('URL Download')
        RECORDING = 'recording', _('Live Recording')
        API = 'api', _('API Upload')

    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.UPLOAD,
        help_text=_('How the file was created')
    )
    download_url = models.CharField(
        max_length=2000,
        blank=True,
        default='',
        help_text=_('Original URL when file is being downloaded asynchronously')
    )
    is_downloading = models.BooleanField(
        default=False,
        help_text=_('True while async download task is running; file field is empty')
    )
    download_bytes = models.BigIntegerField(
        default=0,
        help_text=_('Bytes downloaded so far (updated during async URL download)')
    )
    download_total_bytes = models.BigIntegerField(
        default=0,
        help_text=_('Expected total bytes from Content-Length header; 0 = unknown')
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Media File')
        verbose_name_plural = _('Media Files')

    def __str__(self):
        return self.original_filename

    @property
    def is_true_video(self):
        """Check if this is a real video file (not a WebM audio recording).

        MediaRecorder API creates video/webm containers for audio-only recordings.
        These should be treated as audio, not video.
        """
        if not self.mime_type or not self.mime_type.startswith('video/'):
            return False
        # Recordings are always audio-only, even with video/webm MIME type
        if self.source == 'recording':
            return False
        # WebM files with recording-style filenames (legacy, before source field)
        if self.mime_type == 'video/webm' and self.original_filename and self.original_filename.startswith('recording_'):
            return False
        return True

    @property
    def has_pending_extraction_download(self):
        """Check if a temporary extracted audio file is available for download."""
        from django.conf import settings
        path = os.path.join(settings.MEDIA_ROOT, 'temp', 'extractions', f'{self.pk}.mp3')
        return os.path.isfile(path)


class Tag(models.Model):
    """User-owned tag for organizing transcriptions."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=50)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tags')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('name', 'owner')
        ordering = ['name']
        verbose_name = _('Tag')
        verbose_name_plural = _('Tags')

    def __str__(self):
        return self.name

    def is_orphan(self):
        """True when no transcription and no automation uses this tag."""
        return not self.transcriptions.exists() and not self.automations.exists()


class TranscriptionQuerySet(models.QuerySet):
    def visible(self):
        """Web-UI-visible transcriptions (excludes ephemeral device notes)."""
        return self.filter(is_ephemeral=False)

    def owned_by(self, user):
        """Transcriptions the user owns."""
        return self.filter(owner=user)

    def shared_with(self, user):
        """Transcriptions other people share with the user (see Share.objects.usable_by)."""
        return self.filter(shares__in=Share.objects.usable_by(user)).distinct()

    def accessible_to(self, user):
        """Transcriptions the user may open: their own and the ones shared with them."""
        shared = Share.objects.usable_by(user).values('transcription_id')
        return self.filter(models.Q(owner=user) | models.Q(pk__in=shared))


class Transcription(models.Model):
    """Transcription of a media file."""

    class Status(models.TextChoices):
        PENDING = 'pending', _('Pending')
        DOWNLOADING = 'downloading', _('Downloading')
        PROCESSING = 'processing', _('Processing')
        COMPLETED = 'completed', _('Completed')
        FAILED = 'failed', _('Failed')
        CANCELLED = 'cancelled', _('Cancelled')

    class WhisperModel(models.TextChoices):
        # Local Models
        TINY = 'tiny', _('Whisper Tiny (Local)')
        BASE = 'base', _('Whisper Base (Local)')
        SMALL = 'small', _('Whisper Small (Local)')
        MEDIUM = 'medium', _('Whisper Medium (Local)')
        LARGE = 'large-v3', _('Whisper Large v3 (Local)')
        TURBO = 'turbo', _('Whisper Large v3 Turbo (Local - Recommended)')
        WHISPERX = 'whisperx-large-v3', _('WhisperX Large v3 (Local)')
        QWEN3_ASR = 'qwen3-asr-1.7b', _('Qwen3-ASR 1.7B (Local)')
        PARAKEET = 'nvidia-parakeet', _('NVIDIA Parakeet TDT 0.6B (Local)')
        CANARY = 'nvidia-canary-1b-v2', _('NVIDIA Canary 1B v2 (Local)')
        PARAKEET_ULTRA = 'parakeet-ultra', _('Parakeet Ultra 0.6B (Local)')
        PHONON = 'phonon-2.5', _('Phonon 2.5 (Local)')

        # Cloud Models
        OPENAI = 'openai-whisper', _('OpenAI Whisper v3 (Cloud)')
        GOOGLE = 'google-stt', _('Google Cloud Speech-to-Text (Cloud)')
        ELEVENLABS = 'elevenlabs-stt', _('ElevenLabs Scribe v2 (Cloud)')
        DEEPGRAM = 'deepgram-nova3', _('Deepgram Nova-3 (Cloud)')

    class Language(models.TextChoices):
        # Kept for the two historical constants; the full list of
        # transcription languages lives in core/languages.py.
        CZECH = 'cs', _('Czech')
        ENGLISH = 'en', _('English')

    class MediaDeletedReason(models.TextChoices):
        MANUAL = 'manual', _('Deleted by user')
        RETENTION = 'retention', _('Data retention')
        AFTER_TRANSCRIPTION = 'after_transcription', _('Deleted after transcription')

    class Strategy(models.TextChoices):
        LOCAL = 'local_secure', _('Local Secure (100% Private)')
        CLOUD = 'cloud_fast', _('Cloud Fast (API Based)')

    objects = TranscriptionQuerySet.as_manager()

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    media_file = models.ForeignKey(
        MediaFile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transcriptions'
    )
    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='owned_transcriptions',
        null=True,
        blank=True,
        help_text=_('Direct owner reference (for when media_file is deleted)')
    )
    title = models.CharField(max_length=255, blank=True, help_text=_("Custom title for this transcription"))
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    processing_strategy = models.CharField(
        max_length=20,
        choices=Strategy.choices,
        default=Strategy.LOCAL
    )
    whisper_model = models.CharField(
        max_length=20,
        choices=WhisperModel.choices,
        default=WhisperModel.BASE
    )
    language = models.CharField(
        max_length=10,
        choices=transcription_languages.LANGUAGE_CHOICES,
        default=Language.CZECH
    )
    current_step = models.CharField(max_length=100, blank=True, help_text=_("Current processing step (e.g. Extracting audio)"))
    text = models.TextField(blank=True)
    segments = models.JSONField(
        default=list,
        help_text=_('List of segments with timestamps: [{"start": 0.0, "end": 2.5, "text": "..."}]')
    )
    error_message = models.TextField(blank=True)
    processing_notes = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Notes about processing issues (e.g., chunks that needed fallback)')
    )
    celery_task_id = models.CharField(max_length=255, blank=True, help_text=_('Celery task ID for cancellation'))
    processing_duration_seconds = models.FloatField(null=True, blank=True, help_text=_("Real time spent processing in seconds"))
    delete_file_after_transcription = models.BooleanField(
        default=False,
        help_text=_('Delete media file after transcription completes')
    )
    notify_on_completion = models.BooleanField(
        default=False,
        help_text=_('Send email notification when transcription completes or fails')
    )

    # Live transcription fields
    is_live = models.BooleanField(
        default=False,
        help_text=_('Whether this transcription was created from live recording')
    )
    live_segments = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Streaming preview segments from live transcription session')
    )
    live_session_id = models.UUIDField(
        null=True,
        blank=True,
        help_text=_('ID of the LiveSession that created this transcription')
    )
    diarization_pending = models.BooleanField(
        default=False,
        help_text=_('Whether speaker diarization is running in the background')
    )

    # Ephemeral device notes
    is_ephemeral = models.BooleanField(
        default=False,
        db_index=True,
        help_text=_('Ephemeral device note: hidden from the web UI and purged after note_retention_hours.'),
    )

    # API upload idempotency
    api_upload_key = models.CharField(
        max_length=150,
        blank=True,
        default='',
        db_index=True,
        help_text=_('Idempotency key for API uploads: quote(device_id) + ":" + quote(recording_id)')
    )

    # Snapshot of media file metadata (preserved when file is deleted)
    original_filename_snapshot = models.CharField(
        max_length=255,
        blank=True,
        help_text=_('Original filename (preserved when media file is deleted)')
    )
    original_mime_type_snapshot = models.CharField(
        max_length=100,
        blank=True,
        help_text=_('Original MIME type (preserved when media file is deleted)')
    )
    original_file_size_snapshot = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Original file size in bytes (preserved when media file is deleted)')
    )
    original_duration_snapshot = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Original duration in seconds (preserved when media file is deleted)')
    )
    original_uploaded_at_snapshot = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_('Original upload timestamp (preserved when media file is deleted)')
    )
    media_deleted_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_('When the media file was deleted')
    )
    media_deleted_reason = models.CharField(
        max_length=20,
        blank=True,
        choices=MediaDeletedReason.choices,
        help_text=_('Why the media file was deleted (empty = unknown, deleted before this was tracked)')
    )

    # Chunking state
    is_chunked = models.BooleanField(
        default=False,
        help_text=_('Whether this transcription uses chunked processing')
    )
    total_chunks = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Total number of chunks for this transcription')
    )
    completed_chunks = models.PositiveIntegerField(
        default=0,
        help_text=_('Number of chunks completed')
    )
    failed_chunks = models.JSONField(
        default=list,
        blank=True,
        help_text=_('List of failed chunks with error info')
    )
    diarization_result = models.JSONField(
        null=True,
        blank=True,
        help_text=_('Pyannote diarization result for speaker mapping')
    )
    chunk_results = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Partial results from each chunk')
    )

    # Queue visibility
    queue_position = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Position in processing queue')
    )
    estimated_wait_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Estimated wait time before processing starts')
    )
    tags = models.ManyToManyField('Tag', blank=True, related_name='transcriptions')

    # Edit history (see core/revisions.py): counter of recorded edits and the last editor
    revision = models.PositiveIntegerField(default=0, db_default=0)
    last_edited_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    last_edited_at = models.DateTimeField(null=True, blank=True)
    created_by_api_key = models.ForeignKey(
        'accounts.ApiKey', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    created_at = models.DateTimeField(auto_now_add=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Transcription')
        verbose_name_plural = _('Transcriptions')
        constraints = [
            models.UniqueConstraint(
                fields=['owner', 'api_upload_key'],
                condition=~models.Q(api_upload_key=''),
                name='unique_owner_api_upload_key',
            ),
        ]

    def __str__(self):
        return self.title or f"Transcription of {self.display_filename}"

    def start_processing(self):
        self.status = self.Status.PROCESSING
        self.current_step = "Initializing..."
        self.processing_started_at = timezone.now()
        self.save(update_fields=['status', 'current_step', 'processing_started_at'])

    def update_step(self, step_message: str):
        self.current_step = step_message
        self.save(update_fields=['current_step'])

    @property
    def current_step_display(self):
        """Current step in the active language (stored text is English)."""
        from core.steps import translate_step
        return translate_step(self.current_step)

    def complete(self, text: str, segments: list, processing_notes: list = None):
        self.status = self.Status.COMPLETED
        self.text = text
        self.segments = segments
        self.completed_at = timezone.now()

        if processing_notes:
            self.processing_notes = processing_notes

        # Calculate duration if we have a start time
        if self.processing_started_at:
            delta = self.completed_at - self.processing_started_at
            self.processing_duration_seconds = delta.total_seconds()

        self.save(update_fields=['status', 'text', 'segments', 'completed_at', 'processing_duration_seconds', 'processing_notes'])
        self._purge_ephemeral_media()

    def fail(self, error_message: str):
        self.status = self.Status.FAILED
        self.error_message = error_message
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'error_message', 'completed_at'])
        self._purge_ephemeral_media()

    def cancel(self):
        """Cancel the transcription and revoke Celery task."""
        from celery.result import AsyncResult
        from inkscriptio.celery import app as celery_app

        # Revoke the Celery task if it exists
        if self.celery_task_id:
            celery_app.control.revoke(self.celery_task_id, terminate=True, signal='SIGKILL')

        self.status = self.Status.CANCELLED
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'completed_at'])
        self._purge_ephemeral_media()

    def _purge_ephemeral_media(self):
        """Delete the audio of an ephemeral note once it reaches a terminal state.
        Called from complete()/fail()/cancel() for the normal in-task and
        user-cancel paths. Bulk-status paths that bypass those methods (e.g.
        cleanup_orphaned_transcriptions, which uses QuerySet.update()) must
        call this explicitly per-row - it is NOT invoked automatically by a
        bare status change. The hourly cleanup_expired_notes task (added
        separately) is the final backstop for any remaining gap.
        No-op for regular (non-ephemeral) transcriptions.
        """
        if not self.is_ephemeral or self.media_file is None:
            return
        self.snapshot_media_metadata(self.MediaDeletedReason.AFTER_TRANSCRIPTION)  # persists snapshot fields
        self.media_file.delete()        # SET_NULL + post_delete removes the blob

    def get_estimated_seconds(self):
        """Estimate how many seconds the transcription will take."""
        if not self.media_file or not self.media_file.duration_seconds:
            return None
        
        # Real-time factors (RTF) measured on RTX 3060 12GB.
        # RTF = processing_time / audio_duration (lower = faster).
        # Benchmark: WhisperX large-v3, 65m39s audio → 6m00s = RTF 0.09
        rtf_map = {
            self.WhisperModel.TINY: 0.02,
            self.WhisperModel.BASE: 0.03,
            self.WhisperModel.SMALL: 0.05,
            self.WhisperModel.MEDIUM: 0.07,
            self.WhisperModel.LARGE: 0.08,
            self.WhisperModel.TURBO: 0.06,
            self.WhisperModel.WHISPERX: 0.09,  # measured: 3939s audio / 360s = 0.091
            self.WhisperModel.QWEN3_ASR: 0.07,
            self.WhisperModel.PARAKEET: 0.05,
            self.WhisperModel.CANARY: 0.08,
            self.WhisperModel.PARAKEET_ULTRA: 0.05,
            self.WhisperModel.PHONON: 0.07,  # M2 Pro, transcription on CPU + diarization on MPS
            self.WhisperModel.OPENAI: 0.1,
            self.WhisperModel.GOOGLE: 0.1,
            self.WhisperModel.ELEVENLABS: 0.1,
            self.WhisperModel.DEEPGRAM: 0.1,
        }
        
        factor = rtf_map.get(self.whisper_model, 1.0)
        return int(self.media_file.duration_seconds * factor)

    def get_estimated_time_display(self):
        """Return formatted estimate."""
        seconds = self.get_estimated_seconds()
        if not seconds:
            return _("unknown")
        if seconds < 60:
            return _("%(seconds)d s") % {"seconds": seconds}
        return _("%(minutes)d min %(seconds)02d s") % {"minutes": seconds // 60, "seconds": seconds % 60}

    def get_estimated_completion_time(self):
        """Calculate the wall-clock time when transcription should finish."""
        seconds = self.get_estimated_seconds()
        # We need both the estimate and the start time
        if not seconds or not self.processing_started_at:
            return None

        from datetime import timedelta
        return self.processing_started_at + timedelta(seconds=seconds)

    def incomplete_chunk_counts(self):
        """(failed, total) when parts of the audio are missing from the text, else None.

        A transcript is incomplete when failed_chunks is non-empty: chunks that
        failed after retries (WhisperX/Qwen3 chunked paths) or for which a NeMo
        model returned no output (Parakeet/Canary, recorded without is_chunked).
        total is total_chunks and may be None.
        """
        failed = self.failed_chunks or []
        if not failed:
            return None
        return len(failed), self.total_chunks

    # retry_single_chunk re-transcribes one chunk with WhisperX and rebuilds the
    # text from chunk_results; for these models that would silently mix in
    # another model (Qwen3) or replace the transcript (Parakeet/Canary).
    CHUNK_RETRY_UNSUPPORTED_MODELS = frozenset({
        WhisperModel.QWEN3_ASR, WhisperModel.PARAKEET, WhisperModel.CANARY,
        WhisperModel.PARAKEET_ULTRA, WhisperModel.PHONON,
    })

    # A requested single-chunk retry is shown as running for this long; after
    # that the Retry button is offered again (the task may have been lost).
    CHUNK_RETRY_IN_FLIGHT_SECONDS = 3600

    @staticmethod
    def chunk_retry_in_flight(chunk):
        """True when a retry of this failed-chunk entry was requested recently."""
        from django.utils import timezone
        from django.utils.dateparse import parse_datetime

        if not isinstance(chunk, dict):
            return False
        try:
            requested = parse_datetime(chunk.get('retry_requested_at') or '')
        except (TypeError, ValueError):
            return False
        if requested is None or timezone.is_naive(requested):
            return False
        age = (timezone.now() - requested).total_seconds()
        return 0 <= age < Transcription.CHUNK_RETRY_IN_FLIGHT_SECONDS

    @property
    def supports_chunk_retry(self):
        """False when a single failed chunk cannot be retried.

        Not for models whose retry would use another model, not when the
        source file no longer exists, and not for
        transcriptions whose chunk results were stored without a chunk index
        (before the retry merged by index): the recovered chunk could not be
        placed reliably. Such a file has to be transcribed again.
        """
        if self.whisper_model in self.CHUNK_RETRY_UNSUPPORTED_MODELS:
            return False
        if not self.media_file_id:
            # The source file is gone (deleted after transcription, by the
            # user or by retention): there is nothing to transcribe again.
            return False
        from core.utils import is_indexed_chunk_result
        return all(is_indexed_chunk_result(item) for item in (self.chunk_results or []))

    def get_processing_warnings(self):
        """Return user-friendly warnings about processing issues."""
        if not self.processing_notes:
            return None

        warnings = []
        fallback_ranges = []

        for note in self.processing_notes:
            if isinstance(note, dict) and note.get('start') is not None:
                start = int(note['start'])
                end = int(note['end'])
                recovered = note.get('recovered', False)

                # Format time range
                start_fmt = f"{start // 60}:{start % 60:02d}"
                end_fmt = f"{end // 60}:{end % 60:02d}"
                fallback_ranges.append(f"{start_fmt} - {end_fmt}")

        if fallback_ranges:
            ranges_str = ", ".join(fallback_ranges)
            warnings.append(
                _("Google Cloud failed to transcribe segments: %(ranges)s. "
                  "These parts were transcribed locally using Whisper.") % {'ranges': ranges_str}
            )

        # stale once someone assigned speakers by hand after the failure
        if any(isinstance(note, dict) and note.get('kind') == 'diarization_failed'
               for note in self.processing_notes) \
                and not any(isinstance(seg, dict) and seg.get('speaker') for seg in (self.segments or [])):
            warnings.append(_("Speakers could not be identified, so the transcript has no speaker labels."))

        return warnings if warnings else None

    def get_unique_speakers(self):
        """Return list of unique speakers with segment counts."""
        if not self.segments:
            return []

        speaker_counts = {}
        for segment in self.segments:
            speaker = segment.get('speaker')
            if speaker:
                speaker_counts[speaker] = speaker_counts.get(speaker, 0) + 1

        # Sort by speaker name (SPEAKER_00 before SPEAKER_01, custom names alphabetically)
        return [
            {'name': name, 'count': count}
            for name, count in sorted(speaker_counts.items())
        ]

    def rename_speaker(self, old_name: str, new_name: str) -> int:
        """
        Rename a speaker across all segments.
        Returns the number of segments updated.
        """
        if not self.segments:
            return 0

        updated_count = 0
        new_segments = []

        for segment in self.segments:
            new_segment = segment.copy()
            if new_segment.get('speaker') == old_name:
                new_segment['speaker'] = new_name
                updated_count += 1
            new_segments.append(new_segment)

        if updated_count > 0:
            self.segments = new_segments
            self.save(update_fields=['segments'])

        return updated_count

    def snapshot_media_metadata(self, reason=''):
        """Save media file metadata (and why/when it goes away) before deletion."""
        if self.media_file:
            self.original_filename_snapshot = self.media_file.original_filename
            self.original_mime_type_snapshot = self.media_file.mime_type
            self.original_file_size_snapshot = self.media_file.file_size
            self.original_duration_snapshot = self.media_file.duration_seconds
            self.original_uploaded_at_snapshot = self.media_file.created_at
            self.media_deleted_at = timezone.now()
            self.media_deleted_reason = reason
            self.save(update_fields=[
                'original_filename_snapshot',
                'original_mime_type_snapshot',
                'original_file_size_snapshot',
                'original_duration_snapshot',
                'original_uploaded_at_snapshot',
                'media_deleted_at',
                'media_deleted_reason',
            ])

    def get_sibling_transcriptions(self):
        """Return other transcriptions from the same media file."""
        if not self.media_file:
            return Transcription.objects.none()
        return self.media_file.transcriptions.exclude(pk=self.pk)

    @property
    def display_filename(self):
        """Return filename from file or snapshot."""
        if self.media_file:
            return self.media_file.original_filename
        return self.original_filename_snapshot or _("Unknown file")

    @property
    def display_duration(self):
        """Return duration from file or snapshot."""
        if self.media_file:
            return self.media_file.duration_seconds
        return self.original_duration_snapshot

    @property
    def display_file_size(self):
        """Return file size from file or snapshot."""
        if self.media_file:
            return self.media_file.file_size
        return self.original_file_size_snapshot

    @property
    def display_mime_type(self):
        """Return MIME type from file or snapshot."""
        if self.media_file:
            return self.media_file.mime_type
        return self.original_mime_type_snapshot


class TranscriptionRevision(models.Model):
    """One recorded edit of a transcription: who, when, old and new values.

    Holds transcript text in `changes`. Deleted with the transcription, never
    registered with auditlog.
    """

    class Kind(models.TextChoices):
        SEGMENT = 'segment', _('Sentence edited')
        RENAME_SPEAKER = 'rename_speaker', _('Speaker renamed')
        TITLE = 'title', _('Title changed')
        FULL_TEXT = 'full_text', _('Whole text replaced')
        RESTORE = 'restore', _('Earlier version restored')
        SYSTEM = 'system', _('Rebuilt by processing')

    transcription = models.ForeignKey(
        Transcription, on_delete=models.CASCADE, related_name='revisions')
    number = models.PositiveIntegerField()
    author = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    author_name = models.CharField(max_length=255, blank=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    changes = models.JSONField(default=dict)
    restored_from = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-number']
        verbose_name = _('Transcription Revision')
        verbose_name_plural = _('Transcription Revisions')
        constraints = [
            models.UniqueConstraint(
                fields=['transcription', 'number'], name='unique_transcription_revision'),
        ]

    def __str__(self):
        return f'{self.transcription_id} #{self.number}'


def directory_group_ids(user):
    """Identifiers of the identity provider's groups the user was in at the last sign-in.

    Only the identity the account signed in with last counts: what an older
    linked identity once listed must not keep giving access.
    """
    from accounts.models import UserIdentity
    groups = (UserIdentity.objects.filter(user=user, last_login_at__isnull=False)
              .order_by('-last_login_at', '-pk').values_list('groups', flat=True).first())
    if not isinstance(groups, list):
        return set()
    return {str(group) for group in groups if group}


class ShareGroup(models.Model):
    """A group of the identity provider that transcriptions can be shared with.

    Listed by the administrator; membership comes from the provider (the
    groups claim of the last sign-in), never from this application.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='share_groups')
    external_id = models.CharField(
        max_length=100,
        help_text=_('Identifier of the group at the identity provider (Entra ID: Object ID of the group)'))
    name = models.CharField(max_length=100, help_text=_('Name shown to users'))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = _('Sharing group')
        verbose_name_plural = _('Sharing groups')
        constraints = [
            models.UniqueConstraint(
                fields=['organization', 'external_id'], name='unique_share_group_per_organization'),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.external_id = (self.external_id or '').strip()
        super().save(*args, **kwargs)


class ShareQuerySet(models.QuerySet):
    def active(self):
        """Not revoked (may have expired; the owner can still extend it)."""
        return self.filter(revoked_at__isnull=True)

    def current(self):
        """Not revoked and not expired."""
        return self.active().filter(
            models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=timezone.now()))

    def usable_by(self, user):
        """Shares that give the user access right now. The one rule for it:

        sharing is switched on, the share is neither revoked nor expired, the
        user is an active account inside an organization, the owner is active
        and in the same organization, and neither of them is the demo account.
        A share for one person names the user as its recipient; a link for the
        organization counts once the user opened it (ShareMember) and only
        while such links are switched on; a share for a group counts while
        the user's last sign-in listed that group.
        """
        if user is None or not getattr(user, 'is_authenticated', False) or not user.is_active:
            return self.none()
        site = SiteSettings.get()
        if not site.sharing_enabled or site.demo_user_id == user.pk:
            return self.none()
        # Read from the database, not from the user object: a request that waited
        # for a lock must see a deactivation that was committed meanwhile.
        organization_id = UserProfile.objects.filter(user=user, user__is_active=True).values_list(
            'organization_id', flat=True).first()
        if organization_id is None:
            return self.none()
        reach = models.Q(scope=Share.Scope.USER, recipient=user)
        if site.sharing_org_links_enabled:
            reach |= models.Q(
                scope=Share.Scope.ORG, organization_id=organization_id,
                pk__in=ShareMember.objects.filter(user=user).values('share_id'))
        if site.sharing_groups_enabled:
            group_ids = directory_group_ids(user)
            if group_ids:
                reach |= models.Q(
                    scope=Share.Scope.GROUP, group__organization_id=organization_id,
                    group__external_id__in=group_ids)
        usable = self.current().filter(
            reach,
            transcription__is_ephemeral=False,
            transcription__owner__is_active=True,
            transcription__owner__profile__organization_id=organization_id,
        )
        if site.demo_user_id:
            usable = usable.exclude(transcription__owner_id=site.demo_user_id)
        # The owner needs no share (and must not appear as a recipient of the own link)
        return usable.exclude(transcription__owner=user)


class Share(models.Model):
    """A transcription shared with another user of the same organization.

    scope 'user': with one person (recipient). scope 'org': a link that any
    signed-in user of the organization can open; who opened it is in ShareMember.
    scope 'group': with the members of a group of the identity provider.
    Holds no transcript content. Revoking keeps the row (for the audit trail);
    deleting the transcription deletes its shares.
    """

    class Scope(models.TextChoices):
        USER = 'user', _('User')
        ORG = 'org', _('Link for the organization')
        GROUP = 'group', _('Group')

    class ShareRole(models.TextChoices):
        VIEWER = 'viewer', _('Viewer')
        EDITOR = 'editor', _('Editor')
        MANAGER = 'manager', _('Manager')

    objects = ShareQuerySet.as_manager()

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transcription = models.ForeignKey(Transcription, on_delete=models.CASCADE, related_name='shares')
    scope = models.CharField(max_length=10, choices=Scope.choices, default=Scope.USER)
    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name='received_shares')
    role = models.CharField(max_length=10, choices=ShareRole.choices, default=ShareRole.VIEWER)
    include_summary = models.BooleanField(default=True)
    include_audio = models.BooleanField(default=True)
    allow_export = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    # Link for the organization only
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # Share for a group only
    group = models.ForeignKey(
        ShareGroup, on_delete=models.CASCADE, null=True, blank=True, related_name='shares')
    # SHA-256 of the link token; the token itself is shown once and never stored
    token_hash = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['created_at']
        verbose_name = _('Share')
        verbose_name_plural = _('Shares')
        constraints = [
            models.UniqueConstraint(
                fields=['transcription', 'recipient'], condition=models.Q(revoked_at__isnull=True),
                name='unique_active_share_per_recipient'),
            models.UniqueConstraint(
                fields=['transcription'],
                condition=models.Q(revoked_at__isnull=True, scope='org'),
                name='unique_active_org_link'),
            models.UniqueConstraint(
                fields=['transcription', 'group'],
                condition=models.Q(revoked_at__isnull=True, scope='group'),
                name='unique_active_share_per_group'),
        ]

    def __str__(self):
        target = {self.Scope.ORG: 'org', self.Scope.GROUP: f'group {self.group_id}'}.get(
            self.scope, self.recipient_id)
        return f'{self.transcription_id} -> {target} ({self.role})'

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()


class ShareMember(models.Model):
    """A user who opened a link for the organization (Share with scope 'org')."""

    share = models.ForeignKey(Share, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='share_memberships')
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['joined_at']
        verbose_name = _('Share link user')
        verbose_name_plural = _('Share link users')
        constraints = [
            models.UniqueConstraint(fields=['share', 'user'], name='unique_share_member'),
        ]

    def __str__(self):
        return f'{self.share_id} / {self.user_id}'


class AIToolResult(models.Model):
    """Result from AI tools (summary, flashcards, etc.)."""

    class ToolType(models.TextChoices):
        SUMMARY = 'summary', _('Summary')
        FLASHCARDS = 'flashcards', _('Flashcards')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transcription = models.ForeignKey(
        Transcription,
        on_delete=models.CASCADE,
        related_name='ai_results'
    )
    tool_type = models.CharField(max_length=20, choices=ToolType.choices)
    result = models.JSONField()
    llm_provider = models.CharField(max_length=50)
    template = models.ForeignKey(
        'SummaryTemplate',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='results',
        help_text=_('Template used for this summary (null for flashcards)')
    )
    model_name = models.CharField(
        max_length=100,
        blank=True,
        help_text=_('Specific model used (e.g., llama3.2, gpt-4o-mini)')
    )
    tokens_used = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Total tokens consumed (if available)')
    )
    generation_time_seconds = models.FloatField(
        null=True,
        blank=True,
        help_text=_('Time taken to generate result')
    )
    automation_run = models.ForeignKey(
        'AutomationRun',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ai_results',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Generated Content')
        verbose_name_plural = _('Generated Content')

    def __str__(self):
        return gettext('%(tool)s for %(transcription)s') % {
            'tool': self.get_tool_type_display(), 'transcription': self.transcription}


class SummaryTemplate(models.Model):
    """Template for generating a summary."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(
        max_length=100,
        help_text=_('Template name (e.g. "Business meeting")')
    )
    prompt = models.TextField(
        help_text=_('Instructions for the LLM: what the summary should contain')
    )
    is_global = models.BooleanField(
        default=False,
        help_text=_('Visible to all users (only an admin can create a global template)')
    )
    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='summary_templates',
        help_text=_('Empty = global template created by an admin')
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_global', '-created_at']
        verbose_name = _('Summary Template')
        verbose_name_plural = _('Summary Templates')

    def __str__(self):
        if self.is_global:
            return gettext('%(name)s (Global)') % {'name': self.name}
        return f"{self.name} ({self.owner.username if self.owner else gettext('No Owner')})"


class SiteSettings(models.Model):
    """
    Singleton model for organization-wide settings.
    Managed via Django Admin.
    """
    # Defaults for new users
    default_model = models.CharField(
        max_length=30,
        default='base',
        choices=Transcription.WhisperModel.choices,
        help_text=_('Default Whisper model for new users')
    )
    default_strategy = models.CharField(
        max_length=20,
        default='local_secure',
        choices=Transcription.Strategy.choices,
        help_text=_('Default processing strategy for new users')
    )
    default_retention_files_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Default file retention in days (null = never delete)')
    )
    default_retention_transcriptions_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Default transcription retention in days (null = never delete)')
    )

    # Org-wide maximums (enforced limits)
    max_retention_files_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Maximum file retention allowed (null = no limit)')
    )
    max_retention_transcriptions_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Maximum transcription retention allowed (null = no limit)')
    )
    default_retention_summaries_days = models.PositiveIntegerField(
        _('Summary retention days'),
        null=True,
        blank=True,
        help_text=_('Delete AI summaries older than N days, for all users (null = no separate limit). '
                  'A summary is always deleted together with its transcription as well.')
    )
    audit_retention_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=730,
        help_text=_('Delete audit logs (auditlog entries, audit events) older than N days and strip '
                  'filenames from usage statistics older than N days (null = keep forever).')
    )

    # Chunking configuration
    chunk_duration_minutes = models.PositiveIntegerField(
        default=10,
        help_text=_('Duration of each chunk in minutes for large file processing')
    )
    chunk_overlap_seconds = models.PositiveIntegerField(
        default=5,
        help_text=_('Overlap between chunks in seconds to avoid word cutoff')
    )
    note_retention_hours = models.PositiveIntegerField(
        default=24,
        help_text=_('Hours to keep an ephemeral device note before it is purged.'),
    )

    # Enabled models configuration
    enabled_local_models = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Local models available to users, e.g. ["whisperx-large-v3", "large-v3", "turbo"]')
    )
    enabled_cloud_models = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Cloud models available to users, e.g. ["google-stt", "elevenlabs-stt"]')
    )

    # Export formats offered in the transcription detail and accepted by the
    # export views. Empty = all formats.
    EXPORT_FORMATS = (
        ('txt', 'TXT'),
        ('pdf', 'PDF'),
        ('docx', 'DOCX'),
        ('srt', 'SRT'),
        ('vtt', 'VTT'),
    )
    # Summaries are plain documents, subtitles make no sense for them.
    SUMMARY_EXPORT_FORMATS = ('txt', 'pdf', 'docx')
    # Formats that carry the AI disclosure as machine-readable metadata
    # (PDF Subject/Keywords/XMP, DOCX properties, WebVTT NOTE).
    AI_METADATA_EXPORT_FORMATS = ('pdf', 'docx', 'vtt')
    # Device API ?format= values whose output has no place for metadata.
    # JSON responses (text, segments) carry it in the 'ai_disclosure' key.
    API_FORMATS_WITHOUT_METADATA = ('txt', 'srt')
    enabled_export_formats = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Export formats offered to users. Nothing checked = all formats. '
                    'SRT and VTT apply to transcriptions only.')
    )

    # Ollama configuration
    ollama_base_url = models.URLField(
        default='http://localhost:11434',
        help_text=_('Ollama API base URL')
    )
    ollama_model = models.CharField(
        max_length=100,
        default='qwen3-8b-120k',
        help_text=_('Default Ollama model for summarization (GPU — fast, smaller context)')
    )
    ollama_model_large = models.CharField(
        max_length=100,
        blank=True,
        default='',
        help_text=_('Fallback model for long texts (CPU — slower, large context). Leave empty to always use default model.')
    )
    anthropic_model = models.CharField(
        max_length=100,
        default='claude-haiku-4-5-20251001',
        verbose_name=_('Anthropic Model'),
        help_text=_('Claude model for summarization, e.g. claude-haiku-4-5-20251001, claude-sonnet-4-6')
    )
    cloud_summarization_enabled = models.BooleanField(
        default=False,
        verbose_name=_('Cloud Summarization Enabled'),
        help_text=_('Allow users to generate summaries via Claude API. Blocked by Secure Mode.')
    )
    enabled_summary_providers = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Enabled AI providers for summarization, e.g. ["ollama", "openai"]')
    )

    # Security
    secure_mode_transcription = models.BooleanField(
        default=False,
        help_text=_('Force secure mode for transcription — disables cloud transcription site-wide (superusers exempt)')
    )
    secure_mode_summarization = models.BooleanField(
        default=False,
        help_text=_('Force secure mode for summarization — disables cloud summarization site-wide (superusers exempt)')
    )

    # Email notifications
    email_notifications_enabled = models.BooleanField(
        default=False,
        help_text=_('Global kill-switch for email notifications')
    )
    sso_admin_notification_enabled = models.BooleanField(
        default=True,
        help_text=_('Notify all superusers by email when a new user registers via SSO')
    )

    # AI disclosure (AI Act art. 50) - notice added to exports and clipboard copies
    ai_disclosure_summary_enabled = models.BooleanField(
        default=True,
        help_text=_('Mark exported and copied summaries as AI-generated (visible notice + file metadata)')
    )
    ai_disclosure_summary_text = models.CharField(
        max_length=200, blank=True, default='Shrnut\u00ed vytvo\u0159ila AI',
        help_text=_('Notice shown in summary exports. Empty = no notice.')
    )
    ai_disclosure_transcription_enabled = models.BooleanField(
        default=False,
        help_text=_('Mark exported and copied transcriptions as AI-generated (visible notice + file metadata)')
    )
    ai_disclosure_transcription_text = models.CharField(
        max_length=200, blank=True, default='P\u0159epis vytvo\u0159ila AI',
        help_text=_('Notice shown in transcription exports. Empty = no notice.')
    )
    ai_disclosure_metadata_formats_only = models.BooleanField(
        default=False,
        help_text=_('Allow only export formats that carry the AI notice as file metadata '
                    '(PDF, DOCX, VTT). TXT and SRT are then unavailable in the web UI and '
                    'in the device API.')
    )

    # Sharing transcriptions inside the organization
    sharing_enabled = models.BooleanField(
        default=False,
        help_text=_('Let users share their transcriptions with other users of the same organization')
    )
    sharing_max_role = models.CharField(
        max_length=10, default='editor',
        choices=[('viewer', _('Viewer (read only)')), ('editor', _('Editor (may correct the text)')),
                 ('manager', _('Manager (may also share it further)'))],
        help_text=_('Highest role a transcription can be shared with')
    )
    sharing_recipient_lookup = models.CharField(
        max_length=10, default='exact',
        choices=[('exact', _('Exact email address only')),
                 ('directory', _('Suggest users of the organization while typing'))],
        help_text=_('How a user finds the person to share with')
    )
    sharing_org_links_enabled = models.BooleanField(
        default=False,
        help_text=_('Let an owner create a link that any signed-in user of the organization can open')
    )
    sharing_org_link_max_role = models.CharField(
        max_length=10, default='viewer',
        choices=[('viewer', _('Viewer (read only)')), ('editor', _('Editor (may correct the text)'))],
        help_text=_('Highest role a link for the organization can give')
    )
    sharing_groups_enabled = models.BooleanField(
        default=False,
        help_text=_('Let an owner share a transcription with a group of the identity provider '
                    '(the groups are listed under Sharing groups)')
    )
    sharing_group_max_role = models.CharField(
        max_length=10, default='viewer',
        choices=[('viewer', _('Viewer (read only)')), ('editor', _('Editor (may correct the text)'))],
        help_text=_('Highest role a share for a group can give')
    )
    sharing_default_expiry_days = models.PositiveIntegerField(
        null=True, blank=True,
        help_text=_('End date offered for a new share, in days from today (empty = no end date offered)')
    )
    sharing_max_expiry_days = models.PositiveIntegerField(
        null=True, blank=True,
        help_text=_('Longest time a share may last, in days (empty = no limit). '
                    'Applies when a share is created or changed')
    )
    sharing_default_allow_export = models.BooleanField(
        default=False,
        help_text=_('Offer "may export" checked for a new share. Exports of a recipient carry the same AI notice')
    )
    sharing_email_notifications = models.BooleanField(
        default=False,
        help_text=_('Email a user when a transcription is shared with them. The message names the person '
                    'sharing and links to the application; it holds no title and no text')
    )

    # API v1
    api_enabled = models.BooleanField(
        _('API enabled'),
        default=False,
        help_text=_('Allow devices and applications (e.g. Claude) to use the API with personal API keys.')
    )
    api_read_sign_in_max_age_days = models.PositiveIntegerField(
        _('Sign-in max age for API reads and outgoing automation steps (days)'),
        default=30, null=True, blank=True,
        help_text=_('A key with the read scope works only while its owner has signed in to '
                    'the web application within this many days, and so do outgoing automation '
                    'steps (e-mail with a summary, webhook steps, cloud summaries started by '
                    'automations), so '
                    'a person removed from SSO also loses API read access and these automation '
                    'steps. Empty = no limit.')
    )
    mcp_enabled = models.BooleanField(
        _('MCP enabled'),
        default=False,
        help_text=_('Allow AI assistants to list, search and read transcriptions through the MCP '
                    'endpoint (/mcp) with personal API keys. Needs the API switched on.')
    )
    automation_keys_self_service = models.BooleanField(
        _('Users may create automation keys'),
        default=False,
        help_text=_('Off = only an administrator creates keys with the automation permission '
                    '(read only the transcriptions a webhook announced) and hands them over. '
                    'On = users create them on their API keys page, except users in secure mode '
                    'for summaries. Switching it off later leaves existing keys working.')
    )

    # SSO (OpenID Connect)
    sso_enabled = models.BooleanField(
        default=False,
        help_text=_('Show the single sign-on button on the login page')
    )
    sso_provider_name = models.CharField(
        max_length=50,
        default='Microsoft',
        help_text=_('Label on the SSO button: "Sign in with {name}"')
    )
    sso_allowed_group_ids = models.JSONField(
        _('Allowed groups'),
        default=list,
        blank=True,
        help_text=_('Groups or roles allowed to sign in, exactly as the identity provider sends them in the '
                    'groups claim (Entra ID object IDs, Keycloak group names, role names). Empty list = '
                    'everybody who can authenticate at the provider.')
    )
    sso_allowed_email_domains = models.JSONField(
        _('Allowed email domains'),
        default=list,
        blank=True,
        help_text=_('Email domains allowed to sign in, for example ["example.com"]. Empty list = no '
                    'restriction. Required for Google.')
    )
    sso_auto_create_users = models.BooleanField(
        default=True,
        help_text=_('Automatically create Django user on first SSO login (if user passes group check)')
    )

    # Demo access
    demo_user = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        help_text=_('User account for demo magic link login. Leave empty to disable demo links.')
    )
    demo_link_default_days = models.PositiveIntegerField(
        default=7,
        help_text=_('Default expiration in days for generated demo links')
    )
    demo_link_nonce = models.CharField(
        max_length=32,
        blank=True,
        default='',
        help_text=_('Active demo link nonce. Empty = no active link. Auto-set on generate.')
    )
    demo_link_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_('Expiration time of the current active demo link')
    )

    # Automations
    automations_enabled = models.BooleanField(
        default=False,
        help_text=_('Allow users to create and run automations')
    )
    automation_external_channels = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Channels automations may send content to. Empty = automations cannot send content anywhere.')
    )
    automation_summaries_per_hour = models.PositiveIntegerField(
        default=20,
        help_text=_('Maximum number of summaries automations may generate per user per hour')
    )
    automation_webhook_allowed_hosts = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Host names automation webhooks may be sent to, one per line. '
                    'Empty = webhooks are off.')
    )
    automation_webhook_allow_private = models.BooleanField(
        default=False,
        help_text=_('Allow webhooks to listed hosts that resolve to internal addresses '
                    '(for example a self-hosted n8n on the LAN). Off = public addresses only.')
    )
    AUTOMATION_CHANNEL_CHOICES = [
        ('email', _('Email with summary')),
        ('email_notification', _('Email notification (no content)')),
        ('webhook', _('Webhook (signal only)')),
    ]

    def is_automation_channel_enabled(self, channel):
        return channel in (self.automation_external_channels or [])

    def webhooks_enabled(self):
        return bool(self.is_automation_channel_enabled('webhook')
                    and self.automation_webhook_allowed_hosts)

    # Live transcription
    live_streaming_enabled = models.BooleanField(
        default=True,
        help_text=_('Enable live transcription feature')
    )
    max_concurrent_live_sessions = models.PositiveIntegerField(
        default=3,
        help_text=_('Maximum number of simultaneous live sessions across all users')
    )
    enabled_live_local_models = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Local models available for live streaming. Empty list = all enabled local models. '
                  'Example: ["turbo", "large-v3"]. Only WhisperX models support real-time streaming.')
    )
    LIVE_CAPABLE_LOCAL_MODELS = {'large-v3', 'turbo', 'whisperx-large-v3'}
    enabled_transcription_languages = models.JSONField(
        default=_default_transcription_languages,
        blank=True,
        help_text=_('Languages users can choose for a transcription. Empty list = every known language. '
                  'Not every model supports every language; see the language table in the documentation.')
    )
    enabled_live_cloud_models = models.JSONField(
        default=list,
        blank=True,
        help_text=_('Cloud models available for live streaming. Only deepgram-nova3 supports real-time streaming. '
                  'Other cloud models (OpenAI, Google STT, ElevenLabs) are batch-only and cannot stream.')
    )

    class Meta:
        verbose_name = _('Site Settings')
        verbose_name_plural = _('Site Settings')

    def __str__(self):
        return gettext('Site Settings')

    def save(self, *args, **kwargs):
        self.pk = 1  # Singleton pattern
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass  # Prevent deletion

    @property
    def effective_anthropic_api_key(self):
        """Returns Anthropic API key from ANTHROPIC_API_KEY environment variable."""
        return os.environ.get('ANTHROPIC_API_KEY', '')

    def get_ai_disclosure(self, kind):
        """Return the AI disclosure notice for 'summary' or 'transcription'.

        Empty string when the notice is switched off or blank. Always a single line
        without characters that XML forbids (the notice goes into PDF XMP and DOCX parts).
        """
        if kind not in ('summary', 'transcription'):
            raise ValueError(f'Unknown AI disclosure kind: {kind}')
        if not getattr(self, f'ai_disclosure_{kind}_enabled'):
            return ''
        text = _XML_INVALID_CHARS.sub(' ', getattr(self, f'ai_disclosure_{kind}_text') or '')
        return ' '.join(text.split())

    @classmethod
    def get(cls):
        """Get or create the singleton instance.

        On first creation, uses environment variables as defaults for
        ollama_base_url and ollama_model so Docker deployments pick up
        .env values automatically.
        """
        defaults = {}
        ollama_url = os.environ.get('OLLAMA_BASE_URL')
        if ollama_url:
            defaults['ollama_base_url'] = ollama_url
        ollama_model = os.environ.get('OLLAMA_MODEL')
        if ollama_model:
            defaults['ollama_model'] = ollama_model
        ollama_model_large = os.environ.get('OLLAMA_MODEL_LARGE')
        if ollama_model_large:
            defaults['ollama_model_large'] = ollama_model_large
        obj, _ = cls.objects.get_or_create(pk=1, defaults=defaults)
        return obj

    def get_local_model_choices(self, include_unbuilt=False):
        """Return enabled local models as form choices.

        include_unbuilt=True keeps models whose locally prepared files are missing
        (Parakeet Ultra, Phonon on macOS); the policy uses it so that a missing file is reported as
        model_missing, not model_not_allowed.

        With a macOS worker (LOCAL_WORKER_PLATFORM=macos) only models that run on
        Apple Silicon are offered (core/apple_silicon.py: MACOS_LOCAL_MODELS).
        """
        from core.transcription_policy import CLOUD_MODELS
        if not self.enabled_local_models:
            # Return all local models if none configured
            choices = [
                (k, v) for k, v in Transcription.WhisperModel.choices
                if k not in CLOUD_MODELS
            ]
        else:
            all_choices = dict(Transcription.WhisperModel.choices)
            choices = [(k, all_choices[k]) for k in self.enabled_local_models if k in all_choices]
        from core import apple_silicon
        if apple_silicon.is_macos_platform():
            choices = [(k, v) for k, v in choices if apple_silicon.is_supported(k)]
        # Phonon runs only on a macOS worker, once scripts/setup_phonon.sh installed it
        if not (apple_silicon.is_model_available(Transcription.WhisperModel.PHONON)
                or (include_unbuilt and apple_silicon.is_macos_platform())):
            choices = [(k, v) for k, v in choices if k != Transcription.WhisperModel.PHONON]
        # Parakeet Ultra has no hub fallback: offer it only once its checkpoint
        # has been built (scripts/download_parakeet_ultra_models.py)
        if not include_unbuilt and any(k == Transcription.WhisperModel.PARAKEET_ULTRA for k, _ in choices):
            from core.utils import parakeet_ultra_ready
            if not parakeet_ultra_ready():
                choices = [(k, v) for k, v in choices if k != Transcription.WhisperModel.PARAKEET_ULTRA]
        return choices

    def get_cloud_model_choices(self):
        """Return enabled cloud models as form choices."""
        from core.transcription_policy import CLOUD_MODELS
        if not self.enabled_cloud_models:
            # Return all cloud models if none configured
            return [
                (k, v) for k, v in Transcription.WhisperModel.choices
                if k in CLOUD_MODELS
            ]
        all_choices = dict(Transcription.WhisperModel.choices)
        return [(k, all_choices[k]) for k in self.enabled_cloud_models if k in all_choices]

    # Models that actually support real-time streaming
    LIVE_CAPABLE_CLOUD_MODELS = {'deepgram-nova3'}

    def get_live_local_model_choices(self):
        """Return local models available for live streaming.

        Only faster-whisper models support real-time streaming.
        Other local models (WhisperX, Qwen3-ASR) are batch-only.
        """
        all_choices = dict(self.get_local_model_choices())
        if self.enabled_live_local_models:
            return [
                (k, all_choices[k]) for k in self.enabled_live_local_models
                if k in all_choices and k in self.LIVE_CAPABLE_LOCAL_MODELS
            ]
        return [
            (k, v) for k, v in all_choices.items()
            if k in self.LIVE_CAPABLE_LOCAL_MODELS
        ]

    def get_live_cloud_model_choices(self):
        """Return cloud models available for live streaming.

        Only models that actually support real-time streaming are returned.
        Other cloud models (OpenAI, Google STT, ElevenLabs) are batch-only.
        """
        if not self.enabled_live_cloud_models:
            # Default: only models that actually support streaming
            return [
                (k, v) for k, v in self.get_cloud_model_choices()
                if k in self.LIVE_CAPABLE_CLOUD_MODELS
            ]
        all_choices = dict(Transcription.WhisperModel.choices)
        # Still enforce: only return models that are actually live-capable
        return [
            (k, all_choices[k]) for k in self.enabled_live_cloud_models
            if k in all_choices and k in self.LIVE_CAPABLE_CLOUD_MODELS
        ]

    def get_transcription_language_choices(self):
        """Return (code, name) pairs of the languages offered to users."""
        return transcription_languages.enabled_choices(self)

    def get_export_formats(self):
        """Export format keys allowed for transcriptions, in canonical order."""
        keys = [key for key, _label in self.EXPORT_FORMATS]
        if self.enabled_export_formats:
            enabled = set(self.enabled_export_formats)
            keys = [key for key in keys if key in enabled]
        if self.ai_disclosure_metadata_formats_only:
            keys = [key for key in keys if key in self.AI_METADATA_EXPORT_FORMATS]
        return keys

    def get_summary_export_formats(self):
        """Export format keys allowed for summaries (no subtitle formats)."""
        return [key for key in self.get_export_formats() if key in self.SUMMARY_EXPORT_FORMATS]

    def is_api_format_allowed(self, fmt):
        """Device API ?format=: refuse metadata-less formats when the AI Act switch is on."""
        return not (self.ai_disclosure_metadata_formats_only
                    and fmt in self.API_FORMATS_WITHOUT_METADATA)

    def get_enabled_summary_providers(self):
        """Vrátí povolené providery nebo výchozí."""
        if not self.enabled_summary_providers:
            return ["ollama"]  # Výchozí pouze local
        return self.enabled_summary_providers


class UserProfile(models.Model):
    """
    Per-user settings and preferences.
    Auto-created when User is created via signal.
    """
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile'
    )

    # User preferences (null = use site default)
    default_model = models.CharField(
        max_length=30,
        null=True,
        blank=True,
        choices=Transcription.WhisperModel.choices,
        help_text=_('Preferred Whisper model (null = use site default)')
    )
    default_strategy = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        choices=Transcription.Strategy.choices,
        help_text=_('Preferred processing strategy (null = use site default)')
    )
    retention_files_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('File retention preference in days (null = use site default)')
    )
    retention_transcriptions_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Transcription retention preference in days (null = use site default)')
    )
    delete_file_after_transcription = models.BooleanField(
        default=False,
        help_text=_('Delete media file immediately after transcription completes')
    )

    # Secure mode (dual control)
    secure_mode_transcription_enforced = models.BooleanField(
        default=False,
        help_text=_('Admin-enforced secure mode for transcription (user cannot disable)')
    )
    secure_mode_summarization_enforced = models.BooleanField(
        default=False,
        help_text=_('Admin-enforced secure mode for summarization (user cannot disable)')
    )
    secure_mode_transcription_user = models.BooleanField(
        default=False,
        help_text=_('User-enabled secure mode for transcription')
    )
    secure_mode_summarization_user = models.BooleanField(
        default=False,
        help_text=_('User-enabled secure mode for summarization')
    )

    # Email notifications
    email_notifications = models.BooleanField(
        default=False,
        help_text=_('Receive email notifications (transcription completed/failed)')
    )
    is_sso_user = models.BooleanField(
        default=False,
        help_text=_('SSO user (Azure AD, Google) — welcome email without password-reset link')
    )

    # Organization and SSO binding
    organization = models.ForeignKey(
        'accounts.Organization',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='profiles',
        help_text=_('Organization of the account. SSO accounts get it at sign-in; '
                    'empty = the account stays outside the organization')
    )
    sso_link_allowed = models.BooleanField(
        default=False,
        help_text=_('Let the next SSO sign-in with the email address of this account '
                    'bind to it. Switched off again once used')
    )

    # Skip notice: when the owner was last told that outgoing automation steps
    # are skipped (claimed by a conditional UPDATE, see notify_outward_skipped)
    automation_skip_notified_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_('When the account was last told that outgoing automation steps are skipped')
    )

    # Language preference
    language = models.CharField(
        max_length=10,
        choices=django_settings.LANGUAGES,
        default='',
        blank=True,
    )

    # Admin per-user overrides
    max_retention_files_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Admin override: max file retention for this user (null = use org-wide)')
    )
    max_retention_transcriptions_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=_('Admin override: max transcription retention for this user (null = use org-wide)')
    )

    class Meta:
        verbose_name = _('User Profile')
        verbose_name_plural = _('User Profiles')

    def __str__(self):
        return gettext('Profile for %(username)s') % {'username': self.user.username}

    @property
    def is_transcription_secure(self):
        """True if transcription cloud is disabled for this user."""
        if self.user.is_superuser:
            return False
        site = SiteSettings.get()
        return (
            site.secure_mode_transcription
            or self.secure_mode_transcription_enforced
            or self.secure_mode_transcription_user
        )

    @property
    def is_summarization_secure(self):
        """True if summarization cloud is disabled for this user."""
        if self.user.is_superuser:
            return False
        site = SiteSettings.get()
        return (
            site.secure_mode_summarization
            or self.secure_mode_summarization_enforced
            or self.secure_mode_summarization_user
        )

    @property
    def is_secure_mode(self):
        """True if both transcription AND summarization are in secure mode."""
        return self.is_transcription_secure and self.is_summarization_secure

    @property
    def effective_default_model(self):
        """User preference or site default.

        With a macOS worker, a stored local model it cannot run (Canary, Qwen3-ASR)
        falls back to the first offered local model, so API uploads and record-only
        uploads do not queue jobs the worker would reject.
        """
        model = self.default_model or SiteSettings.get().default_model
        from core import apple_silicon
        if apple_silicon.is_macos_platform() and model in apple_silicon.UNSUPPORTED_LOCAL_MODELS:
            choices = SiteSettings.get().get_local_model_choices()
            model = choices[0][0] if choices else apple_silicon.PARAKEET_MODEL
        return model

    @property
    def effective_default_strategy(self):
        """User preference or site default; forced to 'local_secure' if secure mode."""
        if self.is_transcription_secure:
            return 'local_secure'
        if self.default_strategy:
            return self.default_strategy
        return SiteSettings.get().default_strategy

    @staticmethod
    def _lowest_limit(*limits):
        """Lowest of the non-null limits, or None when no limit is set."""
        limits = [v for v in limits if v is not None]
        return min(limits) if limits else None

    @property
    def retention_files_cap(self):
        """Max file retention this user may set (per-user and org-wide max)."""
        return self._lowest_limit(self.max_retention_files_days, SiteSettings.get().max_retention_files_days)

    @property
    def retention_transcriptions_cap(self):
        """Max transcription retention this user may set (per-user and org-wide max)."""
        return self._lowest_limit(
            self.max_retention_transcriptions_days, SiteSettings.get().max_retention_transcriptions_days
        )

    @property
    def default_retention_files_days(self):
        """Site default file retention, capped for this user (used when the user leaves it empty)."""
        return self._capped(SiteSettings.get().default_retention_files_days, self.retention_files_cap)

    @property
    def default_retention_transcriptions_days(self):
        """Site default transcription retention, capped for this user."""
        return self._capped(
            SiteSettings.get().default_retention_transcriptions_days, self.retention_transcriptions_cap
        )

    @staticmethod
    def _capped(value, cap):
        if cap is not None and (value is None or value > cap):
            return cap
        return value

    @property
    def effective_retention_files_days(self):
        """User preference (or site default), capped by admin/org limits. None = never delete."""
        if self.retention_files_days is None:
            return self.default_retention_files_days
        return self._capped(self.retention_files_days, self.retention_files_cap)

    @property
    def effective_retention_transcriptions_days(self):
        """User preference (or site default), capped by admin/org limits. None = never delete."""
        if self.retention_transcriptions_days is None:
            return self.default_retention_transcriptions_days
        return self._capped(self.retention_transcriptions_days, self.retention_transcriptions_cap)


class TranscriptionLog(models.Model):
    """Append-only log for persistent transcription statistics.
    Survives deletion of Transcription records (retention, manual delete).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='transcription_logs')
    username = models.CharField(max_length=150)
    created_at = models.DateTimeField(db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    audio_duration_seconds = models.FloatField(null=True, blank=True)
    processing_duration_seconds = models.FloatField(null=True, blank=True)
    processing_strategy = models.CharField(max_length=20)
    whisper_model = models.CharField(max_length=50)
    status = models.CharField(max_length=20)
    original_filename = models.CharField(max_length=500, blank=True, default='')
    language = models.CharField(max_length=20, blank=True, default='')

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Transcription Log')
        verbose_name_plural = _('Transcription Logs')
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['processing_strategy', 'created_at']),
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"{self.username} - {self.whisper_model} - {self.status} ({self.created_at:%Y-%m-%d %H:%M})"


class SummaryLog(models.Model):
    """Append-only log for persistent AI summary statistics.
    Survives deletion of AIToolResult records (retention, cascade).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='summary_logs')
    username = models.CharField(max_length=150)
    created_at = models.DateTimeField(db_index=True)
    llm_provider = models.CharField(max_length=50)
    model_name = models.CharField(max_length=100, blank=True, default='')
    tokens_used = models.PositiveIntegerField(null=True, blank=True)
    generation_time_seconds = models.FloatField(null=True, blank=True)
    status = models.CharField(max_length=20)
    transcription_filename = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Summary Log')
        verbose_name_plural = _('Summary Logs')
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['llm_provider', 'created_at']),
        ]

    def __str__(self):
        return f"{self.username} - {self.llm_provider}/{self.model_name} - {self.status} ({self.created_at:%Y-%m-%d %H:%M})"


class LiveSession(models.Model):
    """Tracks active and completed live recording sessions."""

    class Status(models.TextChoices):
        ACTIVE = 'active', _('Active')
        STOPPED = 'stopped', _('Stopped')
        UPLOADING = 'uploading', _('Uploading')
        PROCESSING = 'processing', _('Processing')
        COMPLETED = 'completed', _('Completed')
        FAILED = 'failed', _('Failed')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='live_sessions')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    strategy = models.CharField(max_length=20, choices=Transcription.Strategy.choices)
    model_name = models.CharField(max_length=50)
    language = models.CharField(max_length=10, choices=transcription_languages.LANGUAGE_CHOICES, default='cs')
    transcription = models.OneToOneField(
        Transcription, null=True, blank=True, on_delete=models.CASCADE,
        related_name='live_session'
    )  # CASCADE: streaming_segments hold transcript text, must not outlive retention
    streaming_segments = models.JSONField(default=list, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    # Written by the WebSocket consumer while the connection is open
    last_seen_at = models.DateTimeField(null=True, blank=True)
    stopped_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    audio_duration_seconds = models.FloatField(null=True, blank=True)
    total_chunks_received = models.IntegerField(default=0)

    class Meta:
        ordering = ['-started_at']
        verbose_name = _('Live Session')
        verbose_name_plural = _('Live Sessions')

    def __str__(self):
        return f"LiveSession {self.id} ({self.status})"

    # A session not seen for this long belongs to a server process that died
    STALE_AFTER = timedelta(minutes=2)

    @classmethod
    def running(cls):
        """Sessions that occupy a live slot: active and with a living connection."""
        return cls.objects.filter(status=cls.Status.ACTIVE,
                                  last_seen_at__gte=timezone.now() - cls.STALE_AFTER)


class Automation(models.Model):
    """User-defined automation: trigger + conditions + ordered steps."""

    class Trigger(models.TextChoices):
        TRANSCRIPTION_COMPLETED = 'transcription_completed', _('Transcription completed')
        AUTOMATION_COMPLETED = 'automation_completed', _('Another automation completed')

    class TagMode(models.TextChoices):
        ANY = 'any', _('Any of the tags')
        ALL = 'all', _('All of the tags')

    MAX_PER_USER = 10
    MAX_STEPS = 5
    MAX_DEPTH = 3

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='automations')
    name = models.CharField(max_length=100)
    enabled = models.BooleanField(default=False)
    trigger_type = models.CharField(max_length=30, choices=Trigger.choices)
    trigger_automation = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='chained_automations',
    )
    condition_tags = models.ManyToManyField(Tag, blank=True, related_name='automations')
    condition_tag_mode = models.CharField(
        max_length=3, choices=TagMode.choices, default=TagMode.ANY)
    condition_tag_required = models.BooleanField(
        default=False,
        help_text=_('True once the user saved a tag condition; an emptied condition then never matches'),
    )
    condition_sources = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = _('Automation')
        verbose_name_plural = _('Automations')

    def __str__(self):
        return self.name

    def matches(self, transcription, source):
        """Check conditions. The caller supplies the media source (see engine)."""
        if self.condition_sources and source not in self.condition_sources:
            return False
        if not self.condition_tag_required:
            return True
        wanted = set(self.condition_tags.values_list('pk', flat=True))
        if not wanted:
            return False
        have = set(transcription.tags.values_list('pk', flat=True))
        if self.condition_tag_mode == self.TagMode.ALL:
            return wanted <= have
        return bool(wanted & have)

    def get_invalid_reason(self):
        """Return a translated reason why this automation cannot run, '' when valid."""
        steps = list(self.steps.all())
        if not steps:
            return _('The automation has no steps.')
        if (self.trigger_type == self.Trigger.AUTOMATION_COMPLETED
                and self.trigger_automation_id is None):
            return _('The triggering automation no longer exists.')
        from core.automations.actions import REGISTRY
        for position, step in enumerate(steps, start=1):
            if step.action_type == 'send_webhook' and step.webhook_endpoint_id is None:
                return _('Step %(position)d: the webhook endpoint was deleted.') % {
                    'position': position}
            if step.action_type not in REGISTRY:
                return _('Step %(position)d: unknown step type.') % {'position': position}
            if step.action_type == 'create_summary' and step.summary_template_id is None:
                return _('Step %(position)d: the summary template was deleted.') % {
                    'position': position}
        return ''


class AutomationStep(models.Model):
    automation = models.ForeignKey(Automation, on_delete=models.CASCADE, related_name='steps')
    order = models.PositiveSmallIntegerField()
    action_type = models.CharField(max_length=50)
    config = models.JSONField(default=dict, blank=True)
    summary_template = models.ForeignKey(
        'SummaryTemplate', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+',
    )
    webhook_endpoint = models.ForeignKey(
        'WebhookEndpoint', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+',
    )

    class Meta:
        ordering = ['order']
        unique_together = ('automation', 'order')
        verbose_name = _('Automation Step')
        verbose_name_plural = _('Automation Steps')

    def __str__(self):
        return f'{self.automation_id}#{self.order} {self.action_type}'


class AutomationRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = 'running', _('Running')
        COMPLETED = 'completed', _('Completed')
        FAILED = 'failed', _('Failed')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    automation = models.ForeignKey(Automation, on_delete=models.CASCADE, related_name='runs')
    transcription = models.ForeignKey(
        Transcription, on_delete=models.CASCADE, related_name='automation_runs')
    parent_run = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL, related_name='child_runs')
    depth = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RUNNING)
    current_step = models.PositiveSmallIntegerField(default=0)
    source = models.CharField(max_length=20, blank=True)
    steps_snapshot = models.JSONField(default=list, blank=True)
    step_results = models.JSONField(default=list, blank=True)
    # Transcript state when the run started: a chunked transcription can complete
    # with failed chunks, the run then works on partial text.
    transcript_incomplete = models.BooleanField(default=False)
    transcript_failed_chunks = models.PositiveIntegerField(null=True, blank=True)
    transcript_total_chunks = models.PositiveIntegerField(null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']
        verbose_name = _('Automation Run')
        verbose_name_plural = _('Automation Runs')
        constraints = [
            models.UniqueConstraint(
                fields=['automation', 'transcription'],
                name='unique_automation_run_per_transcription'),
        ]

    def __str__(self):
        return f'{self.automation_id} / {self.transcription_id} ({self.status})'


class WebhookEndpoint(models.Model):
    """A user's webhook target. URL (path and query are secret) and signing secret
    are encrypted at rest; only the host is stored in clear."""

    MAX_PER_USER = 10

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='webhook_endpoints')
    name = models.CharField(max_length=100)
    url_encrypted = models.TextField()
    secret_encrypted = models.TextField()
    host = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = _('Webhook Endpoint')
        verbose_name_plural = _('Webhook Endpoints')

    def __str__(self):
        return f'{self.name} ({self.host})'

    @classmethod
    @sensitive_variables('url', 'secret', 'target')
    def create_for(cls, owner, name, url):
        """Store an endpoint; returns (endpoint, plain_secret). The URL is not checked
        against the allowed hosts here (the caller does that); the host column comes
        from the one URL parser in core.automations.hosts."""
        import secrets
        from core.automations import hosts, secretbox
        target = hosts.parse_webhook_url(url)
        secret = secrets.token_urlsafe(32)
        endpoint = cls.objects.create(
            owner=owner, name=name, host=target.host,
            url_encrypted=secretbox.encrypt(url),
            secret_encrypted=secretbox.encrypt(secret),
        )
        return endpoint, secret

    def get_url(self):
        from core.automations import secretbox
        return secretbox.decrypt(self.url_encrypted)

    def get_secret(self):
        from core.automations import secretbox
        return secretbox.decrypt(self.secret_encrypted)


class WebhookDelivery(models.Model):
    """One webhook delivery attempt chain for a transcription (status log, no content)."""

    READ_WINDOW = timedelta(days=7)

    class Status(models.TextChoices):
        PENDING = 'pending', _('Pending')
        DELIVERED = 'delivered', _('Delivered')
        FAILED = 'failed', _('Failed')
        UNKNOWN = 'unknown', _('Unknown')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='webhook_deliveries')
    transcription = models.ForeignKey(
        Transcription, on_delete=models.CASCADE, related_name='webhook_deliveries')
    endpoint = models.ForeignKey(
        WebhookEndpoint, null=True, on_delete=models.SET_NULL, related_name='deliveries')
    run = models.ForeignKey(
        AutomationRun, null=True, on_delete=models.SET_NULL, related_name='webhook_deliveries')
    created_at = models.DateTimeField(auto_now_add=True)
    readable_until = models.DateTimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    tries = models.PositiveSmallIntegerField(default=0)
    last_status = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Webhook Delivery')
        verbose_name_plural = _('Webhook Deliveries')

    def __str__(self):
        return f'{self.id} ({self.status})'


# =============================================================================
# AUDIT LOG REGISTRATION
# =============================================================================
# Track changes to models for security and debugging purposes

# MediaFile: track all changes (uploads, deletions)
auditlog.register(MediaFile)

# Tag: track all changes
auditlog.register(Tag)

# Transcription: track meaningful changes, exclude processing noise
auditlog.register(
    Transcription,
    exclude_fields=[
        'current_step',           # Changes frequently during processing
        'celery_task_id',         # Internal task tracking
        'processing_started_at',  # Auto-updated timestamp
        'completed_at',           # Auto-updated timestamp
        'processing_duration_seconds',  # Calculated field
        'completed_chunks',       # Changes frequently during chunked processing
        'chunk_results',          # Large data, changes frequently
        'queue_position',         # Changes frequently as queue processes
        'estimated_wait_seconds', # Calculated field, changes frequently
        'text',            # Transcript content - not audited (privacy + noise)
        'segments',        # Large transcript JSON - not audited
        'live_segments',   # Large live transcript JSON - not audited
        'revision',        # Counter of edits, the edits are in TranscriptionRevision
        'last_edited_at',  # Changes with every edit
    ]
)

# Share: who shares what with whom (no content in it)
auditlog.register(Share, exclude_fields=['token_hash'])
auditlog.register(ShareMember)
auditlog.register(ShareGroup)

# AIToolResult: track metadata changes, not the summary content
auditlog.register(
    AIToolResult,
    exclude_fields=['result'],  # Summary content - not audited (privacy, would outlive retention)
)

# SummaryTemplate: track all changes
auditlog.register(SummaryTemplate)

# SiteSettings: track all changes (org-wide settings are important)
auditlog.register(SiteSettings)

# UserProfile: track meaningful changes
auditlog.register(
    UserProfile,
    exclude_fields=[
        'id',  # Internal
    ]
)

# LiveSession: track metadata changes, not the live transcript
auditlog.register(
    LiveSession,
    exclude_fields=['streaming_segments'],  # Live transcript content - not audited
)

# Tag: track all changes
auditlog.register(Tag)

# Automations: track configuration. AutomationRun is deliberately not registered:
# its state transitions use QuerySet.update() (invisible to auditlog), and the
# AUTOMATION_RUN audit events are the trail for runs.
auditlog.register(Automation)
auditlog.register(AutomationStep)

# Webhook endpoints: the encrypted URL and secret must never reach the audit log.
# WebhookDelivery is deliberately not registered.
auditlog.register(WebhookEndpoint, exclude_fields=['url_encrypted', 'secret_encrypted'])

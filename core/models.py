import uuid
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from auditlog.registry import auditlog


class MediaFile(models.Model):
    """Uploaded audio/video file."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='media_files')
    file = models.FileField(upload_to='uploads/%Y/%m/')
    original_filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100)
    file_size = models.PositiveIntegerField(help_text='Size in bytes')
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.original_filename


class Transcription(models.Model):
    """Transcription of a media file."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PROCESSING = 'processing', 'Processing'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'

    class WhisperModel(models.TextChoices):
        # Local Models
        TINY = 'tiny', 'Whisper Tiny (Local)'
        BASE = 'base', 'Whisper Base (Local)'
        SMALL = 'small', 'Whisper Small (Local)'
        MEDIUM = 'medium', 'Whisper Medium (Local)'
        LARGE = 'large-v3', 'Whisper Large v3 (Local)'
        TURBO = 'turbo', 'Whisper Large v3 Turbo (Local - Recommended)'
        WHISPERX = 'whisperx-large-v3', 'WhisperX Large v3 (Local + Alignment)'
        PARAKEET = 'nvidia-parakeet', 'NVIDIA Parakeet (Local - Coming Soon)'
        
        # Cloud Models
        OPENAI = 'openai-whisper', 'OpenAI Whisper v3 (Cloud)'
        GOOGLE = 'google-stt', 'Google Cloud Speech-to-Text (Cloud)'

    class Language(models.TextChoices):
        CZECH = 'cs', 'Czech'
        ENGLISH = 'en', 'English'

    class Strategy(models.TextChoices):
        LOCAL = 'local_secure', 'Local Secure (100% Private)'
        CLOUD = 'cloud_fast', 'Cloud Fast (API Based)'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    media_file = models.OneToOneField(
        MediaFile,
        on_delete=models.CASCADE,
        related_name='transcription'
    )
    title = models.CharField(max_length=255, blank=True, help_text="Custom title for this transcription")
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
        choices=Language.choices,
        default=Language.CZECH
    )
    current_step = models.CharField(max_length=100, blank=True, help_text="Current processing step (e.g. Extracting audio)")
    text = models.TextField(blank=True)
    segments = models.JSONField(
        default=list,
        help_text='List of segments with timestamps: [{"start": 0.0, "end": 2.5, "text": "..."}]'
    )
    error_message = models.TextField(blank=True)
    processing_notes = models.JSONField(
        default=list,
        blank=True,
        help_text='Notes about processing issues (e.g., chunks that needed fallback)'
    )
    celery_task_id = models.CharField(max_length=255, blank=True, help_text='Celery task ID for cancellation')
    processing_duration_seconds = models.FloatField(null=True, blank=True, help_text="Real time spent processing in seconds")
    created_at = models.DateTimeField(auto_now_add=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title or f"Transcription of {self.media_file.original_filename}"

    @property
    def owner(self):
        return self.media_file.owner

    def start_processing(self):
        self.status = self.Status.PROCESSING
        self.current_step = "Initializing..."
        self.processing_started_at = timezone.now()
        self.save(update_fields=['status', 'current_step', 'processing_started_at'])

    def update_step(self, step_message: str):
        self.current_step = step_message
        self.save(update_fields=['current_step'])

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

    def fail(self, error_message: str):
        self.status = self.Status.FAILED
        self.error_message = error_message
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'error_message', 'completed_at'])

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

    def get_estimated_seconds(self):
        """Estimate how many seconds the transcription will take."""
        if not self.media_file.duration_seconds:
            return None
        
        # Updated Real-time factors based on user measurements (Large-v3 ~ 1.5x)
        rtf_map = {
            self.WhisperModel.TINY: 0.1,
            self.WhisperModel.BASE: 0.15,
            self.WhisperModel.SMALL: 0.4,
            self.WhisperModel.MEDIUM: 0.8,
            self.WhisperModel.LARGE: 1.5,
            self.WhisperModel.TURBO: 1.2,
            self.WhisperModel.WHISPERX: 2.5, # WhisperX is slower due to alignment pass
            self.WhisperModel.PARAKEET: 0.5,
            self.WhisperModel.OPENAI: 0.1,
            self.WhisperModel.GOOGLE: 0.1,
        }
        
        factor = rtf_map.get(self.whisper_model, 1.0)
        return int(self.media_file.duration_seconds * factor)

    def get_estimated_time_display(self):
        """Return formatted estimate."""
        seconds = self.get_estimated_seconds()
        if not seconds:
            return "unknown"
        if seconds < 60:
            return f"{seconds} seconds"
        return f"{seconds // 60} min {seconds % 60} sec"

    def get_estimated_completion_time(self):
        """Calculate the wall-clock time when transcription should finish."""
        seconds = self.get_estimated_seconds()
        # We need both the estimate and the start time
        if not seconds or not self.processing_started_at:
            return None

        from datetime import timedelta
        return self.processing_started_at + timedelta(seconds=seconds)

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
                f"Google Cloud failed to transcribe segments: {ranges_str}. "
                f"These parts were transcribed locally using Whisper."
            )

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


class AIToolResult(models.Model):
    """Result from AI tools (summary, flashcards, etc.)."""

    class ToolType(models.TextChoices):
        SUMMARY = 'summary', 'Summary'
        FLASHCARDS = 'flashcards', 'Flashcards'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transcription = models.ForeignKey(
        Transcription,
        on_delete=models.CASCADE,
        related_name='ai_results'
    )
    tool_type = models.CharField(max_length=20, choices=ToolType.choices)
    result = models.JSONField()
    llm_provider = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.get_tool_type_display()} for {self.transcription}"


# =============================================================================
# AUDIT LOG REGISTRATION
# =============================================================================
# Track changes to models for security and debugging purposes

# MediaFile: track all changes (uploads, deletions)
auditlog.register(MediaFile)

# Transcription: track meaningful changes, exclude processing noise
auditlog.register(
    Transcription,
    exclude_fields=[
        'current_step',           # Changes frequently during processing
        'celery_task_id',         # Internal task tracking
        'processing_started_at',  # Auto-updated timestamp
        'completed_at',           # Auto-updated timestamp
        'processing_duration_seconds',  # Calculated field
    ]
)

# AIToolResult: track all changes
auditlog.register(AIToolResult)

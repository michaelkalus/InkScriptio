from django.db import migrations


def backfill_transcription_logs(apps, schema_editor):
    """Create TranscriptionLog entries from existing completed/failed Transcriptions."""
    Transcription = apps.get_model('core', 'Transcription')
    TranscriptionLog = apps.get_model('core', 'TranscriptionLog')

    import uuid

    transcriptions = Transcription.objects.filter(
        status__in=['completed', 'failed']
    ).select_related('owner', 'media_file')

    logs_to_create = []
    for t in transcriptions:
        audio_duration = None
        if t.media_file and t.media_file.duration_seconds:
            audio_duration = float(t.media_file.duration_seconds)
        elif t.original_duration_snapshot:
            audio_duration = float(t.original_duration_snapshot)

        logs_to_create.append(TranscriptionLog(
            id=uuid.uuid4(),
            user=t.owner,
            username=t.owner.username if t.owner else 'unknown',
            created_at=t.created_at,
            completed_at=t.completed_at,
            audio_duration_seconds=audio_duration,
            processing_duration_seconds=t.processing_duration_seconds,
            processing_strategy=t.processing_strategy or '',
            whisper_model=t.whisper_model or '',
            status=t.status,
            original_filename=t.media_file.original_filename if t.media_file else (t.original_filename_snapshot or ''),
            language=t.language or '',
        ))

    if logs_to_create:
        TranscriptionLog.objects.bulk_create(logs_to_create, batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0021_add_transcription_log'),
    ]

    operations = [
        migrations.RunPython(
            backfill_transcription_logs,
            reverse_code=migrations.RunPython.noop,
        ),
    ]

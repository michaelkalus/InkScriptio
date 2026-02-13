from django.db import migrations


def backfill_summary_logs(apps, schema_editor):
    """Create SummaryLog entries from existing AIToolResult records."""
    AIToolResult = apps.get_model('core', 'AIToolResult')
    SummaryLog = apps.get_model('core', 'SummaryLog')

    results = AIToolResult.objects.select_related(
        'transcription', 'transcription__owner'
    ).all()

    logs_to_create = []
    for r in results:
        owner = r.transcription.owner if r.transcription else None
        # Determine status from result JSON
        status = 'completed'
        if isinstance(r.result, dict):
            status = r.result.get('status', 'completed')

        # Get filename from transcription
        filename = ''
        if r.transcription:
            if r.transcription.media_file:
                filename = r.transcription.media_file.original_filename or ''
            elif r.transcription.original_filename_snapshot:
                filename = r.transcription.original_filename_snapshot

        logs_to_create.append(SummaryLog(
            user=owner,
            username=owner.username if owner else 'unknown',
            created_at=r.created_at,
            llm_provider=r.llm_provider or '',
            model_name=r.model_name or '',
            tokens_used=r.tokens_used,
            generation_time_seconds=r.generation_time_seconds,
            status=status,
            transcription_filename=filename,
        ))

    if logs_to_create:
        SummaryLog.objects.bulk_create(logs_to_create, batch_size=500)

    return f"Created {len(logs_to_create)} SummaryLog entries"


def reverse_backfill(apps, schema_editor):
    SummaryLog = apps.get_model('core', 'SummaryLog')
    SummaryLog.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0023_add_summary_log'),
    ]

    operations = [
        migrations.RunPython(backfill_summary_logs, reverse_backfill),
    ]

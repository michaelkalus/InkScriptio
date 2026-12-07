"""Remove summary / live transcript content from existing auditlog entries.

AIToolResult.result (summary text) and LiveSession.streaming_segments (live
transcript) used to be audited in full, so their content outlived the data
retention in auditlog_logentry. Both fields are now excluded from auditing;
this strips what is already stored. The entries themselves (who/when/what
action) are kept. Irreversible by design: reverse is a no-op.
"""
from django.db import migrations

# content type model name -> fields whose values must not stay in the audit trail
CONTENT_FIELDS = {
    'aitoolresult': ['result'],
    'livesession': ['streaming_segments'],
}
BATCH_SIZE = 500


def strip_content(apps, schema_editor):
    ContentType = apps.get_model('contenttypes', 'ContentType')
    LogEntry = apps.get_model('auditlog', 'LogEntry')

    for model_name, fields in CONTENT_FIELDS.items():
        ct = ContentType.objects.filter(app_label='core', model=model_name).first()
        if ct is None:
            continue
        batch = []
        for entry in LogEntry.objects.filter(content_type=ct).iterator(chunk_size=BATCH_SIZE):
            changed = False
            if isinstance(entry.changes, dict):
                for field in fields:
                    if field in entry.changes:
                        del entry.changes[field]
                        changed = True
            if entry.changes_text:
                entry.changes_text = ''
                changed = True
            if entry.serialized_data is not None:
                entry.serialized_data = None
                changed = True
            if changed:
                batch.append(entry)
            if len(batch) >= BATCH_SIZE:
                LogEntry.objects.bulk_update(batch, ['changes', 'changes_text', 'serialized_data'])
                batch = []
        if batch:
            LogEntry.objects.bulk_update(batch, ['changes', 'changes_text', 'serialized_data'])


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0053_sitesettings_audit_retention_days_and_more'),
        ('auditlog', '0017_add_actor_email'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.RunPython(strip_content, migrations.RunPython.noop),
    ]

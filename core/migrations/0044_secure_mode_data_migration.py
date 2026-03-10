from django.db import migrations


def migrate_secure_mode_forward(apps, schema_editor):
    # NOTE: The old fields (secure_mode_global, secure_mode_enforced, secure_mode_user)
    # were removed by migration 0043_secure_mode_split before this migration runs.
    # Data migration from old to new fields is therefore not possible via the ORM
    # historical model. The new fields default to False, which matches the previous
    # default behavior (secure mode off by default).
    # If a live database needs data migration, run the migration BEFORE applying 0043,
    # or use a raw SQL approach on the actual columns while they still exist.
    pass


def migrate_secure_mode_backward(apps, schema_editor):
    # Reverse: nothing to revert since forward is a no-op.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0043_secure_mode_split'),
    ]

    operations = [
        migrations.RunPython(
            migrate_secure_mode_forward,
            migrate_secure_mode_backward,
        ),
    ]

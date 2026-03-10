from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0044_secure_mode_data_migration'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='sitesettings',
            name='secure_mode_global',
        ),
        migrations.RemoveField(
            model_name='userprofile',
            name='secure_mode_enforced',
        ),
        migrations.RemoveField(
            model_name='userprofile',
            name='secure_mode_user',
        ),
    ]

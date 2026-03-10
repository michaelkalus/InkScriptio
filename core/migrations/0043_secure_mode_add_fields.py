from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0042_remove_sitesettings_anthropic_api_key'),
    ]

    operations = [
        migrations.AddField(
            model_name='sitesettings',
            name='secure_mode_transcription',
            field=models.BooleanField(
                default=False,
                help_text='Force secure mode for transcription — disables cloud transcription site-wide (superusers exempt)'
            ),
        ),
        migrations.AddField(
            model_name='sitesettings',
            name='secure_mode_summarization',
            field=models.BooleanField(
                default=False,
                help_text='Force secure mode for summarization — disables cloud summarization site-wide (superusers exempt)'
            ),
        ),
        migrations.AddField(
            model_name='userprofile',
            name='secure_mode_transcription_enforced',
            field=models.BooleanField(
                default=False,
                help_text='Admin-enforced secure mode for transcription (user cannot disable)'
            ),
        ),
        migrations.AddField(
            model_name='userprofile',
            name='secure_mode_summarization_enforced',
            field=models.BooleanField(
                default=False,
                help_text='Admin-enforced secure mode for summarization (user cannot disable)'
            ),
        ),
        migrations.AddField(
            model_name='userprofile',
            name='secure_mode_transcription_user',
            field=models.BooleanField(
                default=False,
                help_text='User-enabled secure mode for transcription'
            ),
        ),
        migrations.AddField(
            model_name='userprofile',
            name='secure_mode_summarization_user',
            field=models.BooleanField(
                default=False,
                help_text='User-enabled secure mode for summarization'
            ),
        ),
    ]

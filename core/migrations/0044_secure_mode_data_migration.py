from django.db import migrations


def migrate_secure_mode_forward(apps, schema_editor):
    SiteSettings = apps.get_model('core', 'SiteSettings')
    UserProfile = apps.get_model('core', 'UserProfile')

    for site in SiteSettings.objects.all():
        site.secure_mode_transcription = site.secure_mode_global
        site.secure_mode_summarization = site.secure_mode_global
        site.save()

    for profile in UserProfile.objects.all():
        profile.secure_mode_transcription_enforced = profile.secure_mode_enforced
        profile.secure_mode_summarization_enforced = profile.secure_mode_enforced
        profile.secure_mode_transcription_user = profile.secure_mode_user
        profile.secure_mode_summarization_user = profile.secure_mode_user
        profile.save()


def migrate_secure_mode_backward(apps, schema_editor):
    SiteSettings = apps.get_model('core', 'SiteSettings')
    UserProfile = apps.get_model('core', 'UserProfile')

    for site in SiteSettings.objects.filter(
        secure_mode_transcription=True, secure_mode_summarization=True
    ):
        site.secure_mode_global = True
        site.save()

    for profile in UserProfile.objects.filter(
        secure_mode_transcription_enforced=True,
        secure_mode_summarization_enforced=True
    ):
        profile.secure_mode_enforced = True
        profile.save()

    for profile in UserProfile.objects.filter(
        secure_mode_transcription_user=True,
        secure_mode_summarization_user=True
    ):
        profile.secure_mode_user = True
        profile.save()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0043_secure_mode_add_fields'),
    ]

    operations = [
        migrations.RunPython(
            migrate_secure_mode_forward,
            migrate_secure_mode_backward,
        ),
    ]

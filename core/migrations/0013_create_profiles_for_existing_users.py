from django.db import migrations


def create_profiles(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    UserProfile = apps.get_model('core', 'UserProfile')

    for user in User.objects.all():
        UserProfile.objects.get_or_create(user=user)


def remove_profiles(apps, schema_editor):
    UserProfile = apps.get_model('core', 'UserProfile')
    UserProfile.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0012_add_transcription_delete_after'),
    ]

    operations = [
        migrations.RunPython(create_profiles, remove_profiles),
    ]

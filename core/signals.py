import logging

from django.db.models.signals import post_save, post_delete, pre_delete
from django.dispatch import receiver
from django.contrib.auth.models import User

from .models import MediaFile

logger = logging.getLogger('inkscriptio')


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Auto-create UserProfile when a new User is created."""
    if created:
        from .models import UserProfile
        UserProfile.objects.get_or_create(user=instance)


@receiver(pre_delete, sender=User)
def log_user_deletion(sender, instance, **kwargs):
    """Log user deletion with count of files that will be cascade-deleted."""
    from accounts.models import AuditEvent

    file_count = MediaFile.objects.filter(owner=instance).count()
    AuditEvent.log(
        AuditEvent.EventType.USER_DELETED,
        username=instance.username,
        details={
            'user_id': instance.pk,
            'email': instance.email,
            'media_files_deleted': file_count,
        },
    )
    logger.info(
        f"User '{instance.username}' (id={instance.pk}) deleted — "
        f"{file_count} media file(s) will be cascade-deleted"
    )


@receiver(post_delete, sender=MediaFile)
def delete_mediafile_on_disk(sender, instance, **kwargs):
    """Delete physical file from disk when MediaFile DB record is deleted (including cascade from user deletion)."""
    if instance.file and instance.file.name:
        try:
            if instance.file.storage.exists(instance.file.name):
                instance.file.storage.delete(instance.file.name)
                logger.info(
                    f"Deleted physical file '{instance.file.name}' "
                    f"(MediaFile id={instance.pk}, owner_id={instance.owner_id})"
                )
        except Exception as e:
            logger.error(
                f"Failed to delete physical file for MediaFile {instance.pk} "
                f"('{instance.file.name}'): {e}"
            )

import logging

from django.db.models.signals import post_save, post_delete, pre_delete
from django.dispatch import receiver
from django.contrib.auth.models import User

from .models import MediaFile, SummaryTemplate, Automation, Tag, WebhookEndpoint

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


def _disable_broken_automations():
    """Disable enabled automations whose dependencies vanished."""
    from django.db.models import Q
    Automation.objects.filter(enabled=True).filter(
        Q(steps__action_type='create_summary', steps__summary_template__isnull=True)
        | Q(steps__action_type='send_webhook', steps__webhook_endpoint__isnull=True)
        | Q(trigger_type=Automation.Trigger.AUTOMATION_COMPLETED,
            trigger_automation__isnull=True)
    ).update(enabled=False)


@receiver(post_delete, sender=SummaryTemplate)
def disable_automations_on_template_delete(sender, instance, **kwargs):
    _disable_broken_automations()


@receiver(post_delete, sender=WebhookEndpoint)
def disable_automations_on_webhook_endpoint_delete(sender, instance, **kwargs):
    _disable_broken_automations()


@receiver(post_delete, sender=Automation)
def disable_automations_on_automation_delete(sender, instance, **kwargs):
    _disable_broken_automations()


@receiver(pre_delete, sender=Tag)
def disable_automations_on_tag_delete(sender, instance, **kwargs):
    """A tag condition must never shrink silently: disable automations that use the tag."""
    Automation.objects.filter(enabled=True, condition_tags=instance).update(enabled=False)



@receiver(post_save, sender=User)
def revoke_shares_of_deactivated_user(sender, instance, created, **kwargs):
    """What was shared with an account ends for good when the account is deactivated."""
    if created or instance.is_active:
        return
    from .sharing import revoke_received_shares
    revoke_received_shares(instance)

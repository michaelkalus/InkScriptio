import logging

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.models import User

logger = logging.getLogger('inkscriptio')


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Auto-create UserProfile when a new User is created."""
    if created:
        from .models import UserProfile
        UserProfile.objects.create(user=instance)

        # Send welcome email if notifications are enabled and user has email
        if instance.email:
            try:
                from .models import SiteSettings
                site_settings = SiteSettings.get()
                if site_settings.email_notifications_enabled:
                    from .notifications import send_notification_email
                    send_notification_email.delay('welcome', instance.id)
            except Exception as e:
                logger.warning(f"Could not queue welcome email for {instance.username}: {e}")

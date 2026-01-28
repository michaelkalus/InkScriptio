from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        """Run checks when the app starts."""
        # Avoid running during migrations or management commands
        import sys
        if 'runserver' in sys.argv or 'celery' in ' '.join(sys.argv):
            from .utils import log_whisper_status
            log_whisper_status()

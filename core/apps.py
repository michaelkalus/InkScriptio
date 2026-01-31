from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        """Run initialization when the app starts."""
        # Import signals to register them
        import core.signals  # noqa

        # Avoid running during migrations or management commands
        import sys
        if 'runserver' in sys.argv or 'celery' in ' '.join(sys.argv):
            from .utils import log_whisper_status
            log_whisper_status()

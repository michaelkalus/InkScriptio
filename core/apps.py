from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    verbose_name = _('Core')

    def ready(self):
        """Run initialization when the app starts."""
        # Import signals to register them
        import core.signals  # noqa

        # Field labels derived from field names become translatable (admin in Czech)
        from .field_labels import translate_auto_field_labels
        translate_auto_field_labels(['core', 'accounts'])

        # Avoid running during migrations or management commands
        import sys
        if 'runserver' in sys.argv or 'celery' in ' '.join(sys.argv):
            from .utils import log_whisper_status
            log_whisper_status()

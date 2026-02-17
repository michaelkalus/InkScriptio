import os
from celery import Celery
from celery.schedules import crontab

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')

app = Celery('inkscriptio')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

# Explicitly import tasks from non-standard modules (not tasks.py)
app.autodiscover_tasks(['core'], related_name='notifications')

# Celery Beat schedule for periodic tasks
app.conf.beat_schedule = {
    'cleanup-expired-files': {
        'task': 'core.tasks.cleanup_expired_files',
        'schedule': crontab(hour=3, minute=0),  # Daily at 3:00 AM
    },
}

# Task routing is defined in settings.py (CELERY_TASK_ROUTES)
# loaded via config_from_object() above

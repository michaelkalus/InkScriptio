import os
from celery import Celery
from celery.schedules import crontab
from celery.signals import worker_ready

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
    'cleanup-orphaned-transcriptions': {
        'task': 'core.tasks.cleanup_orphaned_transcriptions',
        'schedule': 600,  # Every 10 minutes
    },
    'cleanup-audit-logs': {
        'task': 'core.tasks.cleanup_audit_logs',
        'schedule': crontab(hour=3, minute=30),  # Daily, after file cleanup
    },
    'cleanup-expired-notes': {
        'task': 'core.tasks.cleanup_expired_notes',
        'schedule': crontab(minute=0),  # hourly
    },
    'reconcile-automation-runs': {
        'task': 'core.tasks.reconcile_automation_runs',
        'schedule': crontab(minute='*/15'),
    },
}

# Task routing is defined in settings.py (CELERY_TASK_ROUTES)
# loaded via config_from_object() above


def worker_queue_names(sender):
    """Names of the queues the starting worker consumes, or None when unknown.

    The worker_ready sender is the worker Consumer (celery.apps.worker
    on_consumer_ready). The signal fires from the event loop after the Tasks
    bootstep created sender.task_consumer and started consuming, so its kombu
    queues are the ones given with -Q (the same list `celery inspect
    active_queues` reports).
    """
    try:
        names = [queue.name for queue in sender.task_consumer.queues]
    except Exception:
        return None
    return names or None


@worker_ready.connect
def on_worker_ready(sender, **kwargs):
    """On worker startup, schedule orphan cleanup after a short delay.

    The delay gives other workers time to register their active tasks
    before we inspect - avoids false positives during simultaneous restarts.
    The worker's queue names let the summary cleanup fail only summaries that
    ran on this worker; the ready time lets it spare summaries this worker
    claimed during the countdown.
    """
    from django.utils import timezone

    from core.tasks import cleanup_orphaned_transcriptions
    cleanup_orphaned_transcriptions.apply_async(
        kwargs={
            'on_startup': True,
            'worker_queues': worker_queue_names(sender),
            'worker_ready_at': timezone.now().isoformat(),
        },
        countdown=15)

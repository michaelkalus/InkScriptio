"""Shared permission checks and dispatch for AI summaries.

Used by the manual summary view and by automations. The policy check is
authorization only (no network); the availability check probes the provider
and the Celery worker. The Celery task re-runs the policy check right before
any text is sent to a provider.
"""
from django.db import transaction
from django.utils.translation import gettext as _

from .access import get_access
from .models import AIToolResult, SiteSettings, Transcription
from .ollama_utils import check_ollama_available
from .tasks import generate_summary_task
from .utils import check_celery_worker_available


class SummaryNotAllowed(Exception):
    """Raised when a summary must not be started. Carries a code and an HTTP status."""

    def __init__(self, message, code, http_status):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def summary_queue_for(provider):
    """Cloud summarization is a fast HTTP call: keep it off the summary_queue."""
    return 'celery' if provider == 'anthropic' else 'summary_queue'


def check_summary_policy(user, transcription, template, provider, site_settings=None):
    """Authorization checks only, no network probes. Raises SummaryNotAllowed."""
    if user is None or not user.is_active:
        raise SummaryNotAllowed(_("User account is not active"), 'user_inactive', 403)

    if not get_access(user, transcription).allows('generate_summary'):
        raise SummaryNotAllowed(
            _("You don't have access to this transcription"), 'no_transcription_access', 403)

    if transcription.status != Transcription.Status.COMPLETED:
        raise SummaryNotAllowed(_("Transcription must be completed first"), 'not_completed', 400)

    if not template.is_global and template.owner_id != user.id:
        raise SummaryNotAllowed(
            _("You don't have access to this template"), 'no_template_access', 403)

    if provider != 'ollama' and user.profile.is_summarization_secure:
        raise SummaryNotAllowed(
            _("Cloud providers are disabled in secure mode"), 'secure_mode', 403)

    if provider == 'anthropic':
        site_settings = site_settings or SiteSettings.get()
        if not site_settings.cloud_summarization_enabled:
            raise SummaryNotAllowed(
                _("Cloud summarization is not enabled"), 'cloud_disabled', 403)
        if not site_settings.effective_anthropic_api_key:
            raise SummaryNotAllowed(
                _("Anthropic API key is not configured"), 'no_api_key', 503)


def check_summary_availability(provider, site_settings=None):
    """Probe the provider and the worker. Raises SummaryNotAllowed."""
    site_settings = site_settings or SiteSettings.get()

    if provider == 'ollama' and not check_ollama_available(site_settings.ollama_base_url):
        raise SummaryNotAllowed(
            _("Ollama server is not running. Start it with: ollama serve"),
            'ollama_unavailable', 503)

    if not check_celery_worker_available(summary_queue_for(provider)):
        raise SummaryNotAllowed(
            _("Background worker is not running. Start Celery to generate summaries."),
            'no_worker', 503)


def check_summary_allowed(user, transcription, template, provider, site_settings=None):
    """Policy first, then availability."""
    site_settings = site_settings or SiteSettings.get()
    check_summary_policy(user, transcription, template, provider, site_settings)
    check_summary_availability(provider, site_settings)


def start_summary(user, transcription, template, provider, *, automation_run=None):
    """Check, create the queued AIToolResult and dispatch the task after commit.

    Does not write audit events; callers do.
    """
    check_summary_allowed(user, transcription, template, provider)

    result = AIToolResult.objects.create(
        transcription=transcription,
        tool_type=AIToolResult.ToolType.SUMMARY,
        template=template,
        llm_provider=provider,
        result={"status": "queued"},
        automation_run=automation_run,
    )

    queue = summary_queue_for(provider)
    task_kwargs = {
        'transcription_id': str(transcription.id),
        'template_id': str(template.id),
        'provider': provider,
        'result_id': str(result.id),
    }
    if automation_run is not None:
        # Only when set: a worker from before automations rejects the unknown kwarg.
        task_kwargs['automation_run_id'] = str(automation_run.id)
    transaction.on_commit(lambda: generate_summary_task.apply_async(kwargs=task_kwargs, queue=queue))
    return result

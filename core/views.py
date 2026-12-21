import copy
import magic
import logging
import uuid
import os
import re
import subprocess
from functools import wraps
import tempfile
from pathlib import Path
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, JsonResponse, FileResponse, StreamingHttpResponse, Http404, HttpResponseForbidden
from django.views.decorators.http import require_POST
from django.views.decorators.debug import sensitive_variables
from django.db import transaction
from django.utils.http import urlencode
from django.db.models import Count, Q
from django.core.paginator import Paginator
from django.core.exceptions import ValidationError
from django.urls import reverse
import json
from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.conf import settings
from django_ratelimit.decorators import ratelimit
from django_ratelimit.exceptions import Ratelimited

from django.core.files.base import ContentFile

from .models import MediaFile, Transcription, TranscriptionRevision, SiteSettings, SummaryTemplate, AIToolResult, Tag, UserProfile, AutomationStep
from . import revisions, sharing
from .summaries import is_usable_summary, _UNFINISHED_SUMMARY_STATUSES  # noqa: F401 (re-exported)
from .access import get_transcription_or_404, require, still_allowed
from .summary_service import SummaryNotAllowed, start_summary
from .settings_nav import settings_context
from .forms import ApiKeyCreateForm, GeneralSettingsForm, PrivacySettingsForm, TranscriptionSettingsForm, UploadForm
from . import languages as transcription_languages
from .streaming.live_models import loaded_model_name
from .transcription_policy import Method, MethodNotAllowed, check_method, is_local_model_enabled, resolve_method
from .utils import check_whisper_configuration, download_file_from_url, log_security_event, attach_tags_from_string
from django.utils import timezone
from django.utils.html import escape
from django.utils import translation
from django.utils.translation import get_language, gettext as _
from accounts.models import AuditEvent, ApiKey

logger = logging.getLogger(__name__)


def get_queue_stats():
    """Get queue statistics for local, cloud, and summary queues."""
    from core.models import Transcription, AIToolResult, SiteSettings
    from django.utils import timezone
    from datetime import timedelta

    stats = {}

    for strategy, label in [('local_secure', 'local'), ('cloud_fast', 'cloud')]:
        pending = Transcription.objects.visible().filter(
            status=Transcription.Status.PENDING,
            processing_strategy=strategy
        ).count()

        processing = Transcription.objects.visible().filter(
            status=Transcription.Status.PROCESSING,
            processing_strategy=strategy
        ).count()

        pending_qs = Transcription.objects.visible().filter(
            status=Transcription.Status.PENDING,
            processing_strategy=strategy
        ).order_by('created_at')

        total_wait = sum(
            t.get_estimated_seconds() or 300  # Default 5 min if unknown
            for t in pending_qs
        )

        stats[label] = {
            'count': pending + processing,
            'processing': processing,
            'queued': pending,
            'estimated_seconds': total_wait,
            'estimated_minutes': total_wait // 60
        }

    # Summary queue: count AIToolResults with queued/processing status (last hour)
    site_settings = SiteSettings.get()
    stats['summary'] = {
        'count': 0,
        'processing': 0,
        'queued': 0,
        'ollama_configured': bool(site_settings.ollama_base_url),
    }
    if stats['summary']['ollama_configured']:
        recent = AIToolResult.objects.filter(
            llm_provider='ollama',
            created_at__gte=timezone.now() - timedelta(hours=1)
        )
        for r in recent:
            status = r.result.get('status')
            if status == 'processing':
                stats['summary']['processing'] += 1
            elif status == 'queued':
                stats['summary']['queued'] += 1
        stats['summary']['count'] = stats['summary']['processing'] + stats['summary']['queued']

    return stats


# Statuses in which a transcription is still working (UI keeps polling)
ACTIVE_TRANSCRIPTION_STATUSES = ('pending', 'downloading', 'processing')


def _status_poll_key(group, request):
    """Rate limit status polling per user AND transcription.

    Keyed only by user, several open detail tabs (each polling every 2s) shared
    one budget; once it ran out the endpoint answered 403, htmx dropped the
    response and the badge stopped moving.
    """
    pk = request.resolver_match.kwargs.get('pk') if request.resolver_match else ''
    return f"{request.user.pk}:{pk}"


def ratelimit_error_view(request, exception):
    """Custom error view for rate limited requests."""
    if request.headers.get('HX-Request'):
        return render(request, 'core/partials/upload_error.html', {
            'error_message': _('Too many requests. Please wait a moment and try again.'),
        }, status=429)
    messages.error(request, _('Too many requests. Please wait a moment and try again.'))
    return redirect('core:dashboard')


def _dashboard_processing_context(user):
    """Active transcriptions and summaries for the dashboard 'In progress' section."""
    from core.models import AIToolResult
    from django.utils import timezone
    from datetime import timedelta

    processing = list(Transcription.objects.visible().owned_by(user).filter(
        status__in=['pending', 'processing', 'downloading']
    ).select_related('media_file').order_by('created_at'))

    # Only Ollama: cloud summaries run in the celery queue and rarely wait.
    active_summaries = [
        r for r in AIToolResult.objects.filter(
            transcription__owner=user,
            llm_provider='ollama',
            created_at__gte=timezone.now() - timedelta(hours=1)
        ).select_related('transcription', 'transcription__media_file', 'template')
        if r.result.get('status') in ('queued', 'processing')
    ]
    running = (sum(1 for t in processing if t.status != 'pending')
               + sum(1 for r in active_summaries if r.result.get('status') == 'processing'))
    waiting = len(processing) + len(active_summaries) - running
    return {
        'processing': processing,
        'active_summaries': active_summaries,
        'job_counts': {'running': running, 'waiting': waiting},
        'queue_stats': get_queue_stats(),
    }


def _speaker_count(segments):
    """Number of distinct speakers in a segments list (0 when not diarized)."""
    return len({seg.get('speaker') for seg in (segments or []) if isinstance(seg, dict) and seg.get('speaker')})


def _summary_prefetch():
    """Prefetch of summaries for transcription rows (see _prepare_rows)."""
    from django.db.models import Prefetch
    from core.models import AIToolResult
    return Prefetch('ai_results',
                    queryset=AIToolResult.objects.filter(tool_type=AIToolResult.ToolType.SUMMARY),
                    to_attr='summary_results')


# ?shared= on the list of own transcriptions: which kind of share to look for
SHARED_FILTERS = {'any': None, 'person': 'user', 'group': 'group', 'link': 'org'}


def _share_notes(transcriptions, user):
    """{transcription id: "2 people, 1 group, link for the organization"} for the
    owner's rows that are shared right now (empty where sharing is not available)."""
    from django.utils.translation import ngettext
    from .models import Share
    if not sharing.can_share(user):
        return {}
    counts = {}
    for transcription_id, scope in Share.objects.current().filter(
            transcription__in=[t.pk for t in transcriptions],
            transcription__owner=user).values_list('transcription_id', 'scope'):
        per_scope = counts.setdefault(transcription_id, {})
        per_scope[scope] = per_scope.get(scope, 0) + 1
    notes = {}
    for transcription_id, per_scope in counts.items():
        parts = []
        people, groups = per_scope.get('user', 0), per_scope.get('group', 0)
        if people:
            parts.append(ngettext('%(count)d person', '%(count)d people', people) % {'count': people})
        if groups:
            parts.append(ngettext('%(count)d group', '%(count)d groups', groups) % {'count': groups})
        if per_scope.get('org'):
            parts.append(_('link for the organization'))
        notes[transcription_id] = ', '.join(parts)
    return notes


def _prepare_rows(transcriptions, user=None):
    """Set speaker_count, has_summary and shared_with on rows of
    partials/transcription_table.html (shared_with only for the owner `user`)."""
    notes = _share_notes(transcriptions, user) if user is not None else {}
    for t in transcriptions:
        t.speaker_count = _speaker_count(t.segments)
        t.has_summary = any(is_usable_summary(r) for r in t.summary_results)
        t.shared_with = notes.get(t.pk, '')


@login_required
def dashboard(request):
    """Dashboard: new transcription first, then work in progress and recent transcriptions."""
    from django.db.models import Prefetch, Sum
    from core.models import AIToolResult, TranscriptionLog
    from .upload_defaults import resolve_quick_upload_defaults

    recent = list(Transcription.objects.visible().owned_by(request.user).filter(
        status__in=['completed', 'failed', 'cancelled']
    ).select_related('media_file').prefetch_related(
        'tags', _summary_prefetch(),
    ).order_by('-completed_at')[:8])
    _prepare_rows(recent, request.user)

    # This month's usage (from TranscriptionLog - survives transcription deletion)
    month_start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_logs = TranscriptionLog.objects.filter(
        user=request.user, status='completed', created_at__gte=month_start)
    month_duration = month_logs.aggregate(total=Sum('audio_duration_seconds'))['total'] or 0
    stats = {
        'month_count': month_logs.count(),
        'month_duration_minutes': int(month_duration) // 60,
    }

    storage_stats = (MediaFile.objects.filter(owner=request.user)
                      .exclude(transcriptions__is_ephemeral=True)
                      .aggregate(
                          file_count=Count('id'),
                          total_size=Sum('file_size')
                      ))

    context = {
        'recent': recent,
        'stats': stats,
        'storage_stats': storage_stats,
        'quick_upload': resolve_quick_upload_defaults(request.user),
        'quick_upload_i18n': {
            'uploading': _('Uploading file...'),
            'downloading': _('Downloading file...'),
            'processing': _('Processing on server...'),
            'failed': _('Upload failed. Please check file size and your connection.'),
        },
    }
    context.update(_dashboard_processing_context(request.user))
    return render(request, 'core/dashboard.html', context)


@login_required
def dashboard_processing(request):
    """HTMX poll for the dashboard 'In progress' section.

    When the section had work (?had=1) and is now empty, the whole page is
    refreshed once so the recent list and queue line show the finished items.
    """
    context = _dashboard_processing_context(request.user)
    if request.GET.get('had') and not context['processing'] and not context['active_summaries']:
        response = HttpResponse()
        response['HX-Refresh'] = 'true'
        return response
    return render(request, 'core/partials/dashboard_processing.html', context)


def _transcription_language_error(model, language, site_settings):
    """Return an error message when the language cannot be used, else None."""
    if not transcription_languages.is_enabled(language, site_settings):
        return _('Language %(language)s is not available') % {'language': language}
    if not transcription_languages.model_supports(model, language):
        return _('The selected model does not support %(language)s. Choose another model or language.') % {
            'language': transcription_languages.label(language),
        }
    return None


def _several_files_error():
    return _('Send one file per request. Uploading several files at once needs JavaScript in the browser.')


UPLOAD_KEY_TTL = 3600
# A crashed request must not block retries of its file for the whole hour
UPLOAD_KEY_PENDING_TTL = 300
UPLOAD_KEY_MAX_LENGTH = 64


def _is_batch_upload(request):
    """True for a request sent by the browser upload queue (static/js/upload_queue.js)."""
    return request.headers.get('X-Upload-Batch') == '1'


def _batch_upload_error(message, code='invalid', status=400):
    """JSON error for the upload queue. `code` tells the queue whether a retry makes sense."""
    return JsonResponse({'ok': False, 'code': code, 'error': str(message)}, status=status)


def _upload_cache_key(request):
    """Cache key for the retry key of a queued upload, or None when there is none."""
    key = request.headers.get('X-Upload-Key', '')
    if request.method != 'POST' or not _is_batch_upload(request) or not request.user.is_authenticated:
        return None
    if not key or len(key) > UPLOAD_KEY_MAX_LENGTH:
        return None
    return f'upload-key:{request.user.pk}:{key}'


def idempotent_batch_upload(view):
    """Answer a repeated queued upload (same X-Upload-Key) without storing the file twice.

    The queue retries a file whose answer got lost; the first attempt may have been
    stored already. Best effort: the key lives in the default cache for an hour.
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        cache_key = _upload_cache_key(request)
        if cache_key is None:
            return view(request, *args, **kwargs)
        if not cache.add(cache_key, 'pending', UPLOAD_KEY_PENDING_TTL):
            stored = cache.get(cache_key)
            if isinstance(stored, dict):
                return JsonResponse(stored)
            return _batch_upload_error(
                _('This file is still being processed. Try again in a moment.'), 'in_progress', 409)
        try:
            response = view(request, *args, **kwargs)
        except Exception:
            cache.delete(cache_key)
            raise
        if response.status_code == 200 and isinstance(response, JsonResponse):
            cache.set(cache_key, json.loads(response.content), UPLOAD_KEY_TTL)
        else:
            cache.delete(cache_key)
        return response
    return wrapper


def render_upload_error(request, error_message, form=None, whisper_status=None, error_code='invalid', **extra_context):
    """
    Render upload error, handling HTMX requests properly.
    For queued uploads, returns JSON for the upload queue.
    For HTMX requests, returns just the error partial.
    For regular requests, renders the full page with error message.
    """
    if _is_batch_upload(request):
        return _batch_upload_error(error_message, error_code)

    if request.headers.get('HX-Request'):
        # For HTMX: return just the error partial
        return render(request, 'core/partials/upload_error.html', {
            'error_message': error_message,
        })

    # For regular requests: add message and render full page
    messages.error(request, error_message)
    context = {
        'form': form,
        'whisper_status': whisper_status,
        'site_settings': SiteSettings.get(),
    }
    context.update(extra_context)
    return render(request, 'core/upload.html', context)


@ratelimit(key='user', rate=getattr(settings, 'RATELIMIT_UPLOAD_RATE', '30/h'), method='POST', block=True)
@login_required
@idempotent_batch_upload
def upload(request):
    """Handle file upload or URL download."""
    # Check Whisper configuration
    whisper_status = check_whisper_configuration()

    if request.method == 'POST':
        form = UploadForm(request.POST, request.FILES, user=request.user)
        if len(request.FILES.getlist('file')) > 1:
            # Without the browser queue only the last file would be stored, silently
            return render_upload_error(request, _several_files_error(), form, whisper_status)
        if form.is_valid():
            language = form.cleaned_data['language']
            whisper_model = form.cleaned_data['whisper_model']
            uploaded_file = form.cleaned_data.get('file')
            url = form.cleaned_data.get('url')

            # Enforce the admin's model allowlist server-side (the UI only hides options).
            # The language was checked by the form.
            strategy = form.cleaned_data['processing_strategy']
            try:
                check_method(request.user, whisper_model, strategy)
            except MethodNotAllowed as exc:
                if exc.reason == 'model_missing':
                    script = ('download_parakeet_ultra_models.py' if whisper_model == 'parakeet-ultra'
                              else f'download_models.py {whisper_model}')
                    error_msg = (
                        f'Model "{whisper_model}" is not available. '
                        f'Available models: {", ".join(whisper_status["available_models"]) or "none"}. '
                        f'Run: python scripts/{script}'
                    )
                else:
                    error_msg = _('Model %(model)s is not available for the selected processing strategy.') % {
                        'model': whisper_model,
                    }
                return render_upload_error(request, error_msg, form, whisper_status)

            # Handle URL download — async via Celery
            if url:
                microsoft_token = request.session.get('microsoft_access_token')

                # Create placeholder MediaFile (no file yet)
                media_file = MediaFile.objects.create(
                    owner=request.user,
                    original_filename=url[:255],
                    mime_type='',
                    file_size=0,
                    source=MediaFile.Source.URL,
                    download_url=url,
                    is_downloading=True,
                )

            # Handle file upload
            else:
                # Validate file content using shared validation function
                from .utils import validate_content_is_media
                file_content = uploaded_file.read(4096)
                uploaded_file.seek(0)

                validation = validate_content_is_media(file_content)
                if not validation['valid']:
                    log_security_event(
                        'UPLOAD_BLOCKED',
                        f"Invalid file type upload attempt: {validation.get('mime_type', 'unknown')}",
                        request,
                        level='WARNING',
                        extra={'filename': uploaded_file.name}
                    )
                    return render_upload_error(request, validation['error'], form, whisper_status, error_code='invalid_file')

                mime_type = validation['mime_type']

                # Create MediaFile
                media_file = MediaFile.objects.create(
                    owner=request.user,
                    file=uploaded_file,
                    original_filename=uploaded_file.name,
                    mime_type=mime_type,
                    file_size=uploaded_file.size,
                )

            logger.info(f"[InkScriptio] VIEW: Final strategy={strategy!r}, model={whisper_model!r}")

            # Create Transcription
            transcription = Transcription.objects.create(
                media_file=media_file,
                owner=request.user,
                language=language,
                whisper_model=whisper_model,
                processing_strategy=strategy,
                status=Transcription.Status.DOWNLOADING if url else Transcription.Status.PENDING,
                delete_file_after_transcription=form.cleaned_data.get('delete_after_transcription', False),
                notify_on_completion=form.cleaned_data.get('notify_on_completion', False),
            )
            logger.info(f"[InkScriptio] VIEW: Created transcription {transcription.id} with strategy={transcription.processing_strategy!r}")

            # Add tags if provided
            attach_tags_from_string(transcription, request.user, request.POST.get('tags', ''))

            # Trigger Celery task
            try:
                if url:
                    from .tasks import download_url_task
                    download_url_task.delay(
                        str(media_file.id),
                        str(transcription.id),
                        microsoft_token=microsoft_token,
                    )
                else:
                    from .tasks import transcribe_audio
                    task = transcribe_audio.delay(str(transcription.id))
                    transcription.celery_task_id = task.id
                    transcription.save(update_fields=['celery_task_id'])
            except Exception:
                # The job never reached the queue (broker down...). Leave nothing behind:
                # a retry would otherwise add a second, orphaned transcription.
                logger.exception("Could not queue transcription %s", transcription.id)
                transcription.delete()
                if media_file.file:
                    media_file.file.delete(save=False)
                media_file.delete()
                error_msg = _('The transcription could not be queued. Try again in a moment.')
                if _is_batch_upload(request):
                    return _batch_upload_error(error_msg, 'unavailable', 503)
                return render_upload_error(request, error_msg, form, whisper_status)

            if not _is_batch_upload(request):
                source = _('downloaded from URL') if url else _('uploaded')
                messages.success(request, _('File %(source)s! Transcription started.') % {'source': source})

            # Log successful upload
            logger.info(
                f"Transcription started: {media_file.original_filename} "
                f"(user={request.user}, model={whisper_model}, strategy={strategy})"
            )

            # Audit log
            AuditEvent.log(
                AuditEvent.EventType.UPLOAD_URL if url else AuditEvent.EventType.UPLOAD_FILE,
                request=request,
                details={
                    'filename': media_file.original_filename,
                    'file_size': media_file.file_size,
                    'mime_type': media_file.mime_type,
                    'whisper_model': whisper_model,
                    'strategy': strategy,
                    'transcription_id': str(transcription.id),
                }
            )

            if _is_batch_upload(request):
                return JsonResponse({
                    'ok': True,
                    'id': str(transcription.id),
                    'filename': media_file.original_filename,
                    'detail_url': reverse('core:transcription_detail', kwargs={'pk': transcription.id}),
                })

            # If it's an HTMX request, we need to send HX-Redirect header
            if request.headers.get('HX-Request'):
                response = HttpResponse()
                response['HX-Redirect'] = reverse('core:transcription_detail', kwargs={'pk': transcription.id})
                return response

            return redirect('core:transcription_detail', pk=transcription.id)
        else:
            # Form is invalid (e.g., missing file and URL)
            logger.warning(f"[InkScriptio] VIEW: Upload form invalid. Errors: {form.errors.as_json()}")
            
            if form.non_field_errors():
                error_msg = form.non_field_errors()[0]
            else:
                # Construct detailed error message from field errors
                field_errors = []
                for field, errors in form.errors.items():
                    field_label = form.fields[field].label or field
                    field_errors.append(f"{field_label}: {', '.join(errors)}")
                error_msg = f"Invalid form submission. {'; '.join(field_errors)}"
                
            return render_upload_error(request, error_msg, form, whisper_status)
    else:
        form = UploadForm(user=request.user)

    site_settings = SiteSettings.get()
    user_profile = request.user.profile
    return render(request, 'core/upload.html', {
        'form': form,
        'whisper_status': whisper_status,
        'site_settings': site_settings,
        'user_profile': user_profile,
        'queue_stats': get_queue_stats(),
    })


@login_required
def transcription_list(request):
    """List all transcriptions for the current user with pagination."""
    transcriptions = Transcription.objects.visible().owned_by(
        request.user
    ).select_related('media_file').prefetch_related('tags', _summary_prefetch())

    # Filter by status
    status = request.GET.get('status')
    status_filter = status if status in ['pending', 'processing', 'completed', 'failed', 'cancelled'] else ''
    if status_filter:
        transcriptions = transcriptions.filter(status=status_filter)

    # Filter by tag
    tag_filter = request.GET.get('tag')
    if tag_filter:
        transcriptions = transcriptions.filter(tags__name=tag_filter).distinct()

    # Filter by sharing: what the user shares with somebody right now
    can_share = sharing.can_share(request.user)
    shared = request.GET.get('shared')
    if not can_share or shared not in SHARED_FILTERS:
        shared = ''  # an unknown value, or sharing is off: not a filter at all
    if shared:
        from .models import Share
        current = Share.objects.current()
        if SHARED_FILTERS[shared]:
            current = current.filter(scope=SHARED_FILTERS[shared])
        transcriptions = transcriptions.filter(pk__in=current.values('transcription_id'))

    # Search by filename or transcription text
    search = request.GET.get('search')
    if search:
        transcriptions = transcriptions.filter(
            Q(media_file__original_filename__icontains=search) |
            Q(text__icontains=search)
        )

    # Sort
    sort = request.GET.get('sort', '-created_at')
    if sort in ['created_at', '-created_at']:
        transcriptions = transcriptions.order_by(sort)

    # Pagination (20 items per page)
    paginator = Paginator(transcriptions, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Rows still working keep the list polling (see transcription_list_items.html)
    has_active = any(t.status in ACTIVE_TRANSCRIPTION_STATUSES for t in page_obj)
    _prepare_rows(page_obj, request.user)

    # HTMX poll from the list itself: re-render only the rows
    if (request.headers.get('HX-Request') == 'true'
            and request.headers.get('HX-Target') == 'transcription-list-items'):
        return render(request, 'core/partials/transcription_list_items.html', {
            'transcriptions': page_obj,
            'has_active': has_active,
        })

    # User's tags for filter dropdown
    user_tags = Tag.objects.filter(owner=request.user).values_list('name', flat=True)

    return render(request, 'core/transcription_list.html', {
        'transcriptions': page_obj,
        'page_obj': page_obj,
        'total_count': paginator.count,
        'user_tags': user_tags,
        'has_active': has_active,
        'show_scope_tabs': can_share,
        'shared_filter': shared,
        'is_filtered': bool(search or status_filter or tag_filter or shared),
        # For the page links: every value encoded, so a "#" or "&" in a search
        # cannot cut the rest of the address off
        'filter_query': urlencode({key: value for key, value in (
            ('search', search), ('status', status_filter), ('sort', request.GET.get('sort')),
            ('tag', tag_filter), ('shared', shared)) if value}),
    })


# Speaker colours: name text + marker. Distinct hues (not only shades of ink) so
# four or more speakers stay apart; the name is always written out as well.
SPEAKER_PALETTE = (
    ('text-ink-700', 'bg-ink-600'),
    ('text-teal-800', 'bg-teal-600'),
    ('text-amber-800', 'bg-amber-500'),
    ('text-rose-800', 'bg-rose-500'),
    ('text-violet-800', 'bg-violet-500'),
    ('text-lime-800', 'bg-lime-600'),
)


def _speaker_styles(segments):
    """Map speaker name -> palette entry, by order of first appearance in the whole transcript."""
    styles = {}
    for seg in segments or []:
        name = seg.get('speaker')
        if name and name not in styles:
            styles[name] = SPEAKER_PALETTE[len(styles) % len(SPEAKER_PALETTE)]
    return styles


def _segment_groups(display_segments, styles):
    """Group consecutive segments of one speaker for display.

    A group also breaks where the original indexes jump (the ?flagged=1 filter),
    so a heading never spans hidden text. Segments keep their original index:
    the flag toggle and speaker edits address rows by it.
    """
    groups = []
    previous_index = None
    for index, segment in display_segments:
        speaker = segment.get('speaker') or ''
        contiguous = previous_index is not None and index == previous_index + 1
        if groups and contiguous and groups[-1]['speaker'] == speaker:
            groups[-1]['segments'].append((index, segment))
        else:
            text_class, dot_class = styles.get(speaker, ('text-stone-700', 'bg-stone-400'))
            groups.append({
                'speaker': speaker,
                'text_class': text_class,
                'dot_class': dot_class,
                'segments': [(index, segment)],
            })
        previous_index = index
    return groups


def _detail_i18n():
    """Translated strings for static/js/transcription_detail.js (detail and edit page)."""
    return {
        'titleUpdated': _('Title updated'),
        'conflictChanged': _('%s changed this sentence in the meantime. It now reads:'),
        'conflictUseCurrent': _('Keep the current text'),
        'conflictKeepMine': _('Save my version'),
        'conflictReload': _('Somebody else changed this transcription in the meantime. Reload the page.'),
        'confirmCancel': _('Are you sure you want to cancel this transcription?'),
        'confirmDeleteMediaSiblings': _('Warning: There are other transcriptions from this file. Deleting the media file will affect playback for all of them.'),
        'confirmDeleteMediaContinue': _('Continue?'),
        'confirmDeleteMedia': _('Delete the media file? The transcription will be preserved.'),
        'copiedToClipboard': _('Copied to clipboard!'),
        'failedRenameSpeaker': _('Failed to rename speaker. Please try again.'),
        'renameSpeakerAllSegments': _('Rename Speaker (All Segments)'),
        'editSpeaker': _('Edit Speaker'),
        'assignSpeaker': _('Assign Speaker'),
        'speakerName': _('Speaker name'),
        'speakerPlaceholder': _('e.g., Michael, Host, Guest 1'),
        'justThisSegment': _('Just this segment'),
        'allSegmentsOf': _('All segments of'),
        'applyTo': _('Apply to'),
        'cancel': _('Cancel'),
        'save': _('Save'),
        'removeSpeakerLabel': _('Remove speaker label from this segment?'),
        'summaryCopied': _('Summary copied to clipboard!'),
        'confirmDeleteSummary': _('Delete this summary? This cannot be undone.'),
        'generating': _('Generating...'),
        'generate': _('Generate'),
        'ollamaUnavailable': _('Ollama server is not running. Start it with: ollama serve'),
        'summaryNetworkError': _('Failed to generate summary. Network error \u2014 please try again.'),
        'summaryTimeout': _('Summary generation timed out. Check back later.'),
        'done': _('Done!'),
        'summaryFailedPrefix': _('Summary generation failed:'),
        'unknownError': _('Unknown error'),
        'play': _('Play'),
        'pause': _('Pause'),
        'noMatches': _('No matches'),
        'saveFailed': _('Could not save. Please try again.'),
        'segmentSaved': _('Saved'),
        'editHint': _('Ctrl+Enter saves, Esc cancels'),
        'editSentence': _('Edit sentence'),
    }


@login_required
def transcription_detail(request, pk):
    """Show transcription detail."""
    transcription = get_transcription_or_404(request.user, pk, 'view', queryset=Transcription.objects.select_related('media_file'))

    # Summary-related context
    global_templates = SummaryTemplate.objects.filter(is_global=True)
    user_templates = SummaryTemplate.objects.filter(owner=request.user)
    summaries = []
    if transcription.access.allows('view_summary'):
        summaries = list(transcription.ai_results.filter(
            tool_type=AIToolResult.ToolType.SUMMARY
        ).select_related('template', 'automation_run__automation').order_by('-created_at'))

    if not transcription.access.is_owner:
        # A recipient gets finished summaries only: no queue, no failures
        summaries = [s for s in summaries if is_usable_summary(s)]

    # Detect if any summary is currently being generated
    processing_summary = next(
        (s for s in summaries if s.result.get('status') in ('processing', 'queued')),
        None
    )

    # Flagged filter
    flagged_only = request.GET.get('flagged') == '1'
    all_segments = list(enumerate(transcription.segments or []))
    if flagged_only:
        display_segments = [(i, s) for i, s in all_segments if s.get('flagged')]
    else:
        display_segments = all_segments
    has_flagged = any(s.get('flagged') for s in (transcription.segments or []))

    speaker_styles = _speaker_styles(transcription.segments)
    segment_groups = _segment_groups(display_segments, speaker_styles)
    speakers = [
        {'name': sp['name'], 'count': sp['count'],
         'dot_class': speaker_styles.get(sp['name'], ('', 'bg-stone-400'))[1]}
        for sp in transcription.get_unique_speakers()
    ]
    usable_summaries = [s for s in summaries if is_usable_summary(s)]

    # Flagged segments data for waveform markers (Task 4)
    flagged_segments_data = [
        {'start': s.get('start', 0.0), 'text': s.get('text', '')[:60]}
        for s in (transcription.segments or [])
        if s.get('flagged')
    ]

    site_settings = SiteSettings.get()
    cloud_summarization_available = (
        site_settings.cloud_summarization_enabled
        and bool(site_settings.effective_anthropic_api_key)
        and not request.user.profile.is_summarization_secure
    )

    # Summary queue counts (all users) for queue info in summary tab
    summary_queue_processing = 0
    summary_queue_waiting = 0
    if bool(site_settings.ollama_base_url):
        from django.utils import timezone
        from datetime import timedelta
        recent = AIToolResult.objects.filter(
            llm_provider='ollama',
            created_at__gte=timezone.now() - timedelta(hours=1)
        )
        for r in recent:
            status = r.result.get('status')
            if status == 'processing':
                summary_queue_processing += 1
            elif status == 'queued':
                summary_queue_waiting += 1

    ai_disclosure = {
        'transcription': site_settings.get_ai_disclosure('transcription'),
        'summary': site_settings.get_ai_disclosure('summary'),
    }
    access = transcription.access
    sharing.log_access(AuditEvent.EventType.SHARED_OPEN, request, transcription)
    # A recipient gets the recording only when the share includes it, and other
    # transcriptions of the same file are the owner's business.
    media = transcription.media_file if access.is_owner else (
        _own_media(transcription) if access.allows('play_audio') else None)
    has_siblings = (access.is_owner and bool(transcription.media_file)
                    and transcription.get_sibling_transcriptions().exists())
    media_url = _media_url(transcription)
    # Everything static/js/transcription_detail.js needs, as one JSON blob.
    detail_config = {
        'urls': {
            'save': reverse('core:transcription_save', args=[transcription.pk]),
            'renameSpeaker': reverse('core:transcription_rename_speaker', args=[transcription.pk]),
            'summaries': reverse('core:get_summaries', args=[transcription.pk]),
            'generateSummary': reverse('core:generate_summary', args=[transcription.pk]),
            'tagAutocomplete': reverse('core:tag_autocomplete'),
            'addTag': reverse('core:transcription_add_tag', args=[transcription.pk]),
            'media': media_url,
        },
        'revision': transcription.revision,
        'fallbackTitle': transcription.display_filename,
        'hasSiblings': has_siblings,
        'processingSummaryId': str(processing_summary.id) if processing_summary else None,
        'processingSummaryLarge': bool(processing_summary and processing_summary.result.get('is_large_model')),
        'flagged': flagged_segments_data,
        'aiDisclosure': ai_disclosure,
        'i18n': _detail_i18n(),
    }

    # The last change made by a person (rebuilds by background jobs do not count)
    last_revision = (transcription.revisions.exclude(kind=TranscriptionRevision.Kind.SYSTEM).first()
                     if transcription.revision else None)

    can_share = access.allows('share') and sharing.can_share(request.user, site_settings)
    return render(request, 'core/transcription_detail.html', {
        'access': access,
        'is_owner': access.is_owner,
        'read_only': not access.allows('edit'),
        'media': media,
        'media_url': media_url,
        'audio_withheld': media is None and bool(transcription.media_file),
        'shared_by': '' if access.is_owner else sharing.display_name(transcription.owner),
        'share_role': sharing.role_name(access),
        'can_share': can_share,
        'share_count': transcription.shares.current().count() if can_share and access.is_owner else 0,
        'retention_owner': transcription.owner,
        'last_editor': (last_revision.author_name or _('a deleted account')) if last_revision else '',
        'can_view_history': transcription.access.allows('view_history'),
        'detail_config': detail_config,
        'has_siblings': has_siblings,
        'transcription': transcription,
        'ai_disclosure': ai_disclosure,
        'tags': transcription.tags.all() if access.is_owner else [],
        'global_templates': global_templates,
        'user_templates': user_templates,
        'summaries': usable_summaries,
        'processing_summary': processing_summary,
        'segment_groups': segment_groups,
        'speakers': speakers,
        'flagged_only': flagged_only,
        'display_segments': display_segments,
        'has_flagged': has_flagged,
        'flagged_segments_data': flagged_segments_data,
        'cloud_summarization_available': cloud_summarization_available,
        'anthropic_model_name': site_settings.anthropic_model,
        'summary_queue_processing': summary_queue_processing,
        'summary_queue_waiting': summary_queue_waiting,
        'export_formats': sharing.export_formats(access, site_settings),
        'summary_export_formats': sharing.export_formats(access, site_settings, 'summary'),
    })


def _own_media(transcription):
    """The media file of the transcription, if it belongs to the same owner.

    A file linked from somebody else's transcription (possible only through the
    administration or an import) is never played through the transcription.
    """
    media = transcription.media_file
    return media if media is not None and media.owner_id == transcription.owner_id else None


def _media_url(transcription):
    """Where the page plays the recording from ('' when there is none for this user).

    The owner keeps the file URL; anybody else gets the URL bound to this
    transcription, so a share never opens the file for other uses.
    """
    if not _own_media(transcription) or not transcription.access.allows('play_audio'):
        return ''
    if transcription.access.is_owner:
        return reverse('core:file_stream', args=[transcription.media_file.pk])
    return reverse('core:transcription_audio', args=[transcription.pk])


@login_required
def transcription_delete(request, pk):
    """Delete a transcription."""
    transcription = get_transcription_or_404(request.user, pk, 'delete')

    if request.method == 'POST':
        with transaction.atomic():
            return _delete_transcription(request, _locked_for(request.user, pk, 'delete'))

    return render(request, 'core/transcription_confirm_delete.html', {
        'transcription': transcription,
    })


def _locked_for(user, pk, action):
    """The transcription row, locked (call inside a transaction), with the right
    to `action` decided again on it: the owner may have changed since the
    request was let in (a transfer of ownership)."""
    transcription = Transcription.objects.select_for_update(of=('self',)).filter(pk=pk).first()
    if transcription is None:
        raise Http404
    still_allowed(user, action)(transcription)
    return transcription


def _delete_transcription(request, transcription):
    filename = transcription.display_filename
    transcription_id = str(transcription.id)

    # Audit log (before deletion)
    AuditEvent.log(
        AuditEvent.EventType.TRANSCRIPTION_DELETE,
        request=request,
        details={
            'filename': filename,
            'transcription_id': transcription_id,
            'status': transcription.status,
        }
    )

    # Delete media file if it exists
    if transcription.media_file:
        # Snapshot metadata for sibling transcriptions before deleting the file
        for t in transcription.media_file.transcriptions.exclude(pk=transcription.pk):
            t.snapshot_media_metadata(Transcription.MediaDeletedReason.MANUAL)
        if transcription.media_file.file:
            transcription.media_file.file.delete(save=False)
        transcription.media_file.delete()
    
    # Explicitly delete the transcription record
    transcription.delete()

    logger.info(
        f"Transcription deleted: {filename} (id={transcription_id}, user={request.user})"
    )
    messages.success(request, _('Deleted: %(filename)s') % {'filename': filename})
    return redirect('core:transcription_list')


@login_required
@require_POST
def delete_media_file(request, pk):
    """Delete only the media file, keep the transcription."""
    transcription = get_transcription_or_404(request.user, pk, 'delete_media')

    # Check ownership via media_file
    if not transcription.media_file or transcription.media_file.owner != request.user:
        messages.error(request, _('Media file not found or access denied.'))
        return redirect('core:transcription_detail', pk=pk)

    media_file = transcription.media_file
    filename = media_file.original_filename

    # Snapshot metadata to ALL transcriptions from this file
    for t in media_file.transcriptions.all():
        t.snapshot_media_metadata(Transcription.MediaDeletedReason.MANUAL)

    # Delete physical file from disk
    if media_file.file:
        media_file.file.delete(save=False)

    # Delete MediaFile record (SET_NULL will disconnect transcriptions)
    media_file.delete()

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.DELETE_MEDIA,
        request=request,
        details={
            'filename': filename,
            'transcription_id': str(pk),
        }
    )

    logger.info(f"Media file deleted: {filename} (transcription={pk}, user={request.user})")
    messages.success(request, _('Media file "%(filename)s" deleted. Transcription preserved.') % {'filename': filename})

    return redirect('core:transcription_detail', pk=pk)


@ratelimit(key=_status_poll_key, rate='120/m', method='GET', block=True)
@login_required
def transcription_status(request, pk):
    """Return transcription status (for HTMX polling)."""
    transcription = get_transcription_or_404(request.user, pk, 'view')

    context = {'transcription': transcription}

    # Calculate remaining time for chunked transcriptions
    if (transcription.is_chunked and
        transcription.completed_chunks and
        transcription.completed_chunks > 0 and
        transcription.processing_started_at):
        from django.utils import timezone
        elapsed = (timezone.now() - transcription.processing_started_at).total_seconds()
        avg_per_chunk = elapsed / transcription.completed_chunks
        remaining_chunks = (transcription.total_chunks or 0) - transcription.completed_chunks
        remaining_seconds = avg_per_chunk * remaining_chunks
        context['remaining_minutes'] = int(remaining_seconds / 60)

    response = render(request, 'core/partials/transcription_status.html', context)

    # If truly done, tell HTMX to refresh the full page to show results.
    # While diarization is still pending (live recordings finish as 'completed'
    # immediately, then assign speakers in the background), keep polling the
    # partial in place instead — otherwise every poll reloads the whole page in
    # a loop and the detail stays stuck on "Assigning speakers...".
    if transcription.status in ['completed', 'failed'] and not transcription.diarization_pending:
        response['HX-Refresh'] = 'true'

    return response


@login_required
def transcription_edit(request, pk):
    """Edit transcription page."""
    transcription = get_transcription_or_404(request.user, pk, 'edit', queryset=Transcription.objects.select_related('media_file'))

    if transcription.status != 'completed':
        messages.error(request, _('Only completed transcriptions can be edited.'))
        return redirect('core:transcription_detail', pk=pk)

    speaker_styles = _speaker_styles(transcription.segments)
    segment_groups = _segment_groups(list(enumerate(transcription.segments or [])), speaker_styles)
    speakers = [
        {'name': sp['name'], 'count': sp['count'],
         'dot_class': speaker_styles.get(sp['name'], ('', 'bg-stone-400'))[1]}
        for sp in transcription.get_unique_speakers()
    ]
    media = transcription.media_file if transcription.access.is_owner else (
        _own_media(transcription) if transcription.access.allows('play_audio') else None)
    # Same script as the detail page, switched to editing (see editMode in the script).
    detail_config = {
        'editMode': True,
        'revision': transcription.revision,
        'urls': {
            'save': reverse('core:transcription_save', args=[transcription.pk]),
            'renameSpeaker': reverse('core:transcription_rename_speaker', args=[transcription.pk]),
            'media': _media_url(transcription),
        },
        'flagged': [
            {'start': s.get('start', 0.0), 'text': s.get('text', '')[:60]}
            for s in (transcription.segments or []) if s.get('flagged')
        ],
        'aiDisclosure': {},
        'i18n': _detail_i18n(),
    }

    return render(request, 'core/transcription_edit.html', {
        'media': media,
        'media_url': _media_url(transcription),
        'transcription': transcription,
        'segment_groups': segment_groups,
        'speakers': speakers,
        'detail_config': detail_config,
    })


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def transcription_save(request, pk):
    """Save transcription changes (HTMX endpoint)."""
    transcription = get_transcription_or_404(request.user, pk, 'edit')
    response = _save_transcription(request, pk, transcription)
    if response.status_code == 200:
        sharing.log_access(AuditEvent.EventType.SHARED_EDIT, request, transcription)
    return response


def _save_transcription(request, pk, transcription):
    if transcription.status != 'completed':
        return HttpResponse(_('Only completed transcriptions can be edited.'), status=400)

    # Check if it's a title update, segment update or full text update
    title = request.POST.get('title')
    segment_index = request.POST.get('segment_index')
    try:
        expected = _expected_revision(request)
    except ValueError:
        return HttpResponse(_('Invalid revision.'), status=400)
    authorize = still_allowed(request.user, 'edit')

    try:
        if title is not None:
            transcription = revisions.set_title(
                pk, request.user, title, expected_revision=expected, authorize=authorize)
            return _with_revision(HttpResponse(_('Title updated successfully.'), status=200), transcription)

        if segment_index is not None:
            try:
                idx = int(segment_index)
                transcription = revisions.edit_segment(
                    pk, request.user, idx,
                    text=request.POST.get('text'), speaker=request.POST.get('speaker'),
                    expected_revision=expected, authorize=authorize)
            except (ValueError, IndexError):
                return HttpResponse(_('Invalid segment index.'), status=400)
            return _with_revision(render(request, 'core/partials/segment_item.html', {
                'segment': transcription.segments[idx],
                'index': idx,
                'transcription': transcription,
            }), transcription)

        new_text = request.POST.get('text', '').strip()
        if new_text:
            # Segments collapse into one to avoid desynchronization between full text and segments.
            revisions.replace_text(
                pk, request.user, new_text, expected_revision=expected, authorize=authorize)
            messages.success(request, _('Transcription saved. Segments were updated to match the full text.'))
            # Redirect back to the edit page, not the save endpoint
            edit_url = reverse('core:transcription_edit', kwargs={'pk': transcription.id})
            return HttpResponse(status=200, headers={'HX-Location': edit_url})
    except revisions.EditConflict as conflict:
        if segment_index is not None:
            return _segment_conflict_response(conflict, int(segment_index))
        return _conflict_response(conflict)

    return HttpResponse(_('No changes made.'), status=400)


def _expected_revision(request):
    """Revision the client loaded. None when it did not say (an old page: no conflict
    check then). ValueError for anything that is not a revision number."""
    raw = request.POST.get('revision')
    if raw is None:
        return None
    value = int(raw)
    if value < 0:
        raise ValueError(raw)
    return value


def _with_revision(response, transcription):
    """Tell the client the number of the revision this request wrote (nothing for a no-op)."""
    if getattr(transcription, 'recorded', False):
        response['X-Transcription-Revision'] = str(transcription.revision)
    return response


def _conflict_author(conflict):
    revision = conflict.revision
    if revision is None:
        return _('Somebody else')
    if revision.kind == revision.Kind.SYSTEM:
        return _('Automatic processing')
    return revision.author_name or _('Somebody else')


def _conflict_response(conflict):
    return HttpResponse(
        _('%(name)s changed this transcription in the meantime. Reload the page to see the current version.')
        % {'name': _conflict_author(conflict)}, status=409)


def _segment_conflict_response(conflict, index):
    """What the segment looks like now, so the editor can offer both versions."""
    segments = conflict.transcription.segments or []
    current = segments[index] if 0 <= index < len(segments) else {}
    return JsonResponse({
        'conflict': True,
        'text': current.get('text', ''),
        'speaker': current.get('speaker') or '',
        'author': str(_conflict_author(conflict)),
        'revision': conflict.transcription.revision,
        # The sentences were replaced as a whole: the client's sentence is gone.
        'reload': conflict.needs_reload,
    }, status=409)


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def transcription_toggle_flag(request, pk):
    """Toggle flagged state on a single segment (HTMX endpoint)."""
    shared = get_transcription_or_404(request.user, pk, 'flag')

    if shared.status != 'completed':
        return HttpResponse(_('Only completed transcriptions can be edited.'), status=400)

    try:
        idx = int(request.POST.get('segment_index', ''))
        transcription = revisions.toggle_flag(pk, idx, authorize=still_allowed(request.user, 'flag'))
        sharing.log_access(AuditEvent.EventType.SHARED_EDIT, request, shared)
    except (ValueError, TypeError, IndexError):
        return HttpResponse(_('Invalid segment index.'), status=400)

    return render(request, 'core/partials/segment_row.html', {
        'segment': transcription.segments[idx],
        'index': idx,
        'transcription': transcription,
        'editable': request.POST.get('editable') == '1',
    })


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def transcription_rename_speaker(request, pk):
    """Rename a speaker across all segments (HTMX endpoint)."""
    transcription = get_transcription_or_404(request.user, pk, 'edit')
    response = _rename_speaker(request, pk, transcription)
    if response.status_code == 200:
        sharing.log_access(AuditEvent.EventType.SHARED_EDIT, request, transcription)
    return response


def _rename_speaker(request, pk, transcription):
    if transcription.status != 'completed':
        return HttpResponse(_('Only completed transcriptions can be edited.'), status=400)

    old_name = request.POST.get('old_name', '').strip()
    new_name = request.POST.get('new_name', '').strip()

    if not old_name or not new_name:
        return HttpResponse(_('Both old and new speaker names are required.'), status=400)

    if old_name == new_name:
        return HttpResponse(_('Names are the same, no changes made.'), status=200)

    try:
        transcription, updated_count = revisions.rename_speaker(
            pk, request.user, old_name, new_name, expected_revision=_expected_revision(request),
            authorize=still_allowed(request.user, 'edit'))
    except ValueError:
        return HttpResponse(_('Invalid revision.'), status=400)
    except revisions.EditConflict as conflict:
        return _conflict_response(conflict)

    if updated_count > 0:
        # Return updated speakers list partial
        return render(request, 'core/partials/speakers_list.html', {
            'transcription': transcription,
            'speakers': transcription.get_unique_speakers(),
            'message': _('Renamed "%(old_name)s" to "%(new_name)s" in %(count)s segment(s).') % {'old_name': old_name, 'new_name': new_name, 'count': updated_count}
        })
    else:
        return HttpResponse(_('Speaker "%(name)s" not found.') % {'name': old_name}, status=404)


@login_required
def transcription_history(request, pk):
    """Edit history: who changed what, newest first."""
    transcription = get_transcription_or_404(request.user, pk, 'view_history')
    entries = list(transcription.revisions.select_related('author')[:revisions.MAX_REVISIONS])
    # A sentence edit cannot be undone once a later edit replaced all sentences.
    replaced_after = max((r.number for r in entries if 'before' in r.changes), default=0)
    for entry in entries:
        entry.restorable = (
            transcription.access.allows('restore')
            and ('before' in entry.changes or 'title' in entry.changes or entry.number > replaced_after))
    return render(request, 'core/transcription_history.html', {
        'transcription': transcription,
        'entries': entries,
    })


@login_required
@require_POST
def transcription_restore(request, pk, number):
    """Undo one recorded edit (written as a new revision)."""
    transcription = get_transcription_or_404(request.user, pk, 'restore')
    try:
        revisions.restore(pk, request.user, number, authorize=still_allowed(request.user, 'restore'))
        sharing.log_access(AuditEvent.EventType.SHARED_EDIT, request, transcription)
        messages.success(request, _('The earlier version was restored.'))
    except (TranscriptionRevision.DoesNotExist, Transcription.DoesNotExist):
        raise Http404
    except revisions.RestoreNotPossible:
        messages.error(request, _('This change cannot be undone: the whole text was replaced later.'))
    return redirect('core:transcription_history', pk=pk)


@ratelimit(key='user', rate='10/m', method='POST', block=True)
@login_required
@require_POST
def transcription_cancel(request, pk):
    """Cancel a pending or processing transcription."""
    transcription = get_transcription_or_404(request.user, pk, 'cancel')

    if transcription.status not in ['pending', 'processing', 'downloading']:
        messages.error(request, _('Only pending or processing transcriptions can be cancelled.'))
        return redirect('core:transcription_detail', pk=pk)

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.TRANSCRIPTION_CANCEL,
        request=request,
        details={
            'filename': transcription.media_file.original_filename,
            'transcription_id': str(transcription.id),
            'previous_status': transcription.status,
        }
    )

    transcription.cancel()
    messages.success(request, _('Transcription cancelled.'))
    return redirect('core:transcription_detail', pk=pk)


@login_required
def about(request):
    """Deployed version and project links, for signed-in users only."""
    return render(request, 'core/about.html')


def _render_settings_section(request, section, form_class, template_name):
    """GET shows a settings section form, POST saves only that section."""
    profile = request.user.profile
    site = SiteSettings.get()

    if request.method == 'POST':
        form = form_class(request.POST, instance=profile, site_settings=site)
        if form.is_valid():
            form.save()
            messages.success(request, _('Settings saved successfully.'))
            url_name = 'core:' + request.resolver_match.url_name
            if section == 'general' and profile.language:
                # The URL prefix beats the saved preference, so redirect under the new language
                with translation.override(profile.language):
                    return redirect(url_name)
            return redirect(url_name)
        # A failed save copied the posted values onto profile; hints must show what is stored
        profile = UserProfile.objects.get(pk=profile.pk)
    else:
        form = form_class(instance=profile, site_settings=site)

    context = {'form': form, 'profile': profile, 'site': site}
    context.update(settings_context(request, section))
    return render(request, template_name, context)


@login_required
def user_settings(request):
    """Settings: general section (account, language, notifications)."""
    return _render_settings_section(request, 'general', GeneralSettingsForm,
                                    'core/settings/general.html')


@login_required
def settings_transcription(request):
    """Settings: transcription defaults."""
    return _render_settings_section(request, 'transcription', TranscriptionSettingsForm,
                                    'core/settings/transcription.html')


@login_required
def settings_privacy(request):
    """Settings: data retention and secure mode."""
    return _render_settings_section(request, 'privacy', PrivacySettingsForm,
                                    'core/settings/privacy.html')


def _needs_automation_key_from_admin(user, api_keys):
    """True when the user has a webhook step, no active automation key and may not create one.

    A user in secure mode for summaries gets no hint: such a key would be
    refused on every read anyway.
    """
    if ApiKeyCreateForm.automation_offered(user) or user.profile.is_summarization_secure:
        return False
    if any(k.is_active and k.has_scope('automation') for k in api_keys):
        return False
    return AutomationStep.objects.filter(
        automation__owner=user, action_type='send_webhook').exists()


@login_required
def settings_api_keys(request):
    """Settings: API keys; a newly created key is shown once."""
    api_enabled = SiteSettings.get().api_enabled
    api_keys = list(request.user.api_keys.all())
    context = {
        'api_keys': api_keys,
        'new_api_key': request.session.pop('new_api_key', None),
        'api_enabled': api_enabled,
        'key_form': ApiKeyCreateForm(user=request.user) if api_enabled else None,
        'automation_key_hint': api_enabled and _needs_automation_key_from_admin(
            request.user, api_keys),
    }
    context.update(settings_context(request, 'api_keys'))
    return render(request, 'core/settings/api_keys.html', context)


@login_required
@sensitive_variables('plaintext')
def api_key_create(request):
    """Create a new API key; plaintext is flashed once via session."""
    if request.method != 'POST':
        return redirect('core:settings_api_keys')
    if not SiteSettings.get().api_enabled:
        messages.error(request, _('The API is switched off by the administrator.'))
        return redirect('core:settings_api_keys')
    form = ApiKeyCreateForm(request.POST, user=request.user)
    if not form.is_valid():
        if 'name' in form.errors:
            messages.error(request, _('Please provide a name for the API key.'))
        elif form.errors.get('scopes'):
            # fixed texts only: required, not available, or a forbidden combination
            messages.error(request, form.errors['scopes'][0])
        else:
            messages.error(request, _('Select at least one permission.'))
        return redirect('core:settings_api_keys')
    name = form.cleaned_data['name']
    scopes = [s for s in ApiKey.SCOPES if s in form.cleaned_data['scopes']]

    api_key, plaintext = ApiKey.create_key(request.user, name, scopes=scopes)
    request.session['new_api_key'] = plaintext  # single-use, popped by settings_api_keys

    AuditEvent.log(
        AuditEvent.EventType.API_KEY_CREATED,
        request=request,
        details={'key_id': str(api_key.id), 'name': name,
                 'key_prefix': api_key.key_prefix, 'scopes': scopes},
    )
    return redirect('core:settings_api_keys')


@login_required
def api_key_revoke(request, pk):
    """Revoke (deactivate) an API key. No hard delete — audit trail preserved."""
    if request.method != 'POST':
        return redirect('core:settings_api_keys')
    api_key = get_object_or_404(ApiKey, pk=pk, owner=request.user)
    api_key.is_active = False
    api_key.save(update_fields=['is_active'])

    AuditEvent.log(
        AuditEvent.EventType.API_KEY_REVOKED,
        request=request,
        details={'key_id': str(api_key.id), 'name': api_key.name,
                 'key_prefix': api_key.key_prefix},
    )
    messages.success(request, _('API key revoked.'))
    return redirect('core:settings_api_keys')


@login_required
def template_list(request):
    """List global and user templates."""
    global_templates = SummaryTemplate.objects.filter(is_global=True)
    user_templates = SummaryTemplate.objects.filter(owner=request.user)

    context = {
        'global_templates': global_templates,
        'user_templates': user_templates,
    }
    context.update(settings_context(request, 'templates'))
    return render(request, 'core/template_list.html', context)


@login_required
@require_POST
def template_create(request):
    """Create a new user template."""
    name = request.POST.get('name', '').strip()
    prompt = request.POST.get('prompt', '').strip()

    if not name or not prompt:
        messages.error(request, _('Name and prompt are required.'))
        return redirect('core:template_list')

    template = SummaryTemplate.objects.create(
        name=name[:100],
        prompt=prompt,
        owner=request.user,
        is_global=False,
    )

    AuditEvent.log(
        AuditEvent.EventType.CREATE_TEMPLATE,
        request=request,
        details={'template_id': str(template.id), 'template_name': name}
    )

    messages.success(request, _('Template "%(name)s" created.') % {'name': name})
    return redirect('core:template_list')


@login_required
@require_POST
def template_edit(request, pk):
    """Edit a user template."""
    template = get_object_or_404(SummaryTemplate, pk=pk, owner=request.user)

    name = request.POST.get('name', '').strip()
    prompt = request.POST.get('prompt', '').strip()

    if not name or not prompt:
        messages.error(request, _('Name and prompt are required.'))
        return redirect('core:template_list')

    template.name = name[:100]
    template.prompt = prompt
    template.save(update_fields=['name', 'prompt'])

    AuditEvent.log(
        AuditEvent.EventType.EDIT_TEMPLATE,
        request=request,
        details={'template_id': str(template.id), 'template_name': template.name}
    )

    messages.success(request, _('Template "%(name)s" updated.') % {'name': template.name})
    return redirect('core:template_list')


@login_required
@require_POST
def template_delete(request, pk):
    """Delete a user template."""
    template = get_object_or_404(SummaryTemplate, pk=pk, owner=request.user)
    name = template.name

    AuditEvent.log(
        AuditEvent.EventType.DELETE_TEMPLATE,
        request=request,
        details={'template_id': str(template.id), 'template_name': name}
    )

    template.delete()
    messages.success(request, _('Template "%(name)s" deleted.') % {'name': name})
    return redirect('core:template_list')


@login_required
@require_POST
def template_duplicate(request, pk):
    """Duplicate a global template into user's collection."""
    source = get_object_or_404(SummaryTemplate, pk=pk, is_global=True)

    template = SummaryTemplate.objects.create(
        name=f"{source.name} (copy)"[:100],
        prompt=source.prompt,
        owner=request.user,
        is_global=False,
    )

    AuditEvent.log(
        AuditEvent.EventType.CREATE_TEMPLATE,
        request=request,
        details={
            'template_id': str(template.id),
            'template_name': template.name,
            'duplicated_from': str(source.id),
        }
    )

    messages.success(request, _('Template "%(name)s" duplicated to your collection.') % {'name': source.name})
    return redirect('core:template_list')


@login_required
@require_POST
def retry_failed_chunk(request, pk, chunk_index):
    """Retry a specific failed chunk."""
    from core.tasks import retry_single_chunk

    transcription = get_transcription_or_404(request.user, pk, 'retry')

    detail = redirect('core:transcription_detail', pk=pk)
    token = uuid.uuid4().hex

    def set_mark(requested_at):
        """Check the entry and set (or clear) this request's mark on the locked row."""
        with transaction.atomic():
            row = Transcription.objects.select_for_update().owned_by(
                request.user).filter(pk=transcription.pk).first()
            if row is None:
                raise Http404
            entries = list(row.failed_chunks or [])
            # One entry per chunk: the newest is the valid one (the worker
            # reads the same one), older duplicates from old data are dropped.
            matches = [i for i, c in enumerate(entries) if c.get('index') == chunk_index]
            if not matches:
                return 'missing'
            entries = [c for i, c in enumerate(entries) if i not in matches[:-1]]
            position = matches[-1] - (len(matches) - 1)
            chunk = dict(entries[position])
            if requested_at is None:
                # Roll back only our own mark.
                if chunk.get('retry_token') != token:
                    return 'kept'
                chunk.pop('retry_requested_at', None)
                chunk.pop('retry_token', None)
            else:
                # retry_single_chunk re-transcribes with WhisperX and merges
                # chunk_results; that is wrong for Qwen3/Parakeet/Canary (also
                # for entries stored before the retryable key existed) and for
                # chunks marked retryable=False.
                if not row.media_file_id:
                    return 'no_source'
                if chunk.get('retryable', True) is False or not row.supports_chunk_retry:
                    return 'unsupported'
                if Transcription.chunk_retry_in_flight(chunk):
                    return 'in_flight'
                chunk['retry_requested_at'] = requested_at
                chunk['retry_token'] = token
            entries[position] = chunk
            row.failed_chunks = entries
            row.save(update_fields=['failed_chunks'])
            return 'marked'

    # A macOS worker has no chunked WhisperX / Qwen3 pipeline (core/apple_silicon.py):
    # refuse before the entry is marked, a full re-transcription still works.
    from core import apple_silicon
    if apple_silicon.is_macos_platform():
        messages.error(request, _("Retrying a single part is not available on the macOS worker. Transcribe the file again instead."))
        return detail

    # The retry always runs WhisperX, whatever model the transcription records.
    # The worker checks the enabled list again before it starts. Not check_method:
    # its availability check looks for model files under the WhisperX key, while the
    # retry loads the plain large-v3 files, possibly only visible to the worker.
    if not is_local_model_enabled(Transcription.WhisperModel.WHISPERX):
        logger.info("retry_failed_chunk: refused for transcription %s: model_not_allowed", transcription.pk)
        messages.error(request, _("This part cannot be retried because WhisperX is not enabled. "
                                  "Start a new transcription of the file with another model instead."))
        return detail

    # The failed entry stays until the worker has published the recovered text
    # (retry_single_chunk removes it), so a lost task never hides the gap. It
    # is only marked as being retried; check and mark happen under one row
    # lock, so two simultaneous requests cannot both queue a task.
    outcome = set_mark(timezone.now().isoformat())
    if outcome == 'missing':
        messages.error(request, _("This chunk is not marked as failed."))
        return detail
    if outcome == 'no_source':
        messages.error(request, _("The source file was deleted, so this part cannot be retried."))
        return detail
    if outcome == 'unsupported':
        messages.error(request, _("This part cannot be retried. "
                                  "Start a new transcription of the file instead."))
        return detail
    if outcome == 'in_flight':
        messages.info(request, _("This part is already being retried."))
        return detail

    try:
        retry_single_chunk.delay(str(transcription.id), chunk_index, token)
    except Exception:
        logger.exception("retry_failed_chunk: could not queue the retry")
        set_mark(None)
        messages.error(request, _("The retry could not be started. Please try again later."))
        return detail

    messages.info(request, _("Retrying chunk %(number)s...") % {'number': chunk_index + 1})
    return redirect('core:transcription_detail', pk=pk)


@login_required
def files_list(request):
    """List all media files for the current user."""
    files = (MediaFile.objects.filter(owner=request.user)
             .exclude(transcriptions__is_ephemeral=True)
             .prefetch_related('transcriptions'))

    # Annotate with transcription counts
    files = files.annotate(
        transcription_count=Count('transcriptions'),
        has_failed=Count('transcriptions', filter=Q(transcriptions__status='failed'))
    )

    # Search
    search_query = request.GET.get('search', '').strip()
    if search_query:
        files = files.filter(original_filename__icontains=search_query)

    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter == 'no_transcription':
        files = files.filter(transcription_count=0)
    elif status_filter == 'with_transcription':
        files = files.filter(transcription_count__gt=0)
    elif status_filter == 'failed':
        files = files.filter(has_failed__gt=0)

    # Filter by type (recordings with video/webm are treated as audio)
    type_filter = request.GET.get('type', '')
    if type_filter == 'audio':
        files = files.filter(Q(mime_type__startswith='audio/') | Q(source='recording'))
    elif type_filter == 'video':
        files = files.filter(mime_type__startswith='video/').exclude(source='recording')

    # Sorting
    sort = request.GET.get('sort', '-created_at')
    valid_sorts = ['created_at', '-created_at', 'file_size', '-file_size', 'original_filename', '-original_filename', 'duration_seconds', '-duration_seconds']
    if sort in valid_sorts:
        files = files.order_by(sort)
    else:
        files = files.order_by('-created_at')

    # Pagination
    paginator = Paginator(files, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Get settings for modal
    site_settings = SiteSettings.get()
    user_profile = request.user.profile

    context = {
        'files': page_obj,
        'page_obj': page_obj,
        'total_count': paginator.count,
        'search_query': search_query,
        'status_filter': status_filter,
        'type_filter': type_filter,
        'current_sort': sort,
        'site_settings': site_settings,
        'user_profile': user_profile,
    }
    return render(request, 'core/files_list.html', context)


@ratelimit(key='user', rate=getattr(settings, 'RATELIMIT_UPLOAD_RATE', '30/h'), method='POST', block=True)
@login_required
@require_POST
@idempotent_batch_upload
def file_upload(request):
    """Upload a file without creating a transcription."""
    uploaded_file = request.FILES.get('file')
    url = request.POST.get('url', '').strip()

    if len(request.FILES.getlist('file')) > 1:
        # Without the browser queue only the last file would be stored, silently
        if _is_batch_upload(request):
            return _batch_upload_error(_several_files_error())
        if request.headers.get('HX-Request'):
            return HttpResponse(
                '<div class="rounded-md bg-red-50 p-3 text-sm text-red-700">' + escape(_several_files_error()) + '</div>',
                status=400
            )
        messages.error(request, _several_files_error())
        return redirect('core:files_list')

    if not uploaded_file and not url:
        if _is_batch_upload(request):
            return _batch_upload_error(_('Please provide a file or URL.'))
        if request.headers.get('HX-Request'):
            return HttpResponse(
                '<div class="rounded-md bg-red-50 p-3 text-sm text-red-700">' + _('Please provide a file or URL.') + '</div>',
                status=400
            )
        messages.error(request, _('Please provide a file or URL.'))
        return redirect('core:files_list')

    if uploaded_file and url:
        if _is_batch_upload(request):
            return _batch_upload_error(_('Please provide either a file or URL, not both.'))
        if request.headers.get('HX-Request'):
            return HttpResponse(
                '<div class="rounded-md bg-red-50 p-3 text-sm text-red-700">' + _('Please provide either a file or URL, not both.') + '</div>',
                status=400
            )
        messages.error(request, _('Please provide either a file or URL, not both.'))
        return redirect('core:files_list')

    if url:
        microsoft_token = request.session.get('microsoft_access_token')

        # Create placeholder MediaFile (no file yet)
        media_file = MediaFile.objects.create(
            owner=request.user,
            original_filename=url[:255],
            mime_type='',
            file_size=0,
            source=MediaFile.Source.URL,
            download_url=url,
            is_downloading=True,
        )

        from .tasks import download_url_task
        download_url_task.delay(str(media_file.id), microsoft_token=microsoft_token)

        if request.headers.get('HX-Request'):
            return HttpResponse(
                '<div class="rounded-md bg-green-50 p-3 text-sm text-green-700">'
                + str(_('File is being downloaded in the background.'))
                + '</div>',
                status=200,
            )
        messages.success(request, _('File is being downloaded in the background.'))
        return redirect('core:files_list')
    else:
        from .utils import validate_content_is_media
        file_content = uploaded_file.read(4096)
        uploaded_file.seek(0)

        validation = validate_content_is_media(file_content)
        if not validation['valid']:
            log_security_event(
                'UPLOAD_BLOCKED',
                f"Invalid file type upload attempt: {validation.get('mime_type', 'unknown')}",
                request, level='WARNING', extra={'filename': uploaded_file.name}
            )
            if _is_batch_upload(request):
                return _batch_upload_error(validation['error'], 'invalid_file')
            if request.headers.get('HX-Request'):
                return HttpResponse(
                    f'<div class="rounded-md bg-red-50 p-3 text-sm text-red-700">{escape(validation["error"])}</div>',
                    status=400
                )
            messages.error(request, validation['error'])
            return redirect('core:files_list')

        media_file = MediaFile.objects.create(
            owner=request.user,
            file=uploaded_file,
            original_filename=uploaded_file.name,
            mime_type=validation['mime_type'],
            file_size=uploaded_file.size,
        )

    # Extract duration via ffprobe
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', media_file.file.path],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0 and result.stdout.strip():
            media_file.duration_seconds = int(float(result.stdout.strip()))
            media_file.save(update_fields=['duration_seconds'])
    except Exception as e:
        logger.warning(f"Could not extract duration for {media_file.original_filename}: {e}")

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.UPLOAD_URL if url else AuditEvent.EventType.UPLOAD_FILE,
        request=request,
        details={
            'filename': media_file.original_filename,
            'file_size': media_file.file_size,
            'mime_type': media_file.mime_type,
            'source': 'files_page',
        }
    )

    logger.info(f"File uploaded (no transcription): {media_file.original_filename} (user={request.user})")

    if _is_batch_upload(request):
        return JsonResponse({'ok': True, 'id': str(media_file.pk), 'filename': media_file.original_filename})

    if request.headers.get('HX-Request'):
        response = HttpResponse()
        response['HX-Trigger'] = json.dumps({
            'showToast': {'type': 'success', 'message': _('File "%(filename)s" uploaded.') % {'filename': media_file.original_filename}},
            'fileUploaded': {'fileId': str(media_file.pk)}
        })
        response['HX-Redirect'] = '/files/'
        return response

    messages.success(request, _('File "%(filename)s" uploaded.') % {'filename': media_file.original_filename})
    return redirect('core:files_list')


@login_required
def file_row_partial(request, pk):
    """HTMX endpoint: returns a single file row (used for polling downloading state)."""
    media_file = get_object_or_404(MediaFile, pk=pk, owner=request.user)
    transcription_count = media_file.transcriptions.count()
    return render(request, 'core/partials/file_row.html', {
        'file': media_file,
        'transcription_count': transcription_count,
    })


@login_required
@require_POST
def file_rename(request, pk):
    """Rename a media file (HTMX)."""
    media_file = get_object_or_404(MediaFile, pk=pk, owner=request.user)

    new_name = request.POST.get('filename', '').strip()
    if not new_name:
        return HttpResponse(_('Filename cannot be empty'), status=400)
    if len(new_name) > 255:
        return HttpResponse(_('Filename too long (max 255 characters)'), status=400)

    old_name = media_file.original_filename
    media_file.original_filename = new_name
    media_file.save(update_fields=['original_filename'])

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.RENAME_MEDIA,
        request=request,
        details={'file_id': str(pk), 'old_name': old_name, 'new_name': new_name}
    )

    # Return updated row for HTMX
    return render(request, 'core/partials/file_row.html', {
        'file': media_file,
        'site_settings': SiteSettings.get(),
        'user_profile': request.user.profile,
    })


@login_required
def file_stream(request, pk):
    """Stream a media file for inline playback (supports HTTP Range requests for seeking)."""
    media_file = get_object_or_404(
        MediaFile.objects.exclude(transcriptions__is_ephemeral=True),
        pk=pk,
        owner=request.user
    )
    return _stream_media(request, media_file)


@login_required
def transcription_audio(request, pk):
    """Play the recording of a transcription (for people it is shared with).

    Bound to the transcription, not to the file: the share decides. Inline
    playback only, there is no download of the original for a recipient.
    """
    transcription = get_transcription_or_404(
        request.user, pk, 'play_audio', queryset=Transcription.objects.select_related('media_file'))
    if not _own_media(transcription):
        raise Http404
    sharing.log_access(AuditEvent.EventType.SHARED_PLAY, request, transcription)
    response = _stream_media(request, transcription.media_file)
    response['Content-Disposition'] = 'inline'
    response['Cache-Control'] = 'private, no-store'
    return response


def _stream_media(request, media_file):
    """Serve a media file with HTTP Range support."""
    if not media_file.file:
        raise Http404("File not found")

    file_path = media_file.file.path
    file_size = os.path.getsize(file_path)
    content_type = media_file.mime_type

    range_header = request.META.get('HTTP_RANGE')
    if range_header:
        range_match = re.match(r'bytes=(\d+)-(\d*)', range_header)
        if range_match:
            start = int(range_match.group(1))
            end = int(range_match.group(2)) if range_match.group(2) else file_size - 1
            end = min(end, file_size - 1)
            if start > end or start >= file_size:
                response = HttpResponse(status=416)
                response['Content-Range'] = f'bytes */{file_size}'
                return response
            length = end - start + 1

            def file_range_iterator():
                with open(file_path, 'rb') as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(8192, remaining))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk

            response = StreamingHttpResponse(file_range_iterator(), content_type=content_type, status=206)
            response['Content-Range'] = f'bytes {start}-{end}/{file_size}'
            response['Content-Length'] = length
            response['Accept-Ranges'] = 'bytes'
            return response

    response = FileResponse(open(file_path, 'rb'), content_type=content_type)
    response['Accept-Ranges'] = 'bytes'
    return response


@login_required
def file_download(request, pk):
    """Download a media file."""
    media_file = get_object_or_404(
        MediaFile.objects.exclude(transcriptions__is_ephemeral=True),
        pk=pk, owner=request.user,
    )

    if not media_file.file:
        raise Http404("File not found")

    response = FileResponse(
        media_file.file.open('rb'),
        as_attachment=True,
        filename=media_file.original_filename
    )
    return response


@ratelimit(key='user', rate=getattr(settings, 'RATELIMIT_EXTRACT_RATE', '10/h'), method='POST', block=True)
@login_required
@require_POST
def file_extract_audio(request, pk):
    """Start async audio extraction from a video file."""
    media_file = get_object_or_404(
        MediaFile.objects.exclude(transcriptions__is_ephemeral=True),
        pk=pk, owner=request.user,
    )

    if not media_file.file:
        raise Http404("File not found")

    if not media_file.mime_type.startswith('video/'):
        return HttpResponse(_("Not a video file"), status=400)

    if media_file.extraction_task_id:
        messages.warning(request, _('Audio extraction is already in progress for this file.'))
        return redirect('core:files_list')

    action = request.POST.get('action', 'save')
    if action not in ('save', 'download'):
        action = 'save'

    from .tasks import extract_audio_task
    task = extract_audio_task.delay(str(media_file.pk), action, request.user.pk)
    media_file.extraction_task_id = task.id
    media_file.save(update_fields=['extraction_task_id'])

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.EXTRACT_AUDIO,
        request=request,
        details={
            'filename': media_file.original_filename,
            'action': action,
            'file_id': str(media_file.pk),
        }
    )

    action_msg = _('will be saved to your library') if action == 'save' else _('will be available for download shortly')
    messages.success(request, _('Audio extraction started for "%(filename)s". The MP3 %(action)s.') % {'filename': media_file.original_filename, 'action': action_msg})
    return redirect('core:files_list')


@login_required
def file_download_extraction(request, pk):
    """Download a previously extracted audio file."""
    media_file = get_object_or_404(
        MediaFile.objects.exclude(transcriptions__is_ephemeral=True),
        pk=pk, owner=request.user,
    )
    download_path = os.path.join(settings.MEDIA_ROOT, 'temp', 'extractions', f'{pk}.mp3')

    if not os.path.isfile(download_path):
        raise Http404("Extracted audio not found or has expired.")

    audio_filename = Path(media_file.original_filename).stem + '.mp3'
    response = FileResponse(
        open(download_path, 'rb'),
        as_attachment=True,
        filename=audio_filename,
    )
    return response


@login_required
@require_POST
def file_delete(request, pk):
    """Delete a media file from /files/ page."""
    media_file = get_object_or_404(MediaFile, pk=pk, owner=request.user)

    filename = media_file.original_filename

    # Snapshot metadata for all transcriptions before delete
    for t in media_file.transcriptions.all():
        t.snapshot_media_metadata(Transcription.MediaDeletedReason.MANUAL)

    # Delete physical file
    if media_file.file:
        media_file.file.delete(save=False)

    # Delete record (SET_NULL will disconnect transcriptions)
    media_file.delete()

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.DELETE_MEDIA,
        request=request,
        details={'filename': filename, 'file_id': str(pk)}
    )

    # For HTMX, return empty to remove row
    if request.headers.get('HX-Request'):
        return HttpResponse('')

    messages.success(request, _("File '%(filename)s' has been deleted.") % {'filename': filename})
    return redirect('core:files_list')


@login_required
@require_POST
def file_create_transcription(request, pk):
    """Create a new transcription from an existing file."""
    media_file = get_object_or_404(
        MediaFile.objects.exclude(transcriptions__is_ephemeral=True),
        pk=pk,
        owner=request.user
    )
    user_profile = request.user.profile
    site_settings = SiteSettings.get()

    # Get form data
    strategy = request.POST.get('strategy', 'local_secure')
    model = request.POST.get('model', site_settings.default_model)
    language = request.POST.get('language', 'cs')
    delete_after = request.POST.get('delete_after') == 'on'
    notify = request.POST.get('notify_on_completion') == 'on'

    # Validate secure mode, and that the model is enabled and available for the strategy
    try:
        strategy = resolve_method(request.user, model, strategy, site=site_settings).strategy
    except MethodNotAllowed as exc:
        if exc.reason == 'secure_mode':
            return HttpResponse(_('Cloud processing is disabled in secure mode'), status=403)
        return HttpResponse(_('Model %(model)s is not available') % {'model': model}, status=400)

    language_error = _transcription_language_error(model, language, site_settings)
    if language_error:
        return HttpResponse(language_error, status=400)

    # Create transcription
    transcription = Transcription.objects.create(
        media_file=media_file,
        owner=request.user,
        status=Transcription.Status.PENDING,
        processing_strategy=strategy,
        whisper_model=model,
        language=language,
        delete_file_after_transcription=delete_after,
        notify_on_completion=notify,
    )

    # Tags first so automation triggers see them when the task completes
    attach_tags_from_string(transcription, request.user, request.POST.get('tags', ''))

    # Start Celery task
    from core.tasks import transcribe_audio
    task = transcribe_audio.delay(str(transcription.id))
    transcription.celery_task_id = task.id
    transcription.save(update_fields=['celery_task_id'])

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.UPLOAD_FILE,
        request=request,
        details={
            'transcription_id': str(transcription.id),
            'filename': media_file.original_filename,
            'model': model,
            'strategy': strategy,
            'source': 'files_page'
        }
    )

    if request.headers.get('HX-Request'):
        # Return updated file row
        media_file.refresh_from_db()
        # Re-annotate for template
        from django.db.models import Count, Q
        media_file.transcription_count = media_file.transcriptions.count()
        media_file.has_failed = media_file.transcriptions.filter(status='failed').count()
        return render(request, 'core/partials/file_row.html', {
            'file': media_file,
            'site_settings': site_settings,
            'user_profile': user_profile,
        })

    messages.success(request, _("Transcription started for '%(filename)s'") % {'filename': media_file.original_filename})
    return redirect('core:files_list')


# =============================================
# Summary Generation Views
# =============================================

@login_required
@ratelimit(key='user', rate='10/h', method='POST')
def generate_summary(request, pk):
    """
    Spustí generování sumarizace.

    POST /transcriptions/<pk>/generate-summary/
    Body: {
        "template_id": "uuid",
        "provider": "ollama" | "openai" | "anthropic"
    }
    """
    was_limited = getattr(request, 'limited', False)
    if was_limited:
        return JsonResponse(
            {"error": _("Rate limit exceeded. Max 10 summaries per hour.")},
            status=429
        )

    transcription = get_transcription_or_404(request.user, pk, 'generate_summary')

    template_id = request.POST.get('template_id')
    provider = request.POST.get('provider', 'ollama')

    # Same order of responses as before: transcription state is checked first
    if transcription.status != Transcription.Status.COMPLETED:
        return JsonResponse(
            {"error": _("Transcription must be completed first")},
            status=400
        )

    if provider not in ('ollama', 'anthropic'):
        return JsonResponse({"error": _("Unknown summarization provider")}, status=400)

    if not template_id:
        return JsonResponse(
            {"error": _("template_id is required")},
            status=400
        )

    try:
        template = SummaryTemplate.objects.get(pk=template_id)
    except SummaryTemplate.DoesNotExist:
        return JsonResponse(
            {"error": _("Template not found")},
            status=404
        )

    try:
        result = start_summary(request.user, transcription, template, provider)
    except SummaryNotAllowed as exc:
        if exc.code in ('no_template_access', 'secure_mode'):
            return HttpResponseForbidden(exc.message)
        body = {"error": exc.message}
        if exc.code == 'ollama_unavailable':
            body["error_code"] = exc.code
        return JsonResponse(body, status=exc.http_status)

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.GENERATE_SUMMARY,
        request=request,
        details={
            'transcription_id': str(transcription.id),
            'template_name': template.name,
            'provider': provider,
            'result_id': str(result.id)
        }
    )

    return JsonResponse({
        "success": True,
        "result_id": str(result.id),
        "message": _("Summary generation started")
    })


@login_required
def get_summaries(request, pk):
    """
    Vrátí seznam sumarizací pro přepis.

    GET /transcriptions/<pk>/summaries/
    """
    transcription = get_transcription_or_404(request.user, pk, 'view_summary')
    is_owner = transcription.access.is_owner

    summaries = transcription.ai_results.filter(
        tool_type=AIToolResult.ToolType.SUMMARY
    ).select_related('template').order_by('-created_at')
    if not is_owner:
        # A recipient gets finished summaries only, without the owner's template names
        summaries = [s for s in summaries if is_usable_summary(s)]

    data = []
    progress = None
    for summary in summaries:
        summary_data = {
            'id': str(summary.id),
            'template_name': summary.template.name if summary.template and is_owner else 'Unknown',
            'provider': summary.llm_provider,
            'model': summary.model_name,
            'tokens': summary.tokens_used,
            'generation_time': summary.generation_time_seconds,
            'created_at': summary.created_at.isoformat(),
            'text': summary.result.get('text', ''),
            'status': summary.result.get('status', 'unknown'),
            'is_large_model': summary.result.get('is_large_model', False),
        }
        # Include error message if failed
        if summary.result.get('status') == 'failed':
            summary_data['error'] = summary.result.get('error', 'Unknown error')

        # Include progress data for processing summaries
        if summary.result.get('status') == 'processing' and not progress:
            try:
                import redis as redis_lib
                r = redis_lib.from_url(settings.CELERY_BROKER_URL)
                progress_data = r.get(f"summary_progress:{summary.id}")
                if progress_data:
                    progress = json.loads(progress_data)
                    progress['status'] = 'generating'
            except Exception:
                pass

        data.append(summary_data)

    response_data = {'summaries': data}
    if progress:
        response_data['progress'] = progress
    return JsonResponse(response_data)


@login_required
def delete_summary(request, pk, summary_id):
    """
    Smaže sumarizaci.

    DELETE /transcriptions/<pk>/summaries/<summary_id>/
    """
    if request.method != 'DELETE':
        return JsonResponse({"error": _("Method not allowed")}, status=405)

    transcription = get_transcription_or_404(request.user, pk, 'delete_summary')
    summary = get_object_or_404(
        AIToolResult,
        pk=summary_id,
        transcription=transcription,
        tool_type=AIToolResult.ToolType.SUMMARY,
    )

    summary.delete()

    return JsonResponse({"success": True})


# =============================================
# Export Views
# =============================================

@login_required
def export_transcription(request, pk, format):
    """Export transcription in one of the formats allowed by SiteSettings."""
    transcription = get_transcription_or_404(request.user, pk, 'export')

    # Validate format (only formats the admin allows)
    if format not in sharing.export_formats(transcription.access, SiteSettings.get()):
        raise Http404("Invalid format")

    # Import export utils
    from .export_utils import (
        generate_transcription_txt, generate_transcription_pdf,
        generate_transcription_docx, generate_transcription_srt,
        generate_transcription_vtt, sanitize_filename
    )

    # Generate filename
    base_name = sanitize_filename(transcription.display_filename)
    highlight_flags = request.GET.get('highlight_flags') == '1'

    # Generate content based on format
    if format == 'txt':
        content = generate_transcription_txt(transcription, request=request)
        response = HttpResponse(content, content_type='text/plain; charset=utf-8')
    elif format == 'srt':
        content = generate_transcription_srt(transcription)
        response = HttpResponse(content, content_type='application/x-subrip; charset=utf-8')
    elif format == 'vtt':
        content = generate_transcription_vtt(transcription)
        response = HttpResponse(content, content_type='text/vtt; charset=utf-8')
    elif format == 'pdf':
        content = generate_transcription_pdf(transcription, highlight_flags=highlight_flags, request=request)
        response = HttpResponse(content.getvalue(), content_type='application/pdf')
    else:  # docx
        content = generate_transcription_docx(transcription, highlight_flags=highlight_flags, request=request)
        response = HttpResponse(
            content.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )
    response['Content-Disposition'] = f'attachment; filename="{base_name}.{format}"'

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.EXPORT_TRANSCRIPTION,
        request=request,
        details={'transcription_id': str(pk), 'format': format,
                 **sharing.shared_details(transcription)}
    )
    sharing.log_export(request, transcription, format=format)

    return response


@login_required
def export_summary(request, pk, summary_id, format):
    """Export summary in TXT, PDF, or DOCX format."""
    transcription = get_transcription_or_404(request.user, pk, 'export')
    require(transcription.access, 'view_summary')
    summary = get_object_or_404(
        AIToolResult,
        pk=summary_id,
        transcription=transcription,
        tool_type=AIToolResult.ToolType.SUMMARY
    )
    if not transcription.access.is_owner and not is_usable_summary(summary):
        raise Http404  # a recipient gets finished summaries only
    if not transcription.access.is_owner:
        # The name of the owner's template stays with the owner (not saved)
        summary.template = None

    # Validate format
    if format not in sharing.export_formats(transcription.access, SiteSettings.get(), 'summary'):
        raise Http404("Invalid format")

    # Import export utils
    from .export_utils import (
        generate_summary_txt, generate_summary_pdf,
        generate_summary_docx, sanitize_filename
    )

    # Generate filename
    base_name = sanitize_filename(transcription.display_filename)

    # Generate content based on format
    if format == 'txt':
        content = generate_summary_txt(summary, transcription, request=request)
        response = HttpResponse(content, content_type='text/plain; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{base_name}-summary.txt"'
    elif format == 'pdf':
        content = generate_summary_pdf(summary, transcription, request=request)
        response = HttpResponse(content.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{base_name}-summary.pdf"'
    else:  # docx
        content = generate_summary_docx(summary, transcription, request=request)
        response = HttpResponse(
            content.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )
        response['Content-Disposition'] = f'attachment; filename="{base_name}-summary.docx"'

    # Audit log
    AuditEvent.log(
        AuditEvent.EventType.EXPORT_SUMMARY,
        request=request,
        details={
            'transcription_id': str(pk),
            'summary_id': str(summary_id),
            'format': format,
            **sharing.shared_details(transcription),
        }
    )
    sharing.log_export(request, transcription, format=format, summary_id=str(summary_id))

    return response


# =============================================
# Live Recording Views
# =============================================

@login_required
def record(request):
    """Live recording page."""
    site_settings = SiteSettings.get()

    if not site_settings.live_streaming_enabled:
        messages.error(request, _('Live transcription is not enabled.'))
        return redirect('core:dashboard')

    # Build model choices for the template (only live-capable models)
    local_models = site_settings.get_live_local_model_choices()
    cloud_models = site_settings.get_live_cloud_model_choices()

    # Check if user is in secure mode (no cloud)
    is_secure = False
    if hasattr(request.user, 'profile'):
        is_secure = request.user.profile.is_transcription_secure

    return render(request, 'core/record.html', {
        'site_settings': site_settings,
        'local_models': json.dumps(local_models, cls=DjangoJSONEncoder),
        'cloud_models': json.dumps(cloud_models, cls=DjangoJSONEncoder),
        'is_secure': is_secure,
        'transcription_languages': site_settings.get_transcription_language_choices(),
        'default_language': transcription_languages.default_code(site_settings, get_language()),
    })


@ratelimit(key='user', rate='10/h', method='POST', block=True)
@require_POST
@login_required
def record_upload(request):
    """Handle upload of recorded audio after live session ends."""
    session_id = request.POST.get('session_id', '').strip()
    audio_file = request.FILES.get('audio')
    language = request.POST.get('language', 'cs')
    mode = request.POST.get('mode', 'live')
    # Only a fixed set reaches the audit log.
    if mode not in ('live', 'record', 'record_only'):
        mode = 'unknown'
    # The strategy the page had selected when there is no live session (the socket
    # never connected or the start was refused). Only a local choice is honoured:
    # a recording the user started as local never goes to cloud.
    selected_local = request.POST.get('strategy') == Transcription.Strategy.LOCAL

    if not audio_file:
        return JsonResponse({'error': _('No audio file provided')}, status=400)

    if not transcription_languages.is_enabled(language):
        language = transcription_languages.default_code()

    # Check file size (max 500 MB)
    max_size = 500 * 1024 * 1024
    if audio_file.size > max_size:
        return JsonResponse({'error': _('Recording too large (max 500 MB)')}, status=400)

    # Validate file type
    file_bytes = audio_file.read(2048)
    audio_file.seek(0)
    detected_mime = magic.from_buffer(file_bytes, mime=True)
    allowed = settings.ALLOWED_AUDIO_TYPES + settings.ALLOWED_VIDEO_TYPES + ['audio/webm', 'video/webm']
    if detected_mime not in allowed:
        return JsonResponse({'error': _('Invalid file type: %(mime)s') % {'mime': detected_mime}}, status=400)

    def method_error(language):
        # Only language_unsupported / none_available reach here: no allowed local
        # model fits. Do not name the user's default, it may be unrelated.
        error = _('The selected model does not support %(language)s. Choose another model or language.') % {
            'language': transcription_languages.label(language),
        }
        return JsonResponse({'error': error}, status=400)

    def upload_answer(transcription):
        return JsonResponse({
            'transcription_id': str(transcription.id),
            'redirect_url': reverse('core:transcription_detail', kwargs={'pk': transcription.id}),
        })

    def in_progress():
        return JsonResponse(
            {'error': _('This file is still being processed. Try again in a moment.')}, status=409)

    def replay_or_busy(session):
        """Answer for a session another request uploads or uploaded; None when it is free.

        The first answer is repeated only once that upload linked AND queued its
        job; until then its rollback may still delete the transcription.
        """
        if session.transcription_id:
            first = Transcription.objects.filter(pk=session.transcription_id).first()
            if first is not None and first.celery_task_id:
                # A retry after a lost response: store nothing and dispatch nothing.
                return upload_answer(first)
            return in_progress()
        if session.status == LiveSession.Status.UPLOADING:
            return in_progress()
        return None

    def fresh_owner():
        """The owner with the profile read from the database now.

        request.user.profile may have been loaded by middleware before the upload
        body arrived; the decisions must see the current secure mode.
        """
        from django.contrib.auth import get_user_model
        return get_user_model().objects.select_related('profile').get(pk=request.user.pk)

    def live_text_allowed(user, sess):
        """True when live text made by this session may be kept.

        A local session's text was made by the model the live engine loaded, which
        may differ from the stored key (whisperx-large-v3 loads large-v3).
        """
        if sess.strategy != Transcription.Strategy.LOCAL:
            return True
        loaded = loaded_model_name(sess.model_name)
        if loaded == sess.model_name:
            return True
        try:
            check_method(user, loaded, sess.strategy, sess.language)
        except MethodNotAllowed:
            return False
        return True

    # The browser reports a live connection that was cut off during the recording:
    # the live text has gaps, so the complete audio is transcribed instead and the
    # method is checked like for a session without live text.
    live_incomplete = request.POST.get('live_incomplete') == '1'

    def session_method(user, sess):
        """(method, replaced_default, error response) for an upload to this live session.

        With live text whose method is still allowed only diarization runs (method
        None). Otherwise a full batch job starts, so the stored method must be
        allowed now, else the record-only fallback applies. Live text made by a
        method that is no longer allowed is dropped: the whole recording is
        transcribed again instead of answering 403 (that would lose the recording).
        """
        try:
            check_method(user, sess.model_name, sess.strategy, sess.language)
            if sess.streaming_segments and not live_incomplete and live_text_allowed(user, sess):
                return None, False, None
            return Method(sess.model_name, sess.strategy), False, None
        except MethodNotAllowed:
            pass
        # A fallback never moves a local session to cloud processing.
        try:
            if sess.strategy == Transcription.Strategy.CLOUD:
                fallback = resolve_method(
                    user, language=sess.language, language_fallback=True)
            else:
                fallback = resolve_method(
                    user, strategy='local', language=sess.language)
        except MethodNotAllowed:
            return None, False, method_error(sess.language)
        return fallback, True, None

    def secure_mode_error(user, strategy):
        if hasattr(user, 'profile') and user.profile.is_transcription_secure:
            if strategy == 'cloud_fast':
                return JsonResponse(
                    {'error': _('Cloud processing is disabled in secure mode')}, status=403)
        return None

    # Get or create LiveSession
    from core.models import LiveSession
    session = None
    method = None
    replaced_default = False
    if session_id:
        try:
            session = LiveSession.objects.get(id=session_id, owner=request.user)
        except (LiveSession.DoesNotExist, ValidationError):
            return JsonResponse({'error': _('Session not found')}, status=404)
        answer = replay_or_busy(session)
        if answer is not None:
            return answer
        # Pre-check, so a refused upload claims nothing; decided again after the
        # claim from the claimed row and a freshly read profile (that one decides).
        method, replaced_default, error = session_method(request.user, session)
        if error is not None:
            return error
    else:
        # Record-only mode -- no WebSocket session was created.
        # The user's defaults, or an allowed local model when they cannot be used;
        # a local selection on the page stays local.
        owner = fresh_owner()
        try:
            if selected_local:
                method = resolve_method(owner, strategy='local', language=language)
            else:
                method = resolve_method(owner, language=language, language_fallback=True)
        except MethodNotAllowed:
            return method_error(language)
        replaced_default = method.replaced_default
        session = LiveSession.objects.create(
            owner=request.user,
            status='stopped',
            strategy=method.strategy,
            model_name=method.model,
            language=language,
        )

    # Enforce secure mode
    strategy = method.strategy if method else session.strategy
    error = secure_mode_error(request.user, strategy)
    if error is not None:
        return error

    # Claim the session before storing anything: one conditional UPDATE, so of two
    # overlapping requests only one proceeds (also on SQLite, where
    # select_for_update is a no-op). The claim is the status 'uploading'.
    with transaction.atomic():
        locked = LiveSession.objects.select_for_update().get(pk=session.pk)
        claimed = LiveSession.objects.filter(
            pk=session.pk, transcription__isnull=True,
        ).exclude(status=LiveSession.Status.UPLOADING).update(status=LiveSession.Status.UPLOADING)
    if not claimed:
        locked.refresh_from_db()
        return replay_or_busy(locked) or in_progress()
    previous_status = locked.status
    previous_duration = locked.audio_duration_seconds
    session = locked
    session.status = LiveSession.Status.UPLOADING

    def release_claim():
        # Never back to 'active': the consumer's writes are conditional on 'active'
        # and the claim made them no-ops, so nothing would ever stop that row again.
        restore = (LiveSession.Status.STOPPED if previous_status == LiveSession.Status.ACTIVE
                   else previous_status)
        LiveSession.objects.filter(
            pk=session.pk, transcription__isnull=True, status=LiveSession.Status.UPLOADING,
        ).update(status=restore)

    if session_id:
        # Decide the method from the claimed row, the same row whose live text picks
        # the live or batch path below (the live text may have changed since the
        # pre-check), with the owner's profile read now. Any failure releases the claim.
        try:
            owner = fresh_owner()
            method, replaced_default, error = session_method(owner, session)
            strategy = method.strategy if method else session.strategy
            error = error or secure_mode_error(owner, strategy)
        except Exception:
            release_claim()
            raise
        if error is not None:
            release_claim()
            return error

    try:
        # Detect duration via ffprobe
        duration = None
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix='.webm', delete=False) as tmp:
                for chunk in audio_file.chunks():
                    tmp.write(chunk)
                tmp_path = tmp.name
            audio_file.seek(0)
            result = subprocess.run(
                ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
                 '-of', 'default=noprint_wrappers=1:nokey=1', tmp_path],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0 and result.stdout.strip():
                duration = int(float(result.stdout.strip()))
        except Exception:
            pass
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)

        # Create MediaFile
        ext = '.mp4' if 'mp4' in detected_mime else '.webm'
        filename = f'recording_{str(session.id)[:8]}{ext}'
        media_file = MediaFile.objects.create(
            owner=request.user,
            file=audio_file,
            original_filename=filename,
            mime_type=detected_mime,
            file_size=audio_file.size,
            duration_seconds=duration,
            source='recording',
        )

        # Build transcription fields
        # Flags below change these segments in place; keep the stored ones for a rollback.
        previous_segments = copy.deepcopy(session.streaming_segments)
        # A batch method (method set) never keeps live text, see session_method
        # (also the case for live text the browser reported as incomplete).
        streaming_segments = (session.streaming_segments or []) if method is None else []

        # Parse pending flag timestamps from frontend and assign to nearest segments
        pending_flag_timestamps_raw = request.POST.get('pending_flag_timestamps', '[]')
        try:
            pending_flag_timestamps = json.loads(pending_flag_timestamps_raw)
            if not isinstance(pending_flag_timestamps, list):
                pending_flag_timestamps = []
        except (ValueError, TypeError):
            pending_flag_timestamps = []

        if pending_flag_timestamps and streaming_segments:
            for ts in pending_flag_timestamps:
                try:
                    ts_float = float(ts)
                except (ValueError, TypeError):
                    continue
                nearest_idx = min(
                    range(len(streaming_segments)),
                    key=lambda i: abs(streaming_segments[i].get('start', 0) - ts_float)
                )
                streaming_segments[nearest_idx]['flagged'] = True

        initial_text = ' '.join(seg.get('text', '') for seg in streaming_segments) if streaming_segments else ''

        has_live_segments = bool(streaming_segments)
        transcription = Transcription.objects.create(
            media_file=media_file,
            owner=request.user,
            is_live=True,
            live_session_id=session.id,
            language=session.language,
            whisper_model=method.model if method else (session.model_name or ''),
            processing_strategy=strategy,
            text=initial_text,
            segments=streaming_segments,
            status='completed' if has_live_segments else 'pending',
            completed_at=timezone.now() if has_live_segments else None,
            diarization_pending=has_live_segments,
        )

        # Tags first so automation triggers see them when the task completes
        created_tags = attach_tags_from_string(transcription, request.user, request.POST.get('tags', ''))

        # Link the session (before dispatch: the live task finds the session by its
        # transcription). Conditional, so a session linked meanwhile is never taken over.
        linked = LiveSession.objects.filter(pk=session.pk, transcription__isnull=True).update(
            transcription=transcription,
            status=LiveSession.Status.UPLOADING,
            audio_duration_seconds=duration,
            streaming_segments=streaming_segments,
        )
    except Exception:
        release_claim()
        raise

    def discard_own():
        # Drop what this request stored: transcription, media (with its file), new tags.
        transcription.delete()
        if media_file.file:
            media_file.file.delete(save=False)
        media_file.delete()
        for tag in created_tags:
            if tag.is_orphan():
                tag.delete()

    if not linked:
        discard_own()
        return in_progress()
    session.transcription = transcription
    session.audio_duration_seconds = duration

    # Trigger appropriate Celery task
    try:
        if streaming_segments:
            # Live mode: segments already exist, only need diarization
            from core.tasks import post_process_live_recording
            task = post_process_live_recording.delay(str(transcription.id))
        else:
            # Record-only mode: need full transcription
            from core.tasks import transcribe_audio
            task = transcribe_audio.delay(str(transcription.id))
    except Exception as exc:
        # The job never reached the queue (broker down...). Unlink the session first
        # (deleting the transcription would cascade to it and its live text) - only
        # while it is still linked to this request's transcription - which also
        # releases the claim; drop what this request stored; let the browser retry.
        # The log names ids and the exception class only (the message may carry
        # connection details).
        logger.error("Could not queue recording %s of session %s: %s",
                     transcription.id, session.id, type(exc).__name__)
        # Never back to 'active': the recording has ended, and a 'stopped' the consumer
        # wrote after the claim must not be undone (an active session blocks a new one).
        # No status condition here: a session still linked to this transcription must
        # be unlinked, or deleting the transcription below would cascade to it.
        restore_status = (LiveSession.Status.STOPPED if previous_status == LiveSession.Status.ACTIVE
                          else previous_status)
        LiveSession.objects.filter(pk=session.pk, transcription=transcription).update(
            transcription=None,
            status=restore_status,
            audio_duration_seconds=previous_duration,
            streaming_segments=previous_segments,
        )
        discard_own()
        if not session_id:
            session.delete()  # created by this request for a record-only upload
        return JsonResponse(
            {'error': _('The transcription could not be queued. Try again in a moment.')},
            status=503)
    transcription.celery_task_id = task.id
    transcription.save(update_fields=['celery_task_id'])

    # Audit log
    details = {
        'filename': filename,
        'file_size': audio_file.size,
        'mime_type': detected_mime,
        'source': 'recording',
        'mode': mode,
        'session_id': str(session.id),
        'transcription_id': str(transcription.id),
    }
    if replaced_default:
        details['replaced_default'] = True
    AuditEvent.log(AuditEvent.EventType.UPLOAD_FILE, request=request, details=details)

    return upload_answer(transcription)


# ---------------------------------------------------------------------------
# Tag management
# ---------------------------------------------------------------------------


@login_required
@require_POST
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def transcription_add_tag(request, pk):
    """Add a tag to a transcription. Creates the tag if it doesn't exist."""
    transcription = get_transcription_or_404(request.user, pk, 'manage_tags')
    name = request.POST.get('name', '').strip().lower()[:50]
    if not name:
        return HttpResponse(status=400)

    with transaction.atomic():
        _locked_for(request.user, pk, 'manage_tags')
        tag, _ = Tag.objects.get_or_create(name=name, owner=request.user)
        transcription.tags.add(tag)

    AuditEvent.log(AuditEvent.EventType.TAG_ADD, request=request,
                   details={'tag': name, 'transcription_id': str(pk)})

    return render(request, 'core/partials/tag_list.html', {
        'transcription': transcription,
        'tags': transcription.tags.all(),
    })


@login_required
@require_POST
@ratelimit(key='user', rate='30/m', method='POST', block=True)
def transcription_remove_tag(request, pk):
    """Remove a tag from a transcription."""
    transcription = get_transcription_or_404(request.user, pk, 'manage_tags')
    tag_id = request.POST.get('tag_id')
    if not tag_id:
        return HttpResponse(status=400)

    tag = get_object_or_404(Tag, pk=tag_id, owner=request.user)
    with transaction.atomic():
        _locked_for(request.user, pk, 'manage_tags')
        transcription.tags.remove(tag)

    AuditEvent.log(AuditEvent.EventType.TAG_REMOVE, request=request,
                   details={'tag': tag.name, 'transcription_id': str(pk)})

    # Delete orphan tags (no transcriptions and no automation conditions left)
    if tag.is_orphan():
        tag.delete()

    return render(request, 'core/partials/tag_list.html', {
        'transcription': transcription,
        'tags': transcription.tags.all(),
    })


@login_required
@ratelimit(key='user', rate='60/m', method='GET', block=True)
def tag_autocomplete(request):
    """JSON autocomplete for user's tags."""
    q = request.GET.get('q', '').strip().lower()
    if len(q) < 1:
        return JsonResponse([], safe=False)

    tags = Tag.objects.filter(
        owner=request.user,
        name__istartswith=q
    ).values_list('name', flat=True)[:10]

    return JsonResponse(list(tags), safe=False)


# ---------------------------------------------------------------------------
# User Manual
# ---------------------------------------------------------------------------

import mimetypes
from pathlib import Path as _Path

from csp.constants import SELF, UNSAFE_INLINE
from csp.decorators import csp_replace


# Languages the manual is built in besides the default (Czech) one. Each lives
# in its own sub-directory of the MkDocs build (user_manual/mkdocs.yml).
MANUAL_EXTRA_LANGUAGES = ('en',)


def _manual_roots():
    # STATIC_ROOT = production (after collectstatic), STATICFILES_DIRS = dev
    roots = [_Path(settings.STATIC_ROOT) / 'user_manual']
    for static_dir in settings.STATICFILES_DIRS:
        roots.append(_Path(static_dir) / 'user_manual')
    return roots


def _find_manual_file(relative_path):
    """Return the built manual file for a path, or None.

    A directory resolves to its index.html.
    """
    for root in _manual_roots():
        file_path = root / relative_path
        if file_path.is_dir():
            file_path = file_path / 'index.html'
        if file_path.is_file():
            return file_path
    return None


def _is_manual_directory(relative_path):
    return any((root / relative_path).is_dir() for root in _manual_roots())


def _legacy_manual_path(relative_path):
    """Map a page address from before the user/admin split to the new one.

    The manual used to be flat (record.html, en/record.html); the same pages
    now live in user/ with directory addresses (user/record/).
    """
    if not relative_path.endswith('.html'):
        return None
    parts = relative_path[:-len('.html')].split('/')
    prefix = ''
    if parts[0] in MANUAL_EXTRA_LANGUAGES:
        prefix = f'{parts[0]}/'
        parts = parts[1:]
    if len(parts) != 1:
        return None
    target = f'{prefix}user/{parts[0]}/'
    return target if _find_manual_file(target) else None


@csp_replace({"script-src": [SELF, UNSAFE_INLINE]})
def user_manual(request, path=''):
    """Serve MkDocs-built manual files. Public access.

    The manual is Czech at the root and English under en/. A request for the
    bare /manual/ goes to the manual in the visitor's language (saved profile
    language or browser preference); every explicit path is served as is, so
    the language switcher inside the manual always wins.

    Pages have directory addresses (user/record/); a directory requested
    without the trailing slash is redirected to it so relative links resolve.

    MkDocs Material embeds nonce-less inline scripts (__md_scope etc.) that
    the site-wide CSP would block — breaking search. The manual is static,
    self-authored content, so inline scripts are allowed for this view only.
    """
    safe_path = _Path(path).as_posix().lstrip('/') if path else ''
    if '..' in safe_path:
        raise Http404

    manual_root = reverse('user_manual')

    if not path:
        language = (translation.get_language() or '').split('-')[0]
        if language in MANUAL_EXTRA_LANGUAGES and _find_manual_file(f'{language}/index.html'):
            return redirect(f'{manual_root}{language}/')

    if path and not path.endswith('/') and _is_manual_directory(safe_path):
        return redirect(f'{manual_root}{safe_path}/', permanent=True)

    file_path = _find_manual_file(safe_path)
    if file_path is None:
        legacy_target = _legacy_manual_path(safe_path)
        if legacy_target is None:
            raise Http404
        return redirect(f'{manual_root}{legacy_target}', permanent=True)

    content_type, _encoding = mimetypes.guess_type(str(file_path))
    return FileResponse(
        open(file_path, 'rb'),
        content_type=content_type or 'application/octet-stream',
    )


# ---------------------------------------------------------------------------
# Language switcher
# ---------------------------------------------------------------------------

from django.views.i18n import set_language as django_set_language


def set_language(request):
    """Custom set_language that also persists choice to UserProfile."""
    response = django_set_language(request)
    if request.method == 'POST' and request.user.is_authenticated:
        lang = request.POST.get('language', '')
        if lang:
            try:
                request.user.profile.language = lang
                request.user.profile.save(update_fields=['language'])
            except Exception:
                pass
    return response

import magic
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from django.db.models import Q
import json
from django.conf import settings

from django.core.files.base import ContentFile

from .models import MediaFile, Transcription
from .forms import UploadForm
from .utils import check_whisper_configuration, is_whisper_model_available, download_file_from_url


@login_required
def dashboard(request):
    """Main dashboard with processing queue, recent items, and stats."""
    from django.db.models import Sum
    from django.utils import timezone

    user_transcriptions = Transcription.objects.filter(
        media_file__owner=request.user
    ).select_related('media_file')

    # Active processing (pending + processing)
    processing = user_transcriptions.filter(
        status__in=['pending', 'processing']
    ).order_by('created_at')

    # Recent completed/failed (last 5)
    recent = user_transcriptions.filter(
        status__in=['completed', 'failed', 'cancelled']
    ).order_by('-completed_at')[:5]

    # Statistics
    now = timezone.now()
    this_month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    total_duration = user_transcriptions.aggregate(
        total=Sum('media_file__duration_seconds')
    )['total'] or 0

    this_month = user_transcriptions.filter(created_at__gte=this_month_start)
    this_month_duration = this_month.aggregate(
        total=Sum('media_file__duration_seconds')
    )['total'] or 0

    stats = {
        'total_count': user_transcriptions.count(),
        'total_duration_minutes': total_duration // 60,
        'this_month_count': this_month.count(),
        'this_month_duration_minutes': this_month_duration // 60,
    }

    return render(request, 'core/dashboard.html', {
        'processing': processing,
        'recent': recent,
        'stats': stats,
    })


@login_required
def dashboard_processing(request):
    """HTMX endpoint for processing queue on dashboard."""
    processing = Transcription.objects.filter(
        media_file__owner=request.user,
        status__in=['pending', 'processing']
    ).select_related('media_file').order_by('created_at')

    return render(request, 'core/partials/dashboard_processing.html', {
        'processing': processing,
    })


def render_upload_error(request, error_message, form=None, whisper_status=None, **extra_context):
    """
    Render upload error, handling HTMX requests properly.
    For HTMX requests, returns just the error partial.
    For regular requests, renders the full page with error message.
    """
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
    }
    context.update(extra_context)
    return render(request, 'core/upload.html', context)


@login_required
def upload(request):
    """Handle file upload or URL download."""
    # Check Whisper configuration
    whisper_status = check_whisper_configuration()

    if request.method == 'POST':
        form = UploadForm(request.POST, request.FILES)
        if form.is_valid():
            language = form.cleaned_data['language']
            whisper_model = form.cleaned_data['whisper_model']
            uploaded_file = form.cleaned_data.get('file')
            url = form.cleaned_data.get('url')

            # Check if selected model is available
            if not is_whisper_model_available(whisper_model):
                error_msg = (
                    f'Model "{whisper_model}" is not available. '
                    f'Available models: {", ".join(whisper_status["available_models"]) or "none"}. '
                    f'Run: python scripts/download_models.py {whisper_model}'
                )
                return render_upload_error(request, error_msg, form, whisper_status)

            # Handle URL download
            if url:
                # Get Microsoft token from session if available
                microsoft_token = request.session.get('microsoft_access_token')

                download_result = download_file_from_url(url, microsoft_token=microsoft_token)

                if not download_result['success']:
                    # If SharePoint link needs authentication, show login option
                    if download_result.get('needs_auth') and download_result.get('is_sharepoint'):
                        from .sharepoint import is_azure_ad_configured
                        error_msg = (
                            'This SharePoint link requires authentication. '
                            'Please change the sharing settings to "Anyone with the link" or download the file manually.'
                        )
                        return render_upload_error(request, error_msg, form, whisper_status)

                    return render_upload_error(request, download_result['error'], form, whisper_status)

                # Create a file-like object from downloaded content
                filename = download_result['filename']
                content = download_result['content']
                mime_type = download_result['mime_type']
                file_size = download_result['file_size']

                # Content was already validated by download_file_from_url
                detected_mime = mime_type

                # Create MediaFile with downloaded content
                media_file = MediaFile(
                    owner=request.user,
                    original_filename=filename,
                    mime_type=detected_mime,
                    file_size=file_size,
                )
                media_file.file.save(filename, ContentFile(content), save=True)

            # Handle file upload
            else:
                # Validate file content using shared validation function
                from .utils import validate_content_is_media
                file_content = uploaded_file.read(4096)
                uploaded_file.seek(0)

                validation = validate_content_is_media(file_content)
                if not validation['valid']:
                    return render_upload_error(request, validation['error'], form, whisper_status)

                mime_type = validation['mime_type']

                # Create MediaFile
                media_file = MediaFile.objects.create(
                    owner=request.user,
                    file=uploaded_file,
                    original_filename=uploaded_file.name,
                    mime_type=mime_type,
                    file_size=uploaded_file.size,
                )

            # Determine Strategy
            strategy = Transcription.Strategy.LOCAL
            if whisper_model in [Transcription.WhisperModel.OPENAI, Transcription.WhisperModel.GOOGLE]:
                strategy = Transcription.Strategy.CLOUD

            # Create Transcription
            transcription = Transcription.objects.create(
                media_file=media_file,
                language=language,
                whisper_model=whisper_model,
                processing_strategy=strategy
            )

            # Trigger Celery transcription task
            from .tasks import transcribe_audio
            task = transcribe_audio.delay(str(transcription.id))
            transcription.celery_task_id = task.id
            transcription.save(update_fields=['celery_task_id'])

            source = 'downloaded from URL' if url else 'uploaded'
            messages.success(request, f'File {source}! Transcription started.')

            # If it's an HTMX request, we need to send HX-Redirect header
            if request.headers.get('HX-Request'):
                response = HttpResponse()
                response['HX-Redirect'] = f"/transcriptions/{transcription.id}/"
                return response

            return redirect('core:transcription_detail', pk=transcription.id)
    else:
        form = UploadForm()

    return render(request, 'core/upload.html', {
        'form': form,
        'whisper_status': whisper_status,
    })


@login_required
def transcription_list(request):
    """List all transcriptions for the current user."""
    transcriptions = Transcription.objects.filter(
        media_file__owner=request.user
    ).select_related('media_file')

    # Filter by status
    status = request.GET.get('status')
    if status in ['pending', 'processing', 'completed', 'failed', 'cancelled']:
        transcriptions = transcriptions.filter(status=status)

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

    return render(request, 'core/transcription_list.html', {
        'transcriptions': transcriptions,
    })


@login_required
def transcription_detail(request, pk):
    """Show transcription detail."""
    transcription = get_object_or_404(
        Transcription.objects.select_related('media_file'),
        pk=pk,
        media_file__owner=request.user
    )

    return render(request, 'core/transcription_detail.html', {
        'transcription': transcription,
    })


@login_required
def transcription_delete(request, pk):
    """Delete a transcription."""
    transcription = get_object_or_404(
        Transcription,
        pk=pk,
        media_file__owner=request.user
    )

    if request.method == 'POST':
        filename = transcription.media_file.original_filename
        transcription.media_file.file.delete()  # Delete the file
        transcription.media_file.delete()  # This also deletes transcription (CASCADE)
        messages.success(request, f'Deleted: {filename}')
        return redirect('core:transcription_list')

    return render(request, 'core/transcription_confirm_delete.html', {
        'transcription': transcription,
    })


@login_required
def transcription_status(request, pk):
    """Return transcription status (for HTMX polling)."""
    transcription = get_object_or_404(
        Transcription,
        pk=pk,
        media_file__owner=request.user
    )

    response = render(request, 'core/partials/transcription_status.html', {
        'transcription': transcription,
    })

    # If completed or failed, tell HTMX to refresh the full page to show results
    if transcription.status in ['completed', 'failed']:
        response['HX-Refresh'] = 'true'

    return response


@login_required
def transcription_edit(request, pk):
    """Edit transcription page."""
    transcription = get_object_or_404(
        Transcription.objects.select_related('media_file'),
        pk=pk,
        media_file__owner=request.user
    )

    if transcription.status != 'completed':
        messages.error(request, 'Only completed transcriptions can be edited.')
        return redirect('core:transcription_detail', pk=pk)

    return render(request, 'core/transcription_edit.html', {
        'transcription': transcription,
    })


@login_required
@require_POST
def transcription_save(request, pk):
    """Save transcription changes (HTMX endpoint)."""
    transcription = get_object_or_404(
        Transcription,
        pk=pk,
        media_file__owner=request.user
    )

    if transcription.status != 'completed':
        return HttpResponse('Only completed transcriptions can be edited.', status=400)

    # Check if it's a segment update or full text update
    segment_index = request.POST.get('segment_index')

    if segment_index is not None:
        # Update single segment
        try:
            idx = int(segment_index)
            new_text = request.POST.get('text', '').strip()
            if 0 <= idx < len(transcription.segments):
                transcription.segments[idx]['text'] = new_text
                transcription.save(update_fields=['segments'])
                # Update full text from all segments
                transcription.text = ' '.join(s['text'] for s in transcription.segments)
                transcription.save(update_fields=['text'])
                return render(request, 'core/partials/segment_item.html', {
                    'segment': transcription.segments[idx],
                    'index': idx,
                    'transcription': transcription,
                })
        except (ValueError, IndexError):
            return HttpResponse('Invalid segment index.', status=400)
    else:
        # Update full text
        new_text = request.POST.get('text', '').strip()
        if new_text:
            transcription.text = new_text
            transcription.save(update_fields=['text'])
            messages.success(request, 'Transcription saved.')
            return HttpResponse(status=200, headers={'HX-Redirect': request.build_absolute_uri()})

    return HttpResponse('No changes made.', status=400)


@login_required
@require_POST
def transcription_cancel(request, pk):
    """Cancel a pending or processing transcription."""
    transcription = get_object_or_404(
        Transcription,
        pk=pk,
        media_file__owner=request.user
    )

    if transcription.status not in ['pending', 'processing']:
        messages.error(request, 'Only pending or processing transcriptions can be cancelled.')
        return redirect('core:transcription_detail', pk=pk)

    transcription.cancel()
    messages.success(request, 'Transcription cancelled.')
    return redirect('core:transcription_detail', pk=pk)

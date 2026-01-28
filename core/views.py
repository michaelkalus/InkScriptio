import magic
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from django.db.models import Q
import json
from django.conf import settings

from .models import MediaFile, Transcription
from .forms import UploadForm
from .utils import check_whisper_configuration, is_whisper_model_available


@login_required
def dashboard(request):
    """Main dashboard showing recent transcriptions."""
    transcriptions = Transcription.objects.filter(
        media_file__owner=request.user
    ).select_related('media_file')[:10]

    return render(request, 'core/dashboard.html', {
        'transcriptions': transcriptions,
    })


@login_required
def upload(request):
    """Handle file upload."""
    # Check Whisper configuration
    whisper_status = check_whisper_configuration()

    if request.method == 'POST':
        form = UploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded_file = request.FILES['file']
            language = form.cleaned_data['language']
            whisper_model = form.cleaned_data['whisper_model']

            # Check if selected model is available
            if not is_whisper_model_available(whisper_model):
                messages.error(
                    request,
                    f'Model "{whisper_model}" is not available. '
                    f'Available models: {", ".join(whisper_status["available_models"]) or "none"}. '
                    f'Run: python scripts/download_models.py {whisper_model}'
                )
                return render(request, 'core/upload.html', {
                    'form': form,
                    'whisper_status': whisper_status,
                })

            # Detect MIME type
            mime = magic.Magic(mime=True)
            mime_type = mime.from_buffer(uploaded_file.read(2048))
            uploaded_file.seek(0)

            # Validate MIME type
            allowed_types = settings.ALLOWED_AUDIO_TYPES + settings.ALLOWED_VIDEO_TYPES
            if mime_type not in allowed_types:
                messages.error(request, f'Unsupported file type: {mime_type}')
                return render(request, 'core/upload.html', {
                    'form': form,
                    'whisper_status': whisper_status,
                })

            # Create MediaFile
            media_file = MediaFile.objects.create(
                owner=request.user,
                file=uploaded_file,
                original_filename=uploaded_file.name,
                mime_type=mime_type,
                file_size=uploaded_file.size,
            )

            # Get audio/video duration for time estimation
            from .tasks import get_audio_duration
            duration = get_audio_duration(media_file.file.path)
            if duration > 0:
                media_file.duration_seconds = int(duration)
                media_file.save(update_fields=['duration_seconds'])

            # Create Transcription
            transcription = Transcription.objects.create(
                media_file=media_file,
                language=language,
                whisper_model=whisper_model,
            )

            # Trigger Celery transcription task
            from .tasks import transcribe_audio
            task = transcribe_audio.delay(str(transcription.id))
            transcription.celery_task_id = task.id
            transcription.save(update_fields=['celery_task_id'])

            messages.success(request, 'File uploaded! Transcription started.')
            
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

import magic
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse
from django.conf import settings

from .models import MediaFile, Transcription
from .forms import UploadForm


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
    if request.method == 'POST':
        form = UploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded_file = request.FILES['file']
            language = form.cleaned_data['language']
            whisper_model = form.cleaned_data['whisper_model']

            # Detect MIME type
            mime = magic.Magic(mime=True)
            mime_type = mime.from_buffer(uploaded_file.read(2048))
            uploaded_file.seek(0)

            # Validate MIME type
            allowed_types = settings.ALLOWED_AUDIO_TYPES + settings.ALLOWED_VIDEO_TYPES
            if mime_type not in allowed_types:
                messages.error(request, f'Unsupported file type: {mime_type}')
                return render(request, 'core/upload.html', {'form': form})

            # Create MediaFile
            media_file = MediaFile.objects.create(
                owner=request.user,
                file=uploaded_file,
                original_filename=uploaded_file.name,
                mime_type=mime_type,
                file_size=uploaded_file.size,
            )

            # Create Transcription
            transcription = Transcription.objects.create(
                media_file=media_file,
                language=language,
                whisper_model=whisper_model,
            )

            # Trigger Celery transcription task
            from .tasks import transcribe_audio
            transcribe_audio.delay(str(transcription.id))

            messages.success(request, 'File uploaded! Transcription started.')
            return redirect('core:transcription_detail', pk=transcription.id)
    else:
        form = UploadForm()

    return render(request, 'core/upload.html', {'form': form})


@login_required
def transcription_list(request):
    """List all transcriptions for the current user."""
    transcriptions = Transcription.objects.filter(
        media_file__owner=request.user
    ).select_related('media_file')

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

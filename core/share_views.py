"""Pages of sharing: the owner's sharing page, the recipient's list and leaving."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST
from django_ratelimit.decorators import ratelimit

from . import sharing
from .access import get_transcription_or_404
from .models import Share, SiteSettings, Transcription


def _require_sharing(user):
    """Sharing pages do not exist for an account that cannot share."""
    if not sharing.can_share(user):
        raise Http404


def _flags(request):
    return {
        'include_summary': request.POST.get('include_summary') == '1',
        'include_audio': request.POST.get('include_audio') == '1',
    }


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
def transcription_shares(request, pk):
    """The owner's page: who the transcription is shared with, and sharing it."""
    transcription = get_transcription_or_404(request.user, pk, 'share')
    _require_sharing(request.user)
    site = SiteSettings.get()

    if request.method == 'POST':
        recipient = sharing.resolve_recipient(request.user, request.POST.get('email'))
        try:
            sharing.share_with(
                transcription, request.user, recipient, request.POST.get('role', ''),
                request=request, **_flags(request))
            messages.success(request, _('Shared with %(name)s.') % {
                'name': sharing.display_name(recipient)})
        except sharing.ShareError as error:
            messages.error(request, error.message)
        return redirect('core:transcription_shares', pk=pk)

    shares = (Share.objects.active().filter(transcription=transcription, scope=Share.Scope.USER)
              .select_related('recipient', 'recipient__profile'))
    usable = set(sharing.eligible_recipient_ids(request.user, [s.recipient_id for s in shares]))
    rows = [{
        'share': share,
        'name': sharing.display_name(share.recipient),
        'email': share.recipient.email,
        # Kept, but gives no access right now (account deactivated or moved out)
        'suspended': share.recipient_id not in usable,
    } for share in shares]
    return render(request, 'core/transcription_shares.html', {
        'transcription': transcription,
        'rows': rows,
        'editor_allowed': site.sharing_max_role == 'editor',
        'directory_lookup': site.sharing_recipient_lookup == 'directory',
        'shareable': transcription.status == Transcription.Status.COMPLETED,
    })


def _own_share(request, pk, share_id):
    transcription = get_transcription_or_404(request.user, pk, 'share')
    _require_sharing(request.user)
    return get_object_or_404(Share.objects.active(), pk=share_id, transcription=transcription)


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def share_update(request, pk, share_id):
    share = _own_share(request, pk, share_id)
    try:
        sharing.update_share(
            share, request.user, request.POST.get('role', ''), request=request, **_flags(request))
        messages.success(request, _('Sharing was changed.'))
    except sharing.ShareError as error:
        messages.error(request, error.message)
    except Share.DoesNotExist:
        raise Http404
    return redirect('core:transcription_shares', pk=pk)


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def share_revoke(request, pk, share_id):
    share = _own_share(request, pk, share_id)
    sharing.revoke(share, request.user, request=request)
    messages.success(request, _('Sharing was ended.'))
    return redirect('core:transcription_shares', pk=pk)


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def share_leave(request, pk):
    """The recipient removes a shared transcription from their list."""
    transcription = get_transcription_or_404(request.user, pk, 'view')
    share = transcription.access.share
    if share is None:
        raise Http404  # the owner has nothing to leave
    sharing.leave(share, request.user, request=request)
    messages.success(request, _('The transcription was removed from your list.'))
    return redirect('core:shared_with_me')


@ratelimit(key='user', rate='30/m', method=ratelimit.ALL, block=True)
@login_required
@require_GET
def share_recipients(request):
    """Suggestions for the recipient field (empty unless the administrator allows the directory)."""
    return JsonResponse({'results': sharing.find_recipients(request.user, request.GET.get('q', ''))})


@login_required
def shared_with_me(request):
    """Transcriptions other people share with the user."""
    _require_sharing(request.user)
    shares = {s.transcription_id: s for s in Share.objects.usable_by(request.user)}
    transcriptions = (Transcription.objects.visible().shared_with(request.user)
                      .select_related('media_file', 'owner', 'owner__profile').order_by('-created_at'))
    search = (request.GET.get('search') or '').strip()
    if search:
        transcriptions = transcriptions.filter(
            Q(title__icontains=search) | Q(media_file__original_filename__icontains=search)
            | Q(text__icontains=search))
    paginator = Paginator(transcriptions, 20)
    page_obj = paginator.get_page(request.GET.get('page', 1))
    for t in page_obj:
        t.shared_by = sharing.display_name(t.owner)
        t.share_role = shares[t.pk].get_role_display() if t.pk in shares else ''
    return render(request, 'core/shared_with_me.html', {
        'transcriptions': page_obj,
        'page_obj': page_obj,
        'total_count': paginator.count,
        'search': search,
    })

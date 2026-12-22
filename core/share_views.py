"""Pages of sharing: the owner's sharing page, the recipient's list and leaving."""
import datetime
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_ratelimit.decorators import ratelimit

from . import sharing
from .access import Role, combine, get_transcription_or_404, role_cap
from .models import Share, SiteSettings, Transcription


def _require_sharing(user):
    """Sharing pages do not exist for an account that cannot share."""
    if not sharing.can_share(user):
        raise Http404


def _extent(request):
    """Role-independent part of a share from the posted form. Raises ShareError."""
    return {
        'include_summary': request.POST.get('include_summary') == '1',
        'include_audio': request.POST.get('include_audio') == '1',
        'allow_export': request.POST.get('allow_export') == '1',
        'expires_at': sharing.parse_expiry(request.POST.get('expires')),
    }


def _role_options(cap):
    labels = [
        (Role.VIEWER, 'viewer', _('Viewer (read only)')),
        (Role.EDITOR, 'editor', _('Editor (may correct the text)')),
        (Role.MANAGER, 'manager', _('Manager (may also share it further)')),
    ]
    return [(value, label) for role, value, label in labels if role <= cap]


def _expiry_date(share):
    """The last day of a share, as the date input shows it ('' = no end)."""
    if share is None or share.expires_at is None:
        return ''
    last_moment = share.expires_at - datetime.timedelta(seconds=1)
    return timezone.localtime(last_moment).date().isoformat()


def _link_address(request, token):
    """Address of a link. The token is in the fragment: browsers do not send it
    to the server, so it stays out of access logs, the Referer header and the
    address the sign-in page returns to."""
    return request.build_absolute_uri(reverse('core:share_join')) + '#' + token


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
def transcription_shares(request, pk):
    """Who the transcription is shared with, and sharing it (the owner or a manager)."""
    transcription = get_transcription_or_404(request.user, pk, 'share')
    _require_sharing(request.user)
    site = SiteSettings.get()
    is_owner = transcription.access.is_owner

    if request.method == 'POST':
        recipient = sharing.resolve_recipient(transcription.owner, request.POST.get('email'))
        try:
            sharing.share_with(
                transcription, request.user, recipient, request.POST.get('role', ''),
                request=request, **_extent(request))
            messages.success(request, _('Shared with %(name)s.') % {
                'name': sharing.display_name(recipient)})
        except sharing.ShareError as error:
            messages.error(request, error.message)
        return redirect('core:transcription_shares', pk=pk)
    return _shares_page(request, transcription)


def _shares_page(request, transcription, link_url=''):
    site = SiteSettings.get()
    is_owner = transcription.access.is_owner
    pk = transcription.pk
    shares = (Share.objects.active().filter(transcription=transcription, scope=Share.Scope.USER)
              .exclude(recipient=request.user)
              .select_related('recipient', 'recipient__profile'))
    usable = set(sharing.eligible_recipient_ids(transcription.owner, [s.recipient_id for s in shares]))
    user_roles = _role_options(role_cap(Share.Scope.USER, site))
    rows = [{
        'share': share,
        'name': sharing.display_name(share.recipient),
        'email': share.recipient.email,
        # Kept, but gives no access right now (account deactivated or moved out)
        'suspended': share.recipient_id not in usable,
        'expires': _expiry_date(share),
        'roles': _with_current(user_roles, share),
    } for share in shares]

    # Shares for groups are the owner's business, like the link
    groups_enabled = is_owner and site.sharing_groups_enabled
    group_roles = _role_options(role_cap(Share.Scope.GROUP, site))
    if is_owner:
        for share in (Share.objects.active().filter(transcription=transcription, scope=Share.Scope.GROUP)
                      .select_related('group')):
            rows.append({
                'share': share,
                'name': share.group.name,
                'is_group': True,
                'suspended': not groups_enabled,
                'expires': _expiry_date(share),
                'roles': _with_current(group_roles, share),
            })
    groups = list(sharing.shareable_groups(request.user, site)) if groups_enabled else []

    link = sharing.org_link(transcription) if is_owner else None
    links_enabled = is_owner and site.sharing_org_links_enabled
    link_roles = _role_options(role_cap(Share.Scope.ORG, site))
    default_expiry = sharing.default_expiry_date(site)
    latest = sharing.latest_expiry(site)
    # A manager passes on no more than their own personal share has
    grant = transcription.access if is_owner else Share.objects.usable_by(request.user).filter(
        transcription=transcription, scope=Share.Scope.USER, recipient=request.user).first()
    if grant is None:
        raise PermissionDenied
    own_end = None if is_owner else grant.expires_at
    if own_end is not None:
        latest = min(latest, own_end) if latest else own_end
        own_day = timezone.localtime(own_end - datetime.timedelta(seconds=1)).date()
        default_expiry = min(default_expiry, own_day) if default_expiry else own_day
    return render(request, 'core/transcription_shares.html', {
        'transcription': transcription,
        'is_owner': is_owner,
        'rows': rows,
        'user_roles': user_roles,
        'directory_lookup': site.sharing_recipient_lookup == 'directory',
        'shareable': transcription.status == Transcription.Status.COMPLETED,
        'default_allow_export': site.sharing_default_allow_export,
        'grant': grant,
        'default_expiry': default_expiry.isoformat() if default_expiry else '',
        'today': timezone.localdate().isoformat(),
        'latest_expiry': _expiry_date_of(latest),
        'max_expiry_days': site.sharing_max_expiry_days,
        'groups': groups,
        'group_roles': group_roles,
        'links_enabled': links_enabled,
        'link': link,
        'link_expires': _expiry_date(link),
        'link_roles': _with_current(link_roles, link) if link else link_roles,
        'link_users': link.members.count() if link else 0,
        'link_url': link_url if link else '',
    })


def _expiry_date_of(moment):
    if moment is None:
        return ''
    return timezone.localtime(moment - datetime.timedelta(seconds=1)).date().isoformat()


def _with_current(options, share):
    """Role options of an existing share: the offered ones plus the one it has
    (a role the administrator no longer offers can be kept, not chosen anew)."""
    if any(value == share.role for value, _label in options):
        return options
    return options + [(share.role, share.get_role_display())]


def _managed_share(request, pk, share_id):
    transcription = get_transcription_or_404(request.user, pk, 'share')
    _require_sharing(request.user)
    # A manager works with personal shares only; a group share is as absent for
    # them as an unknown id
    scopes = [Share.Scope.USER, Share.Scope.GROUP] if transcription.access.is_owner else [Share.Scope.USER]
    return get_object_or_404(
        Share.objects.active().select_related('transcription'), pk=share_id,
        transcription=transcription, scope__in=scopes)


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def share_update(request, pk, share_id):
    share = _managed_share(request, pk, share_id)
    try:
        sharing.update_share(
            share, request.user, request.POST.get('role', ''), request=request, **_extent(request))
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
    share = _managed_share(request, pk, share_id)
    try:
        sharing.revoke_as(share, request.user, request=request)
        messages.success(request, _('Sharing was ended.'))
    except sharing.ShareError as error:
        messages.error(request, error.message)
    return redirect('core:transcription_shares', pk=pk)


def _own_transcription(request, pk):
    """The link for the organization is the owner's business only."""
    transcription = get_transcription_or_404(request.user, pk, 'share')
    _require_sharing(request.user)
    if not transcription.access.is_owner:
        raise PermissionDenied
    return transcription


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def share_group_add(request, pk):
    """Share with the members of a group the administrator listed."""
    transcription = _own_transcription(request, pk)
    group = sharing.shareable_groups(request.user).filter(pk=_uuid(request.POST.get('group'))).first()
    try:
        sharing.share_with_group(
            transcription, request.user, group, request.POST.get('role', ''),
            request=request, **_extent(request))
        messages.success(request, _('Shared with the group %(name)s.') % {'name': group.name})
    except sharing.ShareError as error:
        messages.error(request, error.message)
    return redirect('core:transcription_shares', pk=pk)


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def org_link_create(request, pk):
    """Make the link (a new one replaces the previous one).

    Its address is shown once, in this very answer: it is not kept anywhere
    (no session, no message), so the page is not redirected.
    """
    transcription = _own_transcription(request, pk)
    try:
        _share, token = sharing.create_org_link(
            transcription, request.user, request.POST.get('role', ''),
            request=request, **_extent(request))
    except sharing.ShareError as error:
        messages.error(request, error.message)
        return redirect('core:transcription_shares', pk=pk)
    response = _shares_page(request, transcription, link_url=_link_address(request, token))
    response['Cache-Control'] = 'no-store'
    return response


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def org_link_update(request, pk):
    transcription = _own_transcription(request, pk)
    try:
        sharing.update_org_link(
            transcription, request.user, request.POST.get('role', ''),
            request=request, **_extent(request))
        messages.success(request, _('The link was changed.'))
    except sharing.ShareError as error:
        messages.error(request, error.message)
    except Share.DoesNotExist:
        raise Http404
    return redirect('core:transcription_shares', pk=pk)


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def org_link_revoke(request, pk):
    transcription = _own_transcription(request, pk)
    try:
        sharing.revoke_org_link(transcription, request.user, request=request)
        messages.success(request, _('The link was switched off.'))
    except sharing.ShareError as error:
        messages.error(request, error.message)
    return redirect('core:transcription_shares', pk=pk)


@ratelimit(key='user_or_ip', rate='30/m', method=ratelimit.ALL, block=True)
@require_http_methods(['GET', 'POST'])
def share_join(request):
    """Opening a link for the organization.

    The address carries the token in its fragment, which never reaches the
    server. GET is a page that says nothing about any transcription; its
    script hands the token back in a POST once the signed-in user confirms.
    Any reason the link cannot be opened is the same 404.
    """
    if request.method == 'GET':
        response = render(request, 'core/share_join.html', {
            'login_url': f"{reverse('accounts:login')}?{urlencode({'next': request.path})}",
        })
    elif not request.user.is_authenticated:
        return redirect_to_login(request.path)
    else:
        transcription = sharing.join_org_link(request.user, request.POST.get('token', ''), request=request)
        if transcription is None:
            raise Http404
        response = redirect('core:transcription_detail', pk=transcription.pk)
    response['Cache-Control'] = 'no-store'
    # Not 'no-referrer': the browser would then send "Origin: null" with the
    # form and the CSRF check would refuse it. The token is in the fragment,
    # which is never part of a referrer.
    response['Referrer-Policy'] = 'same-origin'
    return response


@ratelimit(key='user', rate='30/m', method='POST', block=True)
@login_required
@require_POST
def share_leave(request, pk):
    """The recipient removes a shared transcription from their list."""
    transcription = get_transcription_or_404(request.user, pk, 'view')
    if transcription.access.share is None:
        raise Http404  # the owner has nothing to leave
    sharing.leave(request.user, transcription, request=request)
    if Share.objects.usable_by(request.user).filter(transcription=transcription).exists():
        # Shared with a group the user is in: only the owner can end that
        messages.info(request, _(
            'The transcription is shared with a group you belong to, so it stays in your list.'))
    else:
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
    site = SiteSettings.get()
    by_transcription = {}
    for share in Share.objects.usable_by(request.user):
        by_transcription.setdefault(share.transcription_id, []).append(share)
    roles = dict(Share.ShareRole.choices)
    role_names = {Role.VIEWER: roles['viewer'], Role.EDITOR: roles['editor'], Role.MANAGER: roles['manager']}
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
        t.share_role = role_names.get(combine(by_transcription.get(t.pk, []), site).role, '')
    return render(request, 'core/shared_with_me.html', {
        'transcriptions': page_obj,
        'page_obj': page_obj,
        'total_count': paginator.count,
        'search': search,
    })

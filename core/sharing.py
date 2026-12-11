"""Sharing a transcription with other users of the same organization.

Who has access is decided in core/access.py (rule: ShareQuerySet.usable_by).
This module is what the owner does: find a recipient, create, change and
revoke a share. Every change writes an AuditEvent with ids only.
"""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from accounts.models import AuditEvent

from .models import Share, SiteSettings, Transcription

User = get_user_model()

LOOKUP_LIMIT = 8
LOOKUP_MIN_CHARS = 2
ACCESS_LOG_INTERVAL = 30 * 60  # seconds between two "opened" / "played" events


class ShareError(Exception):
    """The share cannot be made. `message` is safe to show to the user."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def organization_id_of(user):
    profile = getattr(user, 'profile', None)
    return profile.organization_id if profile is not None else None


def can_share(user, site=None):
    """May this user share (and be shared with) at all?"""
    site = site or SiteSettings.get()
    return bool(
        site.sharing_enabled and user.is_authenticated and user.is_active
        and site.demo_user_id != user.pk and organization_id_of(user) is not None)


def _eligible_recipients(user, site):
    """Active accounts of the user's organization, without the user and the demo account."""
    recipients = User.objects.filter(
        is_active=True, profile__organization_id=organization_id_of(user)).exclude(pk=user.pk)
    if site.demo_user_id:
        recipients = recipients.exclude(pk=site.demo_user_id)
    return recipients


def eligible_recipient_ids(user, ids):
    """Which of these accounts can the user's shares reach right now."""
    site = SiteSettings.get()
    if not can_share(user, site):
        return []
    return list(_eligible_recipients(user, site).filter(pk__in=ids).values_list('pk', flat=True))


def display_name(user):
    return user.get_full_name() or user.username


def find_recipients(user, query):
    """Suggestions for the share dialog. Empty unless the directory lookup is switched on."""
    site = SiteSettings.get()
    query = (query or '').strip()
    if (not can_share(user, site) or site.sharing_recipient_lookup != 'directory'
            or len(query) < LOOKUP_MIN_CHARS):
        return []
    found = _eligible_recipients(user, site).filter(
        Q(email__icontains=query) | Q(first_name__icontains=query)
        | Q(last_name__icontains=query) | Q(username__icontains=query)
    ).order_by('last_name', 'first_name', 'username')[:LOOKUP_LIMIT]
    return [{'name': display_name(u), 'email': u.email} for u in found]


def resolve_recipient(user, email):
    """The account with exactly this email address, if it can be shared with.

    The same answer (None) for an unknown address, an account outside the
    organization and an inactive one: the dialog must not reveal which.
    """
    site = SiteSettings.get()
    email = (email or '').strip()
    if not email or not can_share(user, site):
        return None
    matches = list(_eligible_recipients(user, site).filter(email__iexact=email)[:2])
    return matches[0] if len(matches) == 1 else None


def _log(event_type, actor, share, request=None, **extra):
    details = {
        'transcription_id': str(share.transcription_id),
        'share_id': str(share.pk),
        'owner_id': share.transcription.owner_id,
        'recipient_id': share.recipient_id,
        'role': share.role,
    }
    details.update(extra)
    AuditEvent.log(event_type, request=request, user=actor, details=details)


def _check_role(role, site):
    if role not in Share.ShareRole.values:
        raise ShareError(_('Unknown role.'), 'bad_role')
    if role == Share.ShareRole.EDITOR and site.sharing_max_role != 'editor':
        raise ShareError(_('Sharing for editing is switched off by the administrator.'), 'role_not_allowed')


def _lock(transcription_id):
    """Serialize everything that changes the shares of one transcription (and the
    edits that depend on them, see revisions._locked). Call inside a transaction."""
    return Transcription.objects.select_for_update().get(pk=transcription_id)


def share_with(transcription, owner, recipient, role, *, include_summary=True, include_audio=True,
               request=None):
    """Share the owner's transcription with the recipient (or change the existing share)."""
    site = SiteSettings.get()
    if transcription.owner_id != owner.pk:
        raise ShareError(_('Only the owner can share a transcription.'), 'not_owner')
    if not can_share(owner, site):
        raise ShareError(_('Sharing is not available for your account.'), 'sharing_unavailable')
    if transcription.is_ephemeral or transcription.status != Transcription.Status.COMPLETED:
        raise ShareError(_('Only a completed transcription can be shared.'), 'not_completed')
    # The role is checked before the recipient: the answer to a bad role must
    # not tell whether the address belongs to a colleague.
    _check_role(role, site)

    with transaction.atomic():
        _lock(transcription.pk)
        # Locking the recipient's row makes a deactivation wait for us; its
        # signal then finds the new share and ends it.
        eligible = recipient is not None and list(
            _eligible_recipients(owner, site).select_for_update(of=('self',))
            .filter(pk=recipient.pk).values_list('pk', flat=True))
        if not eligible:
            raise ShareError(
                _('This person cannot be found in your organization.'), 'recipient_not_found')
        share = Share.objects.active().filter(transcription=transcription, recipient=recipient).first()
        if share is not None:
            return _apply_changes(share, owner, role, include_summary, include_audio, request)
        share = Share.objects.create(
            transcription=transcription, recipient=recipient, role=role,
            include_summary=include_summary, include_audio=include_audio, created_by=owner)
        _log(AuditEvent.EventType.SHARE_CREATED, owner, share, request,
             include_summary=include_summary, include_audio=include_audio)
        return share


def _apply_changes(share, actor, role, include_summary, include_audio, request):
    changed = (share.role, share.include_summary, share.include_audio) != (
        role, include_summary, include_audio)
    if changed:
        share.role = role
        share.include_summary = include_summary
        share.include_audio = include_audio
        share.save(update_fields=['role', 'include_summary', 'include_audio'])
        _log(AuditEvent.EventType.SHARE_UPDATED, actor, share, request,
             include_summary=include_summary, include_audio=include_audio)
    return share


def update_share(share, owner, role, *, include_summary, include_audio, request=None):
    """Change the role and the extent of a share. Raises Share.DoesNotExist when it ended meanwhile."""
    with transaction.atomic():
        _lock(share.transcription_id)
        share = Share.objects.active().get(pk=share.pk)
        if role != share.role:
            # Keeping a role the administrator no longer offers is fine (it is
            # capped anyway); the owner must still be able to change the rest.
            _check_role(role, SiteSettings.get())
        return _apply_changes(share, owner, role, include_summary, include_audio, request)


def revoke(share, actor, *, request=None, event=None, reason=''):
    """End a share. The row stays, marked as revoked. The audit event is part of the same transaction."""
    with transaction.atomic():
        _lock(share.transcription_id)
        updated = Share.objects.active().filter(pk=share.pk).update(
            revoked_at=timezone.now(), revoked_by=actor)
        if updated:
            extra = {'reason': reason} if reason else {}
            _log(event or AuditEvent.EventType.SHARE_REVOKED, actor, share, request, **extra)
    return bool(updated)


def leave(share, recipient, *, request=None):
    """The recipient removes the transcription from their list."""
    return revoke(share, recipient, request=request, event=AuditEvent.EventType.SHARE_LEFT)


def revoke_received_shares(user):
    """A deactivated account loses what was shared with it for good."""
    for share in Share.objects.active().filter(recipient=user).select_related('transcription'):
        revoke(share, None, reason='recipient_deactivated')


def log_access(event_type, request, transcription, **extra):
    """Audit that a non-owner opened / played / edited a shared transcription.

    Each kind is logged at most once per ACCESS_LOG_INTERVAL for a user and a
    transcription (reloads, range requests and sentence-by-sentence edits would
    flood the log; every edit is in the edit history anyway). Nothing for the owner.
    """
    access = getattr(transcription, 'access', None)
    share = getattr(access, 'share', None)
    if share is None:
        return
    key = f'share-log:{event_type}:{request.user.pk}:{transcription.pk}'
    if not cache.add(key, 1, ACCESS_LOG_INTERVAL):
        return
    _log(event_type, request.user, share, request, **extra)

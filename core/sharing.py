"""Sharing a transcription with other users of the same organization.

Who has access is decided in core/access.py (rule: ShareQuerySet.usable_by).
This module is what the owner (or a manager) does: find a recipient, create,
change and revoke a share, and the link for the whole organization. Every
change writes an AuditEvent with ids only.
"""
import datetime
import hashlib
import secrets

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from accounts.models import AuditEvent

from .access import ACTIONS, SHARE_ROLES, effective_role, get_access, is_valid_principal, role_cap
from .models import Share, ShareGroup, ShareMember, SiteSettings, Transcription

User = get_user_model()

TOKEN_BYTES = 32
TOKEN_MAX_LENGTH = 128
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
        'group_id': str(share.group_id) if share.group_id else None,
        'scope': share.scope,
        'role': share.role,
    }
    details.update(extra)
    AuditEvent.log(event_type, request=request, user=actor, details=details)


def _extent(share):
    """What a share covers, for the audit trail."""
    return {
        'include_summary': share.include_summary,
        'include_audio': share.include_audio,
        'allow_export': share.allow_export,
        'expires_at': share.expires_at.isoformat() if share.expires_at else None,
    }


def _check_role(role, scope, site):
    if role not in Share.ShareRole.values:
        raise ShareError(_('Unknown role.'), 'bad_role')
    if SHARE_ROLES[role] > role_cap(scope, site):
        raise ShareError(_('This role is switched off by the administrator.'), 'role_not_allowed')


def _end_of_day(day):
    """The moment the given local day ends."""
    midnight = datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time.min)
    return timezone.make_aware(midnight, timezone.get_current_timezone())


def latest_expiry(site=None):
    """The latest end a share may get now, or None when the administrator set no limit."""
    site = site or SiteSettings.get()
    if not site.sharing_max_expiry_days:
        return None
    return _end_of_day(timezone.localdate() + datetime.timedelta(days=site.sharing_max_expiry_days))


def default_expiry_date(site=None):
    """The end date offered in the form for a new share (a date or None)."""
    site = site or SiteSettings.get()
    days = site.sharing_default_expiry_days
    if site.sharing_max_expiry_days and (not days or days > site.sharing_max_expiry_days):
        days = site.sharing_max_expiry_days
    return timezone.localdate() + datetime.timedelta(days=days) if days else None


def parse_expiry(value, site=None):
    """End of a share from the date typed in the form (YYYY-MM-DD, the share
    lasts to the end of that day). Empty = no end, or the longest allowed one."""
    value = (value or '').strip()
    if not value:
        return latest_expiry(site)
    try:
        day = datetime.date.fromisoformat(value)
        return _end_of_day(day)
    except (ValueError, OverflowError):
        raise ShareError(_('The end date is not a valid date.'), 'bad_expiry')


def _check_expiry(expires_at, site):
    if expires_at is not None and expires_at <= timezone.now():
        raise ShareError(_('The end date is in the past.'), 'bad_expiry')
    latest = latest_expiry(site)
    if latest is not None and (expires_at is None or expires_at > latest):
        raise ShareError(
            _('A share may last at most %(days)d days.') % {'days': site.sharing_max_expiry_days},
            'expiry_too_long')


def _lock(transcription_id):
    """Serialize everything that changes the shares of one transcription (and the
    edits that depend on them, see revisions._locked). Call inside a transaction."""
    return Transcription.objects.select_for_update().get(pk=transcription_id)


def _grant(actor, transcription, site):
    """What lets the actor manage the shares of the (freshly read) transcription:
    None for the owner, the actor's own personal share for a manager. Raises otherwise.

    Only a personal share makes a manager, so what a manager may pass on is
    measured by that share alone - not by a link or a group they also have.
    """
    refusal = ShareError(_('You cannot manage the sharing of this transcription.'), 'not_allowed')
    access = get_access(actor, transcription)
    if access.is_owner:
        return None
    if not access.allows('share'):
        raise refusal
    own = Share.objects.usable_by(actor).filter(
        transcription=transcription, scope=Share.Scope.USER, recipient=actor).first()
    if own is None or effective_role(own, site) < ACTIONS['share']:
        raise refusal
    return own


def _authorize(actor, transcription, site, owner_only=False):
    """The actor may manage the shares of the (freshly read) transcription right now.
    Returns the manager's own share, None for the owner."""
    if not can_share(actor, site):
        raise ShareError(_('Sharing is not available for your account.'), 'sharing_unavailable')
    if transcription.is_ephemeral or transcription.status != Transcription.Status.COMPLETED:
        raise ShareError(_('Only a completed transcription can be shared.'), 'not_completed')
    grant = _grant(actor, transcription, site)
    if owner_only and grant is not None:
        raise ShareError(_('You cannot manage the sharing of this transcription.'), 'not_allowed')
    return grant


def _later(first, second):
    """Does a share ending at `first` outlast one ending at `second`? (None = no end)"""
    if second is None:
        return False
    return first is None or first > second


FLAGS = ('include_summary', 'include_audio', 'allow_export')


def _within_own(grant, wanted, role, current=None):
    """A manager cannot give more than their own share has: no extent they lack,
    and nothing they add or raise may outlast their own share. Narrowing a
    share and leaving it as it is stay possible."""
    if grant is None:
        return
    raising = current is None or SHARE_ROLES.get(role, 0) > SHARE_ROLES[current.role]
    for flag in FLAGS:
        if wanted[flag] and not (current is not None and getattr(current, flag)):
            raising = True
            if not getattr(grant, flag):
                raise ShareError(_('You cannot give more than your own share has.'), 'beyond_own')
    extending = current is None or _later(wanted['expires_at'], current.expires_at)
    if (raising or extending) and _later(wanted['expires_at'], grant.expires_at):
        raise ShareError(_('The share cannot last longer than your own.'), 'beyond_own')


def should_notify(share_id):
    """Is the email about this share still wanted? Checked again right before it is sent."""
    site = SiteSettings.get()
    if not (site.email_notifications_enabled and site.sharing_email_notifications):
        return False
    share = Share.objects.current().filter(pk=share_id, scope=Share.Scope.USER).select_related(
        'recipient__profile').first()
    if share is None or not Share.objects.usable_by(share.recipient).filter(pk=share.pk).exists():
        return False
    profile = getattr(share.recipient, 'profile', None)
    return bool(share.recipient.email and profile is not None and profile.email_notifications)


def _notify(share, actor):
    """Email the recipient about a new share, when the administrator and the
    recipient both want such messages. No title and no text in it."""
    if not should_notify(share.pk):
        return
    recipient = share.recipient
    from .notifications import send_notification_email
    context = {'transcription_id': str(share.transcription_id), 'share_id': str(share.pk),
               'sharer_name': display_name(actor)}
    transaction.on_commit(
        lambda: send_notification_email.delay('transcription_shared', recipient.pk, context))


def share_with(transcription, actor, recipient, role, *, include_summary=True, include_audio=True,
               allow_export=False, expires_at=None, request=None):
    """Share the transcription with the recipient (or change the existing share).

    The actor is the owner, or a user the transcription is shared with as a manager.
    """
    site = SiteSettings.get()
    with transaction.atomic():
        # Lock order everywhere: the user's row, then the transcription (a
        # deactivation holds the user's row while its signal ends the shares).
        # Holding the recipient's row makes a deactivation wait for us; its
        # signal then finds the new share and ends it.
        if recipient is not None:
            list(User.objects.select_for_update().filter(pk=recipient.pk).values_list('pk', flat=True))
        transcription = _lock(transcription.pk)
        grant = _authorize(actor, transcription, site)
        wanted = {'include_summary': include_summary, 'include_audio': include_audio,
                  'allow_export': allow_export, 'expires_at': expires_at}
        # The role is checked before the recipient: the answer to a bad role must
        # not tell whether the address belongs to a colleague.
        _check_role(role, Share.Scope.USER, site)
        eligible = recipient is not None and recipient.pk != actor.pk and (
            _eligible_recipients(transcription.owner, site).filter(pk=recipient.pk).exists())
        if not eligible:
            raise ShareError(
                _('This person cannot be found in your organization.'), 'recipient_not_found')
        share = Share.objects.active().filter(
            transcription=transcription, scope=Share.Scope.USER, recipient=recipient).first()
        if share is not None:
            _within_own(grant, wanted, role, share)
            return _apply_changes(
                share, actor, site, role, include_summary, include_audio, allow_export, expires_at, request)
        _within_own(grant, wanted, role)
        _check_expiry(expires_at, site)
        share = Share.objects.create(
            transcription=transcription, recipient=recipient, role=role,
            include_summary=include_summary, include_audio=include_audio,
            allow_export=allow_export, expires_at=expires_at, created_by=actor)
        _log(AuditEvent.EventType.SHARE_CREATED, actor, share, request, **_extent(share))
        _notify(share, actor)
        return share


def _apply_changes(share, actor, site, role, include_summary, include_audio, allow_export,
                   expires_at, request):
    if role != share.role:
        # Keeping a role the administrator no longer offers is fine (it is
        # capped anyway); the rest of the share must still be changeable.
        _check_role(role, share.scope, site)
    if expires_at != share.expires_at:
        _check_expiry(expires_at, site)
    before = (share.role, share.include_summary, share.include_audio, share.allow_export, share.expires_at)
    if before != (role, include_summary, include_audio, allow_export, expires_at):
        share.role = role
        share.include_summary = include_summary
        share.include_audio = include_audio
        share.allow_export = allow_export
        share.expires_at = expires_at
        share.save(update_fields=[
            'role', 'include_summary', 'include_audio', 'allow_export', 'expires_at'])
        _log(AuditEvent.EventType.SHARE_UPDATED, actor, share, request, **_extent(share))
    return share


def _own(share, actor, grant):
    """Rules of a manager: not the own share, and nothing about the link."""
    if grant is None:
        return
    if share.scope != Share.Scope.USER or share.recipient_id == actor.pk:
        raise ShareError(_('You cannot manage the sharing of this transcription.'), 'not_allowed')


def update_share(share, actor, role, *, include_summary, include_audio, allow_export=False,
                 expires_at=None, request=None):
    """Change the role and the extent of a share. Raises Share.DoesNotExist when it ended meanwhile."""
    site = SiteSettings.get()
    with transaction.atomic():
        transcription = _lock(share.transcription_id)
        grant = _authorize(actor, transcription, site)
        share = Share.objects.active().select_related('transcription').get(pk=share.pk)
        _own(share, actor, grant)
        _within_own(grant, {'include_summary': include_summary, 'include_audio': include_audio,
                            'allow_export': allow_export, 'expires_at': expires_at}, role, share)
        return _apply_changes(
            share, actor, site, role, include_summary, include_audio, allow_export, expires_at, request)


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


def revoke_as(share, actor, *, request=None):
    """End a share on behalf of the owner or a manager (checked under the lock)."""
    with transaction.atomic():
        transcription = _lock(share.transcription_id)
        site = SiteSettings.get()
        if not can_share(actor, site):
            raise ShareError(_('Sharing is not available for your account.'), 'sharing_unavailable')
        _own(share, actor, _grant(actor, transcription, site))
        return revoke(share, actor, request=request)


def leave(user, transcription, *, request=None):
    """The recipient removes the transcription from their list: ends the shares
    made for them and forgets the links they opened."""
    left = False
    with transaction.atomic():
        _lock(transcription.pk)
        for share in Share.objects.active().filter(
                transcription=transcription, scope=Share.Scope.USER, recipient=user):
            left |= revoke(share, user, request=request, event=AuditEvent.EventType.SHARE_LEFT)
        for member in ShareMember.objects.filter(
                user=user, share__transcription=transcription).select_related('share__transcription'):
            member.delete()
            _log(AuditEvent.EventType.SHARE_LEFT, user, member.share, request, member_id=user.pk)
            left = True
    return left


def revoke_received_shares(user):
    """A deactivated account loses what was shared with it for good."""
    for share in Share.objects.active().filter(recipient=user).select_related('transcription'):
        revoke(share, None, reason='recipient_deactivated')
    ShareMember.objects.filter(user=user).delete()


# --- Share for a group --------------------------------------------------------

def groups_available(user, site=None):
    site = site or SiteSettings.get()
    return bool(site.sharing_groups_enabled and can_share(user, site))


def shareable_groups(owner, site=None):
    """Groups the owner can share with: the ones the administrator listed for the organization."""
    if not groups_available(owner, site):
        return ShareGroup.objects.none()
    return ShareGroup.objects.filter(organization_id=organization_id_of(owner))


def share_with_group(transcription, owner, group, role, *, include_summary=True, include_audio=True,
                     allow_export=False, expires_at=None, request=None):
    """Share the transcription with the members of a group (or change the existing share)."""
    site = SiteSettings.get()
    with transaction.atomic():
        transcription = _lock(transcription.pk)
        _authorize(owner, transcription, site, owner_only=True)
        if not site.sharing_groups_enabled:
            raise ShareError(
                _('Sharing with groups is switched off by the administrator.'), 'groups_off')
        _check_role(role, Share.Scope.GROUP, site)
        if group is None or not shareable_groups(owner, site).filter(pk=group.pk).exists():
            raise ShareError(_('This group cannot be shared with.'), 'group_not_found')
        share = Share.objects.active().filter(
            transcription=transcription, scope=Share.Scope.GROUP, group=group).first()
        if share is not None:
            return _apply_changes(
                share, owner, site, role, include_summary, include_audio, allow_export, expires_at, request)
        _check_expiry(expires_at, site)
        share = Share.objects.create(
            transcription=transcription, scope=Share.Scope.GROUP, group=group, role=role,
            include_summary=include_summary, include_audio=include_audio,
            allow_export=allow_export, expires_at=expires_at, created_by=owner)
        _log(AuditEvent.EventType.SHARE_CREATED, owner, share, request, **_extent(share))
        return share


# --- Link for the organization ------------------------------------------------

def org_links_available(user, site=None):
    site = site or SiteSettings.get()
    return bool(site.sharing_org_links_enabled and can_share(user, site))


def hash_token(token):
    return hashlib.sha256((token or '').encode('utf-8', 'replace')).hexdigest()


def org_link(transcription):
    """The link of the transcription that is not revoked (it may have expired), or None."""
    return Share.objects.active().filter(
        transcription=transcription, scope=Share.Scope.ORG).first()


def create_org_link(transcription, owner, role, *, include_summary=True, include_audio=True,
                    allow_export=False, expires_at=None, request=None):
    """Make the link of the transcription (replacing the previous one, whose
    users lose access). Returns (share, token); the token is not stored and
    cannot be shown again."""
    site = SiteSettings.get()
    with transaction.atomic():
        transcription = _lock(transcription.pk)
        _authorize(owner, transcription, site, owner_only=True)
        if not site.sharing_org_links_enabled:
            raise ShareError(
                _('Links for the organization are switched off by the administrator.'), 'links_off')
        _check_role(role, Share.Scope.ORG, site)
        _check_expiry(expires_at, site)
        previous = org_link(transcription)
        if previous is not None:
            revoke(previous, owner, request=request, reason='replaced')
        token = secrets.token_urlsafe(TOKEN_BYTES)
        share = Share.objects.create(
            transcription=transcription, scope=Share.Scope.ORG,
            organization_id=organization_id_of(owner), token_hash=hash_token(token), role=role,
            include_summary=include_summary, include_audio=include_audio,
            allow_export=allow_export, expires_at=expires_at, created_by=owner)
        _log(AuditEvent.EventType.SHARE_CREATED, owner, share, request, **_extent(share))
        return share, token


def update_org_link(transcription, owner, role, *, include_summary, include_audio, allow_export=False,
                    expires_at=None, request=None):
    """Change what the link gives; the link itself and its users stay."""
    site = SiteSettings.get()
    with transaction.atomic():
        transcription = _lock(transcription.pk)
        _authorize(owner, transcription, site, owner_only=True)
        share = org_link(transcription)
        if share is None:
            raise Share.DoesNotExist
        return _apply_changes(
            share, owner, site, role, include_summary, include_audio, allow_export, expires_at, request)


def revoke_org_link(transcription, owner, *, request=None):
    with transaction.atomic():
        transcription = _lock(transcription.pk)
        if not get_access(owner, transcription).is_owner:
            raise ShareError(_('You cannot manage the sharing of this transcription.'), 'not_allowed')
        share = org_link(transcription)
        return revoke(share, owner, request=request) if share is not None else False


def join_org_link(user, token, *, request=None):
    """The user opened a link. Returns the transcription to show, or None.

    None for every reason alike (unknown, ended or expired link, another
    organization, links switched off): the answer must not tell which.
    Everything is decided on fresh rows under the locks, so a link that ended,
    a switch or an organization that changed while we waited count.
    """
    if not token or len(token) > TOKEN_MAX_LENGTH or not is_valid_principal(user):
        return None
    found = Share.objects.filter(scope=Share.Scope.ORG, token_hash=hash_token(token)).values_list(
        'pk', 'transcription_id').first()
    if found is None:
        return None
    share_id, transcription_id = found
    try:
        with transaction.atomic():
            # The user's row first, then the transcription (see share_with)
            member_user = User.objects.select_for_update(of=('self',)).filter(
                pk=user.pk, is_active=True).select_related('profile').first()
            if member_user is None:
                return None
            transcription = _lock(transcription_id)
            site = SiteSettings.get()
            share = Share.objects.current().filter(pk=share_id).first()
            if share is None or not org_links_available(member_user, site):
                return None
            if transcription.owner_id == member_user.pk:
                return transcription
            owner = User.objects.select_related('profile').get(pk=transcription.owner_id)
            organization_id = organization_id_of(member_user)
            if (transcription.is_ephemeral or not owner.is_active or site.demo_user_id == owner.pk
                    or share.organization_id != organization_id
                    or organization_id_of(owner) != organization_id):
                return None
            share.transcription = transcription
            _member, created = ShareMember.objects.get_or_create(share=share, user=member_user)
            if created:
                _log(AuditEvent.EventType.SHARE_JOINED, member_user, share, request,
                     member_id=member_user.pk)
            return transcription
    except (Transcription.DoesNotExist, User.DoesNotExist):
        return None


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


def shared_details(transcription):
    """Audit details saying that the acting user is not the owner ({} for the owner)."""
    share = getattr(getattr(transcription, 'access', None), 'share', None)
    if share is None:
        return {}
    return {'owner_id': transcription.owner_id, 'share_id': str(share.pk)}


def log_export(request, transcription, **extra):
    """Audit every export made by a non-owner (not throttled: each one is a copy leaving the page)."""
    share = getattr(getattr(transcription, 'access', None), 'share', None)
    if share is not None:
        _log(AuditEvent.EventType.SHARED_EXPORT, request.user, share, request, **extra)


def role_name(access):
    """Translated name of the role the access gives ('' for the owner and for no access)."""
    names = {role: label for value, label in Share.ShareRole.choices
             for role in [SHARE_ROLES[value]]}
    return names.get(access.role, '') if access.share is not None else ''


def export_formats(access, site, kind='transcription'):
    """Export formats the access may use. A recipient never gets a format that
    cannot carry the AI notice while the notice is switched on (SRT has no
    place for it), so a shared export always has it."""
    if not access.allows('export'):
        return []
    formats = site.get_summary_export_formats() if kind == 'summary' else site.get_export_formats()
    if not access.is_owner and site.get_ai_disclosure(kind):
        formats = [fmt for fmt in formats if fmt != 'srt']
    return formats

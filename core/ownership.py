"""Moving transcriptions to another owner (an administrator's action).

Used when an owner leaves: until then the shares of a deactivated owner are
suspended. A transcription moves together with its recording and with the
other transcriptions of that recording, so a file never has transcriptions of
two owners. Audit details hold ids only.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.translation import gettext as _

from accounts.models import AuditEvent

from . import sharing
from .models import (
    AutomationRun, LiveSession, MediaFile, Share, ShareMember, SiteSettings, Tag, Transcription,
)

User = get_user_model()

IN_PROGRESS = (Transcription.Status.PENDING, Transcription.Status.PROCESSING)


class TransferError(Exception):
    """Nothing can be moved. `message` is safe to show to the administrator."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def check_new_owner(new_owner):
    if new_owner is None or not new_owner.is_active:
        raise TransferError(_('The new owner must be an active account.'), 'inactive')
    if SiteSettings.get().demo_user_id == new_owner.pk:
        raise TransferError(_('The demo account cannot own transcriptions.'), 'demo')


def _with_siblings(transcription_ids):
    """The chosen transcriptions plus the other transcriptions the same owner
    has of the same recordings."""
    ids = set(transcription_ids)
    for media_id, owner_id in set(
            Transcription.objects.filter(pk__in=ids, media_file__isnull=False)
            .values_list('media_file_id', 'owner_id')):
        ids |= set(Transcription.objects.filter(media_file_id=media_id, owner_id=owner_id)
                   .values_list('pk', flat=True))
    return ids


def _skip_reason(transcription, new_owner, running):
    """Why this transcription stays where it is ('' = it can move)."""
    if transcription.owner_id == new_owner.pk:
        return 'already_owned'
    if transcription.is_ephemeral:
        return 'device_note'
    if transcription.status in IN_PROGRESS or transcription.diarization_pending:
        return 'in_progress'
    if transcription.pk in running:
        return 'automation_running'
    return ''


def _move_tags(transcription, new_owner):
    """Tags belong to an owner: the new owner gets tags of the same names."""
    for tag in list(transcription.tags.all()):
        if tag.owner_id == new_owner.pk:
            continue
        twin, _created = Tag.objects.get_or_create(name=tag.name, owner=new_owner)
        transcription.tags.remove(tag)
        transcription.tags.add(twin)
        if tag.is_orphan():
            tag.delete()


def _settle_shares(transcription, old_owner, new_owner, actor, request):
    """The new owner needs no share. Shares for other people stay when both
    owners are in one organization; otherwise they would cross it, so they end."""
    same_organization = (
        sharing.organization_id_of(new_owner) is not None
        and sharing.organization_id_of(new_owner) == sharing.organization_id_of(old_owner))
    ended = 0
    for share in Share.objects.active().filter(transcription=transcription):
        if not same_organization or share.recipient_id == new_owner.pk:
            ended += sharing.revoke(share, actor, request=request, reason='ownership_transferred')
    ShareMember.objects.filter(share__transcription=transcription, user=new_owner).delete()
    return ended


def transfer(transcription_ids, new_owner, actor, *, request=None):
    """Make new_owner the owner of the transcriptions (and of their recordings
    and the other transcriptions of those recordings).

    Returns {'moved': n, 'files': n, 'shares_ended': n, 'skipped': {reason: n}}.
    A recording moves only when every transcription of it can move.
    """
    check_new_owner(new_owner)
    result = {'moved': 0, 'files': 0, 'shares_ended': 0, 'skipped': {}}

    def skip(reason, count=1):
        result['skipped'][reason] = result['skipped'].get(reason, 0) + count

    with transaction.atomic():
        ids = _with_siblings(transcription_ids)
        transcriptions = list(
            Transcription.objects.select_for_update(of=('self',)).filter(pk__in=ids)
            .select_related('owner', 'owner__profile', 'media_file'))
        running = set(AutomationRun.objects.filter(
            transcription_id__in=ids, status=AutomationRun.Status.RUNNING)
            .values_list('transcription_id', flat=True))

        # One blocked transcription keeps its whole recording (and its siblings) in place
        blocked_media = set()
        reasons = {}
        for transcription in transcriptions:
            reason = _skip_reason(transcription, new_owner, running)
            reasons[transcription.pk] = reason
            if reason and reason != 'already_owned' and transcription.media_file_id:
                blocked_media.add(transcription.media_file_id)

        moved_media = set()
        for transcription in transcriptions:
            reason = reasons[transcription.pk]
            if not reason and transcription.media_file_id in blocked_media:
                reason = 'recording_in_use'
            if reason:
                if reason != 'already_owned':
                    skip(reason)
                continue
            old_owner = transcription.owner
            _move_tags(transcription, new_owner)
            result['shares_ended'] += _settle_shares(transcription, old_owner, new_owner, actor, request)
            # Finished runs of the former owner's automations are their history, not the new owner's
            AutomationRun.objects.filter(transcription=transcription).exclude(
                automation__owner=new_owner).delete()
            LiveSession.objects.filter(transcription=transcription).update(owner=new_owner)
            transcription.owner = new_owner
            transcription.save(update_fields=['owner'])
            media = transcription.media_file
            if media is not None and media.owner_id == old_owner.pk:
                moved_media.add(media.pk)
            AuditEvent.log(
                AuditEvent.EventType.OWNERSHIP_TRANSFERRED, request=request, user=actor,
                details={
                    'transcription_id': str(transcription.pk),
                    'from_user_id': old_owner.pk,
                    'to_user_id': new_owner.pk,
                    'media_file_id': str(media.pk) if media is not None else None,
                })
            result['moved'] += 1

        for media in MediaFile.objects.filter(pk__in=moved_media):
            media.owner = new_owner
            media.save(update_fields=['owner'])
            result['files'] += 1
        # "Extracted from" must not point across owners
        MediaFile.objects.filter(pk__in=moved_media, extracted_from__isnull=False).exclude(
            extracted_from__owner=new_owner).update(extracted_from=None)
        MediaFile.objects.filter(extracted_from_id__in=moved_media).exclude(
            owner=new_owner).update(extracted_from=None)
    return result


def transfer_all(old_owner, new_owner, actor, *, request=None):
    """Move every transcription of the account with its recording (device notes
    and files without a transcription stay)."""
    if old_owner.pk == getattr(new_owner, 'pk', None):
        raise TransferError(_('Choose a different account as the new owner.'), 'same')
    ids = list(Transcription.objects.filter(owner=old_owner, is_ephemeral=False)
               .values_list('pk', flat=True))
    return transfer(ids, new_owner, actor, request=request)

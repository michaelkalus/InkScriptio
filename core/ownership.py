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

IN_PROGRESS = (Transcription.Status.PENDING, Transcription.Status.DOWNLOADING,
               Transcription.Status.PROCESSING)


class TransferError(Exception):
    """Nothing can be moved. `message` is safe to show to the administrator."""

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def check_actor(actor):
    """Only an active superuser moves transcriptions between accounts."""
    if actor is None or not (actor.is_active and actor.is_superuser):
        raise TransferError(_('Only a superuser can transfer ownership.'), 'not_allowed')


def check_new_owner(new_owner):
    if new_owner is None or not new_owner.is_active:
        raise TransferError(_('The new owner must be an active account.'), 'inactive')
    if SiteSettings.get().demo_user_id == new_owner.pk:
        raise TransferError(_('The demo account cannot own transcriptions.'), 'demo')


def _retry_running(transcription):
    chunks = transcription.failed_chunks
    return isinstance(chunks, list) and any(
        Transcription.chunk_retry_in_flight(chunk) for chunk in chunks)


def _skip_reason(transcription, new_owner, running):
    """Why this transcription stays where it is ('' = it can move)."""
    if transcription.owner_id == new_owner.pk:
        return 'already_owned'
    if transcription.owner_id is None:
        return 'no_owner'
    if transcription.is_ephemeral:
        return 'device_note'
    if (transcription.status in IN_PROGRESS or transcription.diarization_pending
            or _retry_running(transcription)):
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


def transfer(transcription_ids, new_owner, actor, *, request=None, expected_owner=None):
    """Make new_owner the owner of the transcriptions (and of their recordings
    and the other transcriptions their owners have of those recordings).

    Returns {'moved': n, 'files': n, 'shares_ended': n, 'skipped': {reason: n}}.
    A recording moves only when every transcription of it ends up with the new
    owner; otherwise its transcriptions stay too, so a recording never has
    transcriptions of two owners because of a transfer. With `expected_owner`
    only transcriptions that still belong to that account move.

    Lock order: user rows (by id), recordings, transcriptions - the same
    "user first" order as sharing, so the two cannot deadlock, and everything
    is decided on the locked rows.
    """
    check_actor(actor)
    if new_owner is None:
        raise TransferError(_('The new owner must be an active account.'), 'inactive')
    chosen = set(transcription_ids)
    result = {'moved': 0, 'files': 0, 'shares_ended': 0, 'skipped': {}}

    def skip(reason, count=1):
        result['skipped'][reason] = result['skipped'].get(reason, 0) + count

    with transaction.atomic():
        seen = {pk: (owner_id, media_id) for pk, owner_id, media_id in
                Transcription.objects.filter(pk__in=chosen).values_list('pk', 'owner_id', 'media_file_id')}
        media_ids = {media_id for _owner, media_id in seen.values() if media_id}
        user_ids = {new_owner.pk} | {owner_id for owner_id, _media in seen.values() if owner_id}
        users = {user.pk: user for user in
                 User.objects.select_for_update(of=('self',)).filter(pk__in=user_ids)
                 .order_by('pk').select_related('profile')}
        new_owner = users.get(new_owner.pk)
        check_new_owner(new_owner)  # on the locked row: a deactivation meanwhile counts
        # Locking the recordings makes a transcription being created of one wait for us
        list(MediaFile.objects.select_for_update().filter(pk__in=media_ids).order_by('pk')
             .values_list('pk', flat=True))
        ids = chosen | set(Transcription.objects.filter(media_file_id__in=media_ids)
                           .values_list('pk', flat=True))
        transcriptions = list(
            Transcription.objects.select_for_update(of=('self',)).filter(pk__in=ids)
            .order_by('pk').select_related('media_file'))
        running = set(AutomationRun.objects.filter(
            transcription_id__in=ids, status=AutomationRun.Status.RUNNING)
            .values_list('transcription_id', flat=True))

        # Whose transcriptions of each recording were asked to move
        moving_owners = {}
        for pk, (owner_id, media_id) in seen.items():
            moving_owners.setdefault(media_id, set()).add(owner_id)

        blocked_media = set()
        reasons = {}
        candidates = []
        for transcription in transcriptions:
            if transcription.pk in chosen:
                if (seen[transcription.pk] != (transcription.owner_id, transcription.media_file_id)
                        or (expected_owner is not None
                            and transcription.owner_id != expected_owner.pk)):
                    # Moved or changed by somebody else while we waited for the locks
                    reasons[transcription.pk] = 'changed'
                    if transcription.media_file_id:
                        blocked_media.add(transcription.media_file_id)
                    candidates.append(transcription)
                    continue
            elif transcription.owner_id not in moving_owners.get(transcription.media_file_id, ()):
                # Another owner's transcription of the same recording: it stays,
                # and unless it is the new owner's, so does the recording
                if transcription.owner_id != new_owner.pk:
                    blocked_media.add(transcription.media_file_id)
                continue
            candidates.append(transcription)
            reason = _skip_reason(transcription, new_owner, running)
            reasons[transcription.pk] = reason
            if reason and reason != 'already_owned' and transcription.media_file_id:
                blocked_media.add(transcription.media_file_id)

        moved_media = set()
        for transcription in candidates:
            reason = reasons[transcription.pk]
            if not reason and transcription.media_file_id in blocked_media:
                reason = 'recording_in_use'
            if reason:
                if reason != 'already_owned':
                    skip(reason)
                continue
            old_owner = users.get(transcription.owner_id) or User.objects.select_related(
                'profile').get(pk=transcription.owner_id)
            _move_tags(transcription, new_owner)
            result['shares_ended'] += _settle_shares(transcription, old_owner, new_owner, actor, request)
            # Finished runs of the former owner's automations are their history, not the new owner's
            AutomationRun.objects.filter(transcription=transcription).exclude(
                automation__owner=new_owner).delete()
            LiveSession.objects.filter(transcription=transcription).update(owner=new_owner)
            changes = {'owner': new_owner}
            # The device upload key is unique per owner; one the new owner already uses is dropped
            if transcription.api_upload_key and Transcription.objects.filter(
                    owner=new_owner, api_upload_key=transcription.api_upload_key).exists():
                changes['api_upload_key'] = ''
            # update(), not save(): the only record of a transfer is the event
            # below, which holds ids (a model change entry would name the title)
            Transcription.objects.filter(pk=transcription.pk).update(**changes)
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

        result['files'] = MediaFile.objects.filter(pk__in=moved_media).update(owner=new_owner)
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
    return transfer(ids, new_owner, actor, request=request, expected_owner=old_owner)

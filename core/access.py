"""Who may do what with a transcription. The only place that decides it.

Views look a transcription up with get_transcription_or_404(user, pk, action);
lists use Transcription.objects.owned_by(user) / accessible_to(user). No view
filters on owner itself (core/tests/test_access.py checks that).

Today the only role handed out is OWNER. The lower roles and the flags are
the rules sharing will use; they are defined here so that every view already
states which action it performs.
"""
from dataclasses import dataclass
from enum import IntEnum

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import Transcription


class Role(IntEnum):
    NONE = 0
    VIEWER = 1
    EDITOR = 2
    MANAGER = 3
    OWNER = 4


# action -> lowest role that may perform it
ACTIONS = {
    'view': Role.VIEWER,
    'view_summary': Role.VIEWER,
    'play_audio': Role.VIEWER,
    'export': Role.VIEWER,
    'edit': Role.EDITOR,
    'flag': Role.EDITOR,
    'view_history': Role.EDITOR,
    'restore': Role.EDITOR,
    'share': Role.MANAGER,
    'manage_tags': Role.OWNER,
    'generate_summary': Role.OWNER,
    'delete_summary': Role.OWNER,
    'delete': Role.OWNER,
    'delete_media': Role.OWNER,
    'cancel': Role.OWNER,
    'retry': Role.OWNER,
}

# action -> flag that must also be set on the access
ACTION_FLAGS = {
    'view_summary': 'include_summary',
    'play_audio': 'include_audio',
    'export': 'allow_export',
}


@dataclass(frozen=True)
class Access:
    role: Role
    include_summary: bool = True
    include_audio: bool = True
    allow_export: bool = True

    def allows(self, action):
        if self.role < ACTIONS[action]:
            return False
        flag = ACTION_FLAGS.get(action)
        return flag is None or getattr(self, flag)

    @property
    def is_owner(self):
        return self.role == Role.OWNER


NO_ACCESS = Access(role=Role.NONE, include_summary=False, include_audio=False, allow_export=False)
OWNER_ACCESS = Access(role=Role.OWNER)


def is_valid_principal(user):
    """A signed-in, active, saved account. Anything else never gets access."""
    return bool(
        user is not None and user.is_authenticated and user.is_active and user.pk is not None)


def get_access(user, transcription):
    """Access of the user to the transcription (web UI rules)."""
    if not is_valid_principal(user):
        return NO_ACCESS
    if transcription.is_ephemeral:
        # Device notes are served by the device API only
        return NO_ACCESS
    if transcription.owner_id == user.pk:
        return OWNER_ACCESS
    return NO_ACCESS


def require(access, action):
    """Raise unless the access allows the action.

    No access at all is a 404 (the transcription is not revealed); access with
    too low a role is a 403.
    """
    if access.allows(action):
        return
    if access.role == Role.NONE:
        raise Http404
    raise PermissionDenied


def get_transcription_or_404(user, pk, action, queryset=None):
    """Return the transcription with its access attached as .access, or raise.

    `queryset` is an unsliced Transcription queryset (for select_related and the like).
    """
    ACTIONS[action]  # an unknown action is a programming error, not a 404
    if not is_valid_principal(user):
        raise Http404
    if queryset is None:
        queryset = Transcription.objects.all()
    transcription = get_object_or_404(queryset.visible().accessible_to(user), pk=pk)
    transcription.access = get_access(user, transcription)
    require(transcription.access, action)
    return transcription

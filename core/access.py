"""Who may do what with a transcription. The only place that decides it.

Views look a transcription up with get_transcription_or_404(user, pk, action);
lists use Transcription.objects.owned_by(user) / accessible_to(user). No view
filters on owner itself (core/tests/test_access.py checks that).

The owner has every right. A user the transcription is shared with gets the
role and the flags of the shares that reach them (models.Share, rule in
ShareQuerySet.usable_by).
"""
from dataclasses import dataclass
from enum import IntEnum

from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q
from django.db.models.functions import Now
from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import Share, SiteSettings, Transcription, WebhookDelivery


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
    share: object = None  # the Share the access comes from; None for the owner

    def allows(self, action):
        if self.role < ACTIONS[action]:
            return False
        flag = ACTION_FLAGS.get(action)
        return flag is None or getattr(self, flag)

    @property
    def is_owner(self):
        return self.role == Role.OWNER


SHARE_ROLES = {
    Share.ShareRole.VIEWER: Role.VIEWER,
    Share.ShareRole.EDITOR: Role.EDITOR,
    Share.ShareRole.MANAGER: Role.MANAGER,
}

NO_ACCESS = Access(role=Role.NONE, include_summary=False, include_audio=False, allow_export=False)
OWNER_ACCESS = Access(role=Role.OWNER)


def is_valid_principal(user):
    """A signed-in, active, saved account. Anything else never gets access."""
    return bool(
        user is not None and user.is_authenticated and user.is_active and user.pk is not None)


def role_cap(scope, site):
    """Highest role a share of this scope may give right now."""
    cap = SHARE_ROLES.get(site.sharing_max_role, Role.EDITOR)
    if scope == Share.Scope.ORG:
        cap = min(cap, SHARE_ROLES.get(site.sharing_org_link_max_role, Role.VIEWER), Role.EDITOR)
    elif scope == Share.Scope.GROUP:
        cap = min(cap, SHARE_ROLES.get(site.sharing_group_max_role, Role.VIEWER), Role.EDITOR)
    return cap


def effective_role(share, site):
    """Role of the share after the limits of the administrator, who may lower
    them later; existing shares follow."""
    return min(SHARE_ROLES[share.role], role_cap(share.scope, site))


def combine(shares, site):
    """Access from all usable shares of one user to one transcription: the
    highest role, the flags added up. `share` is the one with the highest role."""
    shares = list(shares)
    if not shares:
        return NO_ACCESS
    best = max(shares, key=lambda share: (effective_role(share, site), share.scope == Share.Scope.USER))
    return Access(
        role=effective_role(best, site),
        include_summary=any(share.include_summary for share in shares),
        include_audio=any(share.include_audio for share in shares),
        allow_export=any(share.allow_export for share in shares),
        share=best)


def get_access(user, transcription):
    """Access of the user to the transcription (web UI rules)."""
    if not is_valid_principal(user):
        return NO_ACCESS
    if transcription.is_ephemeral:
        # Device notes are served by the device API only
        return NO_ACCESS
    if transcription.owner_id == user.pk:
        return OWNER_ACCESS
    shares = Share.objects.usable_by(user).filter(transcription=transcription)
    return combine(shares, SiteSettings.get())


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


def still_allowed(user, action):
    """Check for code that writes under the row lock: raises unless the user may
    perform the action on the (freshly read) transcription right now."""
    def authorize(transcription):
        require(get_access(user, transcription), action)
    return authorize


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


def api_readable(user):
    """Transcriptions an API caller may read: own, or shared with export allowed.

    The one authorized queryset of the read API (list, search, detail, content).
    Device notes (ephemeral) are never included.
    """
    if not is_valid_principal(user):
        return Transcription.objects.none()
    exportable = Share.objects.usable_by(user).filter(allow_export=True).values('transcription_id')
    return Transcription.objects.visible().filter(Q(owner=user) | Q(pk__in=exportable))


def api_announced(user):
    """Transcriptions an `automation` API key may read: only what a webhook announced.

    The user's own, non-ephemeral transcriptions for which one WebhookDelivery
    row of the same user has an open read window. The row's status does not
    matter, nor whether its endpoint or run still exist: the window alone is
    the grant. Everything else is indistinguishable from "does not exist".
    The window is compared with the database clock when the query runs, not
    with a time taken when the queryset was built.
    """
    if not is_valid_principal(user):
        return Transcription.objects.none()
    announced = WebhookDelivery.objects.filter(
        transcription=OuterRef('pk'), owner=user, readable_until__gt=Now())
    return Transcription.objects.visible().filter(owner=user).filter(Exists(announced))


def api_readable_for_scope(user, scope):
    """The read queryset for an API key's effective scope (`read` or `automation`).

    Any other scope reads nothing.
    """
    if scope == 'read':
        return api_readable(user)
    if scope == 'automation':
        return api_announced(user)
    return Transcription.objects.none()


def api_summary_visible_q(user):
    """Q over Transcription: rows whose summary the user may see (same rule as
    api_summary_visible_ids, for use inside a larger query)."""
    if not is_valid_principal(user):
        return Q(pk__in=[])
    with_summary = Share.objects.usable_by(user).filter(include_summary=True).values('transcription_id')
    return Q(owner=user) | Q(pk__in=with_summary)


def api_summary_visible_ids(user, ids):
    """Subset of ids whose summary the user may see: own, or any usable share
    that includes summaries (flags add up across shares, see combine). One query."""
    ids = list(ids)
    if not ids or not is_valid_principal(user):
        return set()
    with_summary = Share.objects.usable_by(user).filter(include_summary=True).values('transcription_id')
    return set(
        Transcription.objects.filter(pk__in=ids)
        .filter(Q(owner=user) | Q(pk__in=with_summary))
        .values_list('pk', flat=True))

from asgiref.sync import sync_to_async
from django.contrib.auth.backends import ModelBackend


def has_sso_identity(user):
    """True when the account is linked to an SSO identity."""
    return user.identities.exists()


class PasswordBackend(ModelBackend):
    """Password sign-in that refuses accounts linked to SSO.

    An account with a UserIdentity row signs in through its identity provider
    only, on the login page and in the Django admin, superusers included. The
    refusal looks like any wrong password to the caller; the reason goes to the
    audit log only. Session loading (get_user) is left untouched.
    """

    def _refuse(self, request, user):
        from accounts.models import AuditEvent
        AuditEvent.log(
            AuditEvent.EventType.LOGIN_FAILED,
            request=request,
            user=None,
            details={'reason': 'sso_account', 'user_id': user.pk},
        )
        if request is not None:
            request.sso_password_refused = True

    def authenticate(self, request, username=None, password=None, **kwargs):
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None and has_sso_identity(user):
            self._refuse(request, user)
            return None
        return user

    async def aauthenticate(self, request, username=None, password=None, **kwargs):
        user = await super().aauthenticate(request, username=username, password=password, **kwargs)
        if user is not None and await sync_to_async(has_sso_identity)(user):
            await sync_to_async(self._refuse)(request, user)
            return None
        return user

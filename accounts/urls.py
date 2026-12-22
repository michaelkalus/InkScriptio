from django.contrib.auth import views as auth_views
from django.urls import path
from . import views


class LocalPasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    """Reset page that treats an account linked to SSO as an invalid link.

    An old, still valid token must not give such an account a usable password.
    """

    def get_user(self, uidb64):
        from .backends import has_sso_identity
        user = super().get_user(uidb64)
        if user is not None and has_sso_identity(user):
            return None
        return user


app_name = 'accounts'

urlpatterns = [
    path('login/', views.login, name='login'),
    path('logout/', views.logout, name='logout'),
    # Password reset (used by welcome email)
    path('reset/<uidb64>/<token>/',
         LocalPasswordResetConfirmView.as_view(
             template_name='registration/password_reset_confirm.html',
             success_url='/accounts/login/',
         ),
         name='password_reset_confirm'),
    # Microsoft OAuth2 for SharePoint integration
    path('microsoft/login/', views.microsoft_login, name='microsoft_login'),
    path('microsoft/callback/', views.microsoft_callback, name='microsoft_callback'),
    path('microsoft/disconnect/', views.microsoft_disconnect, name='microsoft_disconnect'),
]

from django.contrib.auth.views import redirect_to_login
from django.middleware.locale import LocaleMiddleware
from django.shortcuts import redirect
from django.utils import translation


class UserLanguageMiddleware(LocaleMiddleware):
    """
    Extends Django's LocaleMiddleware to check UserProfile.language.
    Priority: URL prefix > UserProfile.language > session > Accept-Language > default
    """

    def process_request(self, request):
        super().process_request(request)

        if hasattr(request, 'user') and request.user.is_authenticated:
            try:
                profile = request.user.userprofile
                if profile.language:
                    url_lang = translation.get_language_from_path(request.path_info)
                    if not url_lang:
                        translation.activate(profile.language)
                        request.LANGUAGE_CODE = profile.language
            except Exception:
                pass


class HtmxLoginMiddleware:
    """
    Middleware that handles login redirects for HTMX requests.
    If a user is not authenticated and makes an HTMX request that requires login,
    this middleware triggers a full page redirect via HX-Redirect header
    instead of rendering the login page inside the HTMX target.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        # Check if the view requires login (usually handled by decorators, but we check user status)
        # Note: This logic depends on how login_required is applied. 
        # A more robust way is to catch the 302 redirect to login URL in process_response.
        pass

    def process_response(self, request, response):
        # Check if response is a redirect to the login page
        if response.status_code == 302 and settings.LOGIN_URL in response['Location']:
            # Check if it's an HTMX request
            if request.headers.get('HX-Request'):
                # Modify response to use HTMX redirect
                response['HX-Redirect'] = response['Location']
                # Keep status 302 or change to 200/204 to prevent browser from following it automatically before HTMX sees header?
                # HTMX handles 302 by following it unless configured otherwise, but HX-Redirect takes precedence.
                # Ideally, we return a 200 OK with HX-Redirect to stop the fetch and force window change.
                response.status_code = 200
        return response

from django.conf import settings


class PermissionsPolicyMiddleware:
    """
    Add Permissions-Policy header to every response.

    Disables all browser features the app does not use.
    Microphone is allowed on self for the live recording feature.
    """

    _POLICY = (
        "camera=(), "
        "geolocation=(), "
        "payment=(), "
        "usb=(), "
        "accelerometer=(), "
        "gyroscope=(), "
        "magnetometer=(), "
        "microphone=(self)"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["Permissions-Policy"] = self._POLICY
        return response

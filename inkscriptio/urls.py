from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.conf.urls.i18n import i18n_patterns
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.translation import gettext as _
from accounts import views as accounts_views
from core import views as core_views
from core import api_views


def handler403(request, exception=None):
    """Custom 403 handler for rate limiting and permission errors."""
    if request.path.startswith('/api/v1/'):
        if 'Ratelimited' in str(type(exception).__name__) or 'ratelimit' in str(exception).lower():
            response = JsonResponse({'error': 'rate limited'}, status=429)
            response['Retry-After'] = '60'
            return response
        return JsonResponse({'error': 'forbidden'}, status=403)
    if request.path.startswith('/api/device/'):
        if 'Ratelimited' in str(type(exception).__name__) or 'ratelimit' in str(exception).lower():
            return JsonResponse({'error': 'rate limited'}, status=429)
        return JsonResponse({'error': 'forbidden'}, status=403)
    # Check if it's a rate limit exception
    if 'Ratelimited' in str(type(exception).__name__) or 'ratelimit' in str(exception).lower():
        if request.headers.get('X-Upload-Batch') == '1':
            # Browser upload queue: it reads JSON and stops sending the remaining files
            return JsonResponse({
                'ok': False,
                'code': 'rate_limited',
                'error': str(_('Hourly upload limit reached. Try again later.')),
            }, status=429)
        return render(request, '403_ratelimit.html', status=429)
    return render(request, '403.html', status=403)


def security_txt(request):
    """RFC 9116 security.txt, published only when SECURITY_CONTACT is configured."""
    contact = settings.SECURITY_CONTACT
    if not contact:
        raise Http404
    canonical = f"{settings.SITE_URL.rstrip('/')}/.well-known/security.txt"
    content = (
        f"Contact: {contact}\n"
        "Preferred-Languages: en, cs\n"
        f"Canonical: {canonical}\n"
    )
    return HttpResponse(content, content_type="text/plain")


# Non-i18n patterns: OIDC callbacks must have stable URLs, language switcher endpoint
urlpatterns = [
    path('.well-known/security.txt', security_txt),
    path('oidc/', include('mozilla_django_oidc.urls')),
    path('i18n/setlang/', core_views.set_language, name='set_language'),  # custom - before generic
    path('i18n/', include('django.conf.urls.i18n')),
    
    # User Manual - public, served via Django view (Czech at the root, English in en/)
    path('manual/', core_views.user_manual, name='user_manual'),
    path('manual/<path:path>', core_views.user_manual),

    # Demo magic link - outside i18n (no language prefix)
    path('demo/<path:token>/', accounts_views.demo_login, name='demo_login'),

    path('api/v1/', include('core.api_v1.urls')),

    # Device API — Bearer token auth, exact no-slash paths (device contract)
    path('api/device/ping', api_views.ping, name='api_device_ping'),
    path('api/device/recordings', api_views.upload_recording,
         name='api_device_recordings'),
    path('api/device/recordings/<str:job_id>', api_views.recording_status,
         name='api_device_recording_status'),
    path('api/device/notes', api_views.upload_note, name='api_device_notes'),
    path('api/device/notes/<str:job_id>', api_views.recording_status,
         name='api_device_note_status'),
]

# i18n-wrapped patterns: admin, accounts, core app
urlpatterns += i18n_patterns(
    path(settings.ADMIN_URL, admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('', include('core.urls')),
)

handler403 = handler403

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])

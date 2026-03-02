from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import render


def handler403(request, exception=None):
    """Custom 403 handler for rate limiting and permission errors."""
    # Check if it's a rate limit exception
    if 'Ratelimited' in str(type(exception).__name__) or 'ratelimit' in str(exception).lower():
        return render(request, '403_ratelimit.html', status=429)
    return render(request, '403.html', status=403)


urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),  # Custom admin URL from settings
    path('accounts/', include('accounts.urls')),
    path('oidc/', include('mozilla_django_oidc.urls')),
    path('', include('core.urls')),
]

handler403 = handler403

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])

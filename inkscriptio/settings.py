"""
Django settings for InkScriptio project.
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from django.utils.translation import gettext_lazy as _

from inkscriptio.cache_config import cache_settings

load_dotenv(os.getenv('ENV_FILE', '.env'))

BASE_DIR = Path(__file__).resolve().parent.parent

# Secure by default: DEBUG is off unless explicitly enabled (set DEBUG=True for development).
DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'

_INSECURE_DEV_SECRET_KEY = 'django-insecure-dev-key-change-in-production'
SECRET_KEY = os.getenv('SECRET_KEY', '') or _INSECURE_DEV_SECRET_KEY

# Refuse to start a production instance with a missing or placeholder secret key
# (the value from .env.example or the development fallback).
if not DEBUG and (
    SECRET_KEY == _INSECURE_DEV_SECRET_KEY
    or SECRET_KEY.lower().startswith(('change-me', 'changeme', 'django-insecure'))
):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured(
        'SECRET_KEY is missing or still a placeholder. Generate one with: '
        'python -c "from django.core.management.utils import get_random_secret_key; '
        'print(get_random_secret_key())" and set it in .env '
        '(or set DEBUG=True for local development).'
    )

ALLOWED_HOSTS = [h.strip() for h in os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if h.strip()]

# CSRF trusted origins (for ngrok, external domains)
# Format: https://domain.com (with protocol!)
CSRF_TRUSTED_ORIGINS = [
    origin.strip() for origin in
    os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
]

# Application definition
INSTALLED_APPS = [
    'daphne',    # ASGI server — must be first
    'unfold',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party apps
    'auditlog',
    'channels',  # Django Channels
    'mozilla_django_oidc',  # Azure AD SSO (OpenID Connect)
    # Local apps
    'core',
    'accounts',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'csp.middleware.CSPMiddleware',
    'core.middleware.PermissionsPolicyMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middleware.UserLanguageMiddleware',
    'auditlog.middleware.AuditlogMiddleware',
    'core.middleware.HtmxLoginMiddleware',
    'accounts.oidc.ConditionalSessionRefresh',  # OIDC session refresh (only when SSO enabled)
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'inkscriptio.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.template.context_processors.i18n',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.app_meta',
            ],
        },
    },
]

WSGI_APPLICATION = 'inkscriptio.wsgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': os.getenv('DB_ENGINE', 'django.db.backends.sqlite3'),
        'NAME': os.getenv('DB_NAME', BASE_DIR / 'db.sqlite3'),
        'USER': os.getenv('DB_USER', ''),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', ''),
        'PORT': os.getenv('DB_PORT', ''),
    }
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en'
TIME_ZONE = 'Europe/Prague'
USE_I18N = True
USE_TZ = True
LOCALE_PATHS = [BASE_DIR / 'locale']

LANGUAGES = [
    ('en', _('English')),
    ('cs', _('Čeština')),
]

LOCALE_PATHS = [
    BASE_DIR / 'locale',
]

# Static files
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# Media files (uploads)
MEDIA_URL = 'media/'
# MEDIA_ROOT env: the native macOS worker points this at the Docker media bind mount
MEDIA_ROOT = os.getenv('MEDIA_ROOT', str(BASE_DIR / 'media'))

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Django Unfold admin theme
from django.templatetags.static import static
from django.urls import reverse_lazy

UNFOLD = {
    "SITE_TITLE": "InkScriptio",
    "SITE_HEADER": "InkScriptio",
    # Language switch in the user menu; posts to our set_language view,
    # which also saves the choice to the user profile
    "SHOW_LANGUAGES": True,
    "SITE_LOGO": {
        "light": lambda request: static("inkscriptio_logo_navbar.png"),
        "dark": lambda request: static("inkscriptio_logo_navbar.png"),
    },
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "sizes": "32x32",
            "type": "image/png",
            "href": lambda request: static("favicon.png"),
        },
    ],
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": _("System"),
                "items": [
                    {
                        "title": _("Site Settings"),
                        "link": reverse_lazy("admin:core_sitesettings_changelist"),
                    },
                    {
                        "title": _("Users"),
                        "link": reverse_lazy("admin:auth_user_changelist"),
                    },
                    {
                        "title": _("Groups"),
                        "link": reverse_lazy("admin:auth_group_changelist"),
                    },
                    {
                        "title": _("Organizations"),
                        "link": reverse_lazy("admin:accounts_organization_changelist"),
                    },
                    {
                        "title": _("SSO Identities"),
                        "link": reverse_lazy("admin:accounts_useridentity_changelist"),
                    },
                    {
                        "title": _("Shares"),
                        "link": reverse_lazy("admin:core_share_changelist"),
                    },
                    {
                        "title": _("Sharing groups"),
                        "link": reverse_lazy("admin:core_sharegroup_changelist"),
                    },
                ],
            },
            {
                "title": _("Content"),
                "items": [
                    {
                        "title": _("Transcriptions"),
                        "link": reverse_lazy("admin:core_transcription_changelist"),
                    },
                    {
                        "title": _("Media Files"),
                        "link": reverse_lazy("admin:core_mediafile_changelist"),
                    },
                    {
                        "title": _("Generated Content"),
                        "link": reverse_lazy("admin:core_aitoolresult_changelist"),
                    },
                ],
            },
            {
                "title": _("AI & Templates"),
                "items": [
                    {
                        "title": _("Summary Templates"),
                        "link": reverse_lazy("admin:core_summarytemplate_changelist"),
                    },
                ],
            },
            {
                "title": _("Statistics & Logs"),
                "items": [
                    {
                        "title": _("Transcription Logs"),
                        "link": reverse_lazy("admin:core_transcriptionlog_changelist"),
                    },
                    {
                        "title": _("Summary Logs"),
                        "link": reverse_lazy("admin:core_summarylog_changelist"),
                    },
                    {
                        "title": _("Audit Events"),
                        "link": reverse_lazy("admin:accounts_auditevent_changelist"),
                    },
                    {
                        "title": _("Usage Report"),
                        "link": reverse_lazy("admin:sitesettings_usage_report"),
                    },
                ],
            },
        ],
    },
    "COLORS": {
        "primary": {
            "50": "oklch(0.963 0.006 255.582)",
            "100": "oklch(0.909 0.017 250.913)",
            "200": "oklch(0.815 0.032 248.258)",
            "300": "oklch(0.720 0.048 247.531)",
            "400": "oklch(0.622 0.064 246.709)",
            "500": "oklch(0.526 0.069 248.597)",
            "600": "oklch(0.440 0.061 250.165)",
            "700": "oklch(0.366 0.051 253.397)",
            "800": "oklch(0.293 0.040 254.754)",
            "900": "oklch(0.229 0.030 259.040)",
            "950": "oklch(0.172 0.019 259.669)",
        },
    },
}

# Login URLs
LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'core:dashboard'
LOGOUT_REDIRECT_URL = 'accounts:login'

# Authentication backends — OIDC first, then standard Django
AUTHENTICATION_BACKENDS = [
    'accounts.oidc.InkscriptioOIDCBackend',
    'accounts.backends.PasswordBackend',
]

# Whisper configuration
WHISPER_DEVICE = os.getenv('WHISPER_DEVICE', 'cpu')
WHISPER_COMPUTE = os.getenv('WHISPER_COMPUTE', 'int8')
WHISPER_DEFAULT_MODEL = os.getenv('WHISPER_DEFAULT_MODEL', 'base')
WHISPER_MODELS_DIR = os.getenv('WHISPER_MODELS_DIR', str(BASE_DIR / 'models' / 'whisper'))
WHISPER_LOCAL_FILES_ONLY = os.getenv('WHISPER_LOCAL_FILES_ONLY', 'False').lower() == 'true'
WHISPERX_HF_TOKEN = os.getenv('WHISPERX_HF_TOKEN', '')  # Required for pyannote model download
# Voice activity detector that decides which audio WhisperX transcribes:
# 'silero' (default) or 'pyannote' (WhisperX's own default, skips more speech)
WHISPERX_VAD_METHOD = os.getenv('WHISPERX_VAD_METHOD', 'silero').strip().lower()
PYANNOTE_MODELS_DIR = os.getenv('PYANNOTE_MODELS_DIR', str(BASE_DIR / 'models' / 'pyannote'))
QWEN3_MODELS_DIR = os.getenv('QWEN3_MODELS_DIR', str(BASE_DIR / 'models' / 'qwen3'))
PARAKEET_MODELS_DIR = os.getenv('PARAKEET_MODELS_DIR', str(BASE_DIR / 'models' / 'parakeet'))
CANARY_MODELS_DIR = os.getenv('CANARY_MODELS_DIR', str(BASE_DIR / 'models' / 'canary'))
# Apple Silicon: WHISPER_DEVICE=mps in the native macOS worker selects MLX backends
# (core/apple_silicon.py). LOCAL_WORKER_PLATFORM=macos in the web container limits the
# offered local models to those the macOS worker supports.
LOCAL_WORKER_PLATFORM = os.getenv('LOCAL_WORKER_PLATFORM', '').strip().lower()
MLX_MODELS_DIR = os.getenv('MLX_MODELS_DIR', str(BASE_DIR / 'models' / 'mlx'))
# Phonon 2.5 on the macOS worker (core/phonon.py): own virtual environment and model
# directory, both prepared by scripts/setup_phonon.sh. FERMION_DEVICE: cpu or mlx.
PHONON_VENV = os.getenv('PHONON_VENV', '').strip() or str(BASE_DIR / '.venv-phonon')
PHONON_MODELS_DIR = os.getenv('PHONON_MODELS_DIR', str(BASE_DIR / 'models' / 'phonon'))
PHONON_DEVICE = os.getenv('FERMION_DEVICE', '').strip().lower() or 'cpu'

# Optional shared GPU lock (hosts where other projects use the same GPU; see README)
GPU_LOCK_DIR = os.getenv('GPU_LOCK_DIR', '')
GPU_LOCK_UNLOAD_OLLAMA = os.getenv('GPU_LOCK_UNLOAD_OLLAMA', 'True').lower() == 'true'
GPU_LOCK_SUMMARY = os.getenv('GPU_LOCK_SUMMARY', 'True').lower() == 'true'
GPU_LOCK_STALE_SECONDS = int(os.getenv('GPU_LOCK_STALE_SECONDS', '7200'))
GPU_LOCK_UNLOAD_TIMEOUT = int(os.getenv('GPU_LOCK_UNLOAD_TIMEOUT', '60'))

# Email configuration
EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True').lower() == 'true'
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'InkScriptio <noreply@example.com>')
SITE_URL = os.getenv('SITE_URL', 'http://localhost:8000')

# Contact published at /.well-known/security.txt (RFC 9116). Empty = endpoint returns 404.
# Example: SECURITY_CONTACT=mailto:security@example.com
SECURITY_CONTACT = os.getenv('SECURITY_CONTACT', '')

# Chunking configuration for large files
CHUNKING_THRESHOLD_MINUTES = 15      # Activate chunking for files > 15 min
CHUNK_MAX_RETRIES = 3                # Number of retry attempts per chunk
CHUNK_RETRY_BACKOFF = [10, 30, 60]   # Seconds between retries

# Celery configuration
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0')
CELERY_RESULT_BACKEND = os.getenv('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'

# Celery Routing
CELERY_TASK_ROUTES = {
    'core.tasks.transcribe_audio': {'queue': 'celery'},
    'core.tasks.transcribe_local_task': {'queue': 'local_queue'},
    'core.tasks.transcribe_cloud_task': {'queue': 'celery'},
    'core.tasks.generate_summary_task': {'queue': 'summary_queue'},
    'core.tasks.extract_audio_task': {'queue': 'local_queue'},
    'core.tasks.post_process_live_recording': {'queue': 'local_queue'},
    'core.tasks.advance_run': {'queue': 'celery'},
    'core.tasks.reconcile_automation_runs': {'queue': 'celery'},
}
# Note: Docker runs 3 workers (see docker-compose.yml):
# celery-local:   -Q local_queue --concurrency=1    (GPU transcription)
# celery-summary: -Q summary_queue --concurrency=1  (Ollama summarization)
# celery-cloud:   -Q celery --concurrency=4          (cloud APIs)

# Django Channels (ASGI / WebSocket)
ASGI_APPLICATION = 'inkscriptio.asgi.application'
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0')],
        },
    },
}

# File upload limits
FILE_UPLOAD_MAX_MEMORY_SIZE = 100 * 1024 * 1024  # 100 MB
DATA_UPLOAD_MAX_MEMORY_SIZE = 100 * 1024 * 1024  # 100 MB

# Device/API upload limit in MB (1h WAV 16kHz mono ~= 115 MB)
API_MAX_UPLOAD_MB = int(os.getenv('API_MAX_UPLOAD_MB', '200'))

# URL download (upload by link): refuse private/internal destinations (SSRF guard).
# Set to True only if recordings are fetched from hosts on your own network.
URL_DOWNLOAD_ALLOW_PRIVATE = os.getenv('URL_DOWNLOAD_ALLOW_PRIVATE', 'False').lower() == 'true'

# Allowed upload formats
ALLOWED_AUDIO_TYPES = ['audio/mpeg', 'audio/wav', 'audio/flac', 'audio/ogg', 'application/ogg', 'audio/m4a', 'audio/x-m4a', 'audio/webm']
ALLOWED_VIDEO_TYPES = ['video/mp4', 'video/webm', 'video/quicktime', 'video/x-msvideo']

# Azure AD configuration for SharePoint/OneDrive integration (optional)
# Register app at: https://portal.azure.com -> App registrations
# Required API permissions (Delegated): Files.Read, User.Read
AZURE_AD_CLIENT_ID = os.getenv('AZURE_AD_CLIENT_ID', '')
AZURE_AD_CLIENT_SECRET = os.getenv('AZURE_AD_CLIENT_SECRET', '')
AZURE_AD_TENANT_ID = os.getenv('AZURE_AD_TENANT_ID', 'common')  # 'common' for multi-tenant
AZURE_AD_REDIRECT_URI = os.getenv('AZURE_AD_REDIRECT_URI', 'http://127.0.0.1:8000/accounts/microsoft/callback/')

# =============================================================================
# Azure AD SSO (OpenID Connect) — separate from SharePoint integration
# =============================================================================
# Register a NEW app at: https://portal.azure.com -> App registrations
# Required: Redirect URI = https://<domain>/oidc/callback/
# Token configuration: Add "groups" claim (Security groups)
# API permissions (Delegated): openid, email, profile

OIDC_RP_CLIENT_ID = os.getenv('AZURE_SSO_CLIENT_ID', '')
OIDC_RP_CLIENT_SECRET = os.getenv('AZURE_SSO_CLIENT_SECRET', '')

_sso_tenant = os.getenv('AZURE_SSO_TENANT_ID', '')
if _sso_tenant:
    OIDC_OP_AUTHORIZATION_ENDPOINT = f'https://login.microsoftonline.com/{_sso_tenant}/oauth2/v2.0/authorize'
    OIDC_OP_TOKEN_ENDPOINT = f'https://login.microsoftonline.com/{_sso_tenant}/oauth2/v2.0/token'
    OIDC_OP_JWKS_ENDPOINT = f'https://login.microsoftonline.com/{_sso_tenant}/discovery/v2.0/keys'
    OIDC_OP_USER_ENDPOINT = 'https://graph.microsoft.com/oidc/userinfo'
else:
    # Placeholders — SSO won't work without tenant ID, but app starts without errors
    OIDC_OP_AUTHORIZATION_ENDPOINT = ''
    OIDC_OP_TOKEN_ENDPOINT = ''
    OIDC_OP_JWKS_ENDPOINT = ''
    OIDC_OP_USER_ENDPOINT = ''

# ID tokens of another tenant are refused (empty = not checked)
OIDC_EXPECTED_TENANT_ID = _sso_tenant

OIDC_RP_SIGN_ALGO = 'RS256'
OIDC_RP_SCOPES = 'openid email profile'

# Where to redirect after successful OIDC login
OIDC_LOGIN_REDIRECT_URL = 'core:dashboard'
OIDC_LOGIN_REDIRECT_URL_FAILURE = 'accounts:login'

# Session renewal — re-validate OIDC token periodically
OIDC_RENEW_ID_TOKEN_EXPIRY_SECONDS = 15 * 60  # 15 minutes

# Use Authorization Code Flow with PKCE
OIDC_USE_PKCE = True

# Logout — redirect to Azure AD logout
if _sso_tenant:
    OIDC_OP_LOGOUT_URL_METHOD = 'accounts.oidc.provider_logout_url'

# =============================================================================
# SECURITY SETTINGS (Production)
# =============================================================================
# These settings are applied only when DEBUG=False

if not DEBUG:
    # HTTPS/TLS - redirect all HTTP to HTTPS
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'True').lower() in ('true', '1', 'yes')
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    USE_X_FORWARDED_HOST = True

    # HSTS - tell browsers to only use HTTPS
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

    # Cookie security - always Secure when behind HTTPS (reverse proxy handles TLS)
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True  # Prevent JavaScript access
    SESSION_COOKIE_SAMESITE = 'Lax'  # CSRF protection

    # CSRF cookie security
    CSRF_COOKIE_SECURE = True
    CSRF_COOKIE_HTTPONLY = True
    CSRF_COOKIE_SAMESITE = 'Lax'

    # Additional security headers
    SECURE_CONTENT_TYPE_NOSNIFF = True  # Prevent MIME type sniffing
    SECURE_BROWSER_XSS_FILTER = True  # Enable XSS filter
    X_FRAME_OPTIONS = 'DENY'  # Prevent clickjacking

# =============================================================================
# CONTENT SECURITY POLICY (CSP)
# =============================================================================
# Using django-csp 4.0+ dict-based configuration with nonces for inline scripts
from csp.constants import NONE, SELF, NONCE

CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": [SELF],
        "script-src": [SELF, NONCE, "https://cdn.tailwindcss.com", "https://unpkg.com", "'unsafe-eval'"],
        "style-src": [SELF, "'unsafe-inline'", "https://cdn.tailwindcss.com", "https://fonts.googleapis.com"],
        "img-src": [SELF, "data:", "blob:"],
        "media-src": [SELF, "blob:"],
        "font-src": [SELF, "https://fonts.gstatic.com"],
        "connect-src": [SELF],
        "frame-ancestors": [NONE],
        "form-action": [SELF, "https://login.microsoftonline.com"],
        "base-uri": [SELF],
    }
}

# Rate limiting configuration (django-ratelimit)
# Rates: 'X/s' (per second), 'X/m' (per minute), 'X/h' (per hour), 'X/d' (per day)
RATELIMIT_ENABLE = True
RATELIMIT_USE_CACHE = 'default'
# Behind a reverse proxy REMOTE_ADDR is the proxy itself, which would put every
# client into one bucket. Use the same trusted (rightmost X-Forwarded-For) IP as
# the audit log.
RATELIMIT_IP_META_KEY = 'core.utils.get_client_ip'
RATELIMIT_VIEW_RATE = '100/m'  # Default rate for views
RATELIMIT_UPLOAD_RATE = '30/h'  # Uploads per user and hour; every file of a multi-file upload counts
RATELIMIT_EXTRACT_RATE = '10/h'  # Audio extractions from video per user and hour
# Largest file the browser offers to upload, in MB. Keep it in step with the reverse proxy
# (client_max_body_size in docker/nginx.conf); 0 switches the check in the browser off.
UPLOAD_MAX_FILE_MB = int(os.getenv('UPLOAD_MAX_FILE_MB', '500'))
RATELIMIT_LOGIN_RATE = '5/m'  # Login attempts limit

# Cache for rate-limit counters and short-lived tokens. Empty CACHE_URL = in-process
# cache (lost on restart, 300 entries, not shared between processes); set
# CACHE_URL=redis://redis:6379/1 to keep it in Redis (database 0 belongs to Celery).
CACHES = cache_settings(os.getenv('CACHE_URL', ''), testing=len(sys.argv) > 1 and sys.argv[1] == 'test')

# =============================================================================
# ADMIN CONFIGURATION
# =============================================================================
# Custom admin URL path (security through obscurity - not primary defense)
ADMIN_URL = os.getenv('ADMIN_URL', 'admin/')

# =============================================================================
# LOGGING CONFIGURATION
# =============================================================================
LOG_DIR = BASE_DIR / 'logs'
LOG_DIR.mkdir(exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {asctime} {name} {message}',
            'style': '{',
        },
        'security': {
            'format': '{levelname} {asctime} {name} {message} [ip:{ip}] [user:{user}]',
            'style': '{',
        },
    },
    'filters': {
        'require_debug_false': {
            '()': 'django.utils.log.RequireDebugFalse',
        },
        'require_debug_true': {
            '()': 'django.utils.log.RequireDebugTrue',
        },
    },
    'handlers': {
        'console': {
            'level': 'DEBUG' if DEBUG else 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
        'file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': LOG_DIR / 'inkscriptio.log',
            'maxBytes': 10 * 1024 * 1024,  # 10 MB
            'backupCount': 5,
            'formatter': 'verbose',
        },
        'security_file': {
            'level': 'WARNING',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': LOG_DIR / 'security.log',
            'maxBytes': 10 * 1024 * 1024,  # 10 MB
            'backupCount': 10,
            'formatter': 'verbose',
        },
        'error_file': {
            'level': 'ERROR',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': LOG_DIR / 'errors.log',
            'maxBytes': 10 * 1024 * 1024,  # 10 MB
            'backupCount': 5,
            'formatter': 'verbose',
        },
        'mail_admins': {
            'level': 'ERROR',
            'filters': ['require_debug_false'],
            'class': 'django.utils.log.AdminEmailHandler',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': True,
        },
        'django.security': {
            'handlers': ['console', 'security_file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console', 'error_file', 'mail_admins'],
            'level': 'ERROR',
            'propagate': False,
        },
        'core': {
            'handlers': ['console', 'file'],
            'level': 'DEBUG' if DEBUG else 'INFO',
            'propagate': False,
        },
        'accounts': {
            'handlers': ['console', 'file', 'security_file'],
            'level': 'INFO',
            'propagate': False,
        },
        'celery': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'inkscriptio': {
            'handlers': ['console', 'file'],
            'level': 'DEBUG' if DEBUG else 'INFO',
            'propagate': False,
        },
    },
}

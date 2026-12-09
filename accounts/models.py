import hashlib
import secrets
import uuid

from django.db import models
from django.contrib.auth.models import User
from django.utils.translation import gettext, gettext_lazy as _

from auditlog.registry import auditlog


class AuditEvent(models.Model):
    """
    Custom audit events for user actions that aren't model changes.
    Complements django-auditlog which tracks model CRUD operations.
    """

    class EventType(models.TextChoices):
        LOGIN_SUCCESS = 'login_success', _('Login Success')
        LOGIN_FAILED = 'login_failed', _('Login Failed')
        LOGOUT = 'logout', _('Logout')
        UPLOAD_FILE = 'upload_file', _('File Upload')
        UPLOAD_URL = 'upload_url', _('URL Download')
        TRANSCRIPTION_CANCEL = 'transcription_cancel', _('Transcription Cancelled')
        TRANSCRIPTION_DELETE = 'transcription_delete', _('Transcription Deleted')
        DELETE_MEDIA = 'delete_media', _('Media File Deleted')
        RENAME_MEDIA = 'rename_media', _('Media File Renamed')
        GENERATE_SUMMARY = 'generate_summary', _('Summary Generated')
        CREATE_TEMPLATE = 'create_template', _('Template Created')
        EDIT_TEMPLATE = 'edit_template', _('Template Edited')
        DELETE_TEMPLATE = 'delete_template', _('Template Deleted')
        EXPORT_SUMMARY = 'export_summary', _('Summary Exported')
        EXPORT_TRANSCRIPTION = 'export_transcription', _('Transcription Exported')
        EMAIL_SENT = 'email_sent', _('Email Sent')
        EXTRACT_AUDIO = 'extract_audio', _('Audio Extracted')
        LIVE_RECORDING_START = 'live_start', _('Live Recording Started')
        LIVE_RECORDING_STOP = 'live_stop', _('Live Recording Stopped')
        SSO_LOGIN_SUCCESS = 'sso_login_success', _('SSO Login Success')
        SSO_LOGIN_FAILED = 'sso_login_failed', _('SSO Login Failed')
        TAG_ADD = 'tag_add', _('Tag Added')
        TAG_REMOVE = 'tag_remove', _('Tag Removed')
        USER_DELETED = 'user_deleted', _('User Deleted')
        DEMO_LOGIN = 'demo_login', _('Demo Login')
        DEMO_LOGIN_FAILED = 'demo_login_failed', _('Demo Login Failed')
        API_KEY_CREATED = 'api_key_created', _('API Key Created')
        API_KEY_REVOKED = 'api_key_revoked', _('API Key Revoked')
        API_UPLOAD = 'api_upload', _('API Upload')
        API_AUTH_FAILED = 'api_auth_failed', _('API Auth Failed')
        RETENTION_CLEANUP = 'retention_cleanup', _('Retention Cleanup')
        AUDIT_LOG_CLEANUP = 'audit_log_cleanup', _('Audit Log Cleanup')
        AUTOMATION_CREATED = 'automation_created', _('Automation Created')
        AUTOMATION_UPDATED = 'automation_updated', _('Automation Updated')
        AUTOMATION_DELETED = 'automation_deleted', _('Automation Deleted')
        AUTOMATION_RUN = 'automation_run', _('Automation Run')
        AUTOMATION_EXTERNAL_SEND = 'automation_external_send', _('Automation External Send')

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_events',
        help_text=_('User who performed the action (null for failed logins)')
    )
    username = models.CharField(
        max_length=150,
        blank=True,
        help_text=_('Username (stored separately for failed login attempts)')
    )
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    details = models.JSONField(
        default=dict,
        blank=True,
        help_text=_('Additional event details (filename, file_size, etc.)')
    )
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = _('Audit Event')
        verbose_name_plural = _('Audit Events')
        indexes = [
            models.Index(fields=['event_type', 'timestamp']),
            models.Index(fields=['user', 'timestamp']),
        ]

    def __str__(self):
        user_str = self.user.username if self.user else self.username or 'anonymous'
        return gettext('%(event)s by %(user)s at %(time)s') % {
            'event': self.get_event_type_display(), 'user': user_str, 'time': self.timestamp}

    @classmethod
    def log(cls, event_type: str, request=None, user=None, username: str = '', details: dict = None):
        """
        Helper method to create audit events.

        Args:
            event_type: One of EventType choices
            request: Django request object (for IP, user agent)
            user: User instance (optional, extracted from request if available)
            username: Username string (for failed logins where user is None)
            details: Additional JSON details
        """
        ip_address = None
        user_agent = ''

        if request:
            # Get IP address — rightmost X-Forwarded-For entry (appended by
            # the trusted reverse proxy; leftmost entries are spoofable)
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[-1].strip()
            else:
                ip_address = request.META.get('REMOTE_ADDR')

            # Get user agent
            user_agent = request.META.get('HTTP_USER_AGENT', '')[:500]

            # Get user from request if not provided
            if user is None and hasattr(request, 'user') and request.user.is_authenticated:
                user = request.user

        return cls.objects.create(
            user=user,
            username=username or (user.username if user else ''),
            event_type=event_type,
            ip_address=ip_address,
            user_agent=user_agent,
            details=details or {},
        )


class ApiKey(models.Model):
    """Generic per-user API key (Bearer token). Only the SHA-256 hash is stored."""

    KEY_PREFIX = 'ink_'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='api_keys')
    name = models.CharField(max_length=100, help_text=_('User label, e.g. "AI Noter"'))
    key_prefix = models.CharField(max_length=12, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True)
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('API Key')
        verbose_name_plural = _('API Keys')

    def __str__(self):
        return f'{self.name} ({self.key_prefix}…)'

    @staticmethod
    def hash_key(plaintext: str) -> str:
        return hashlib.sha256(plaintext.encode()).hexdigest()

    @classmethod
    def generate_plaintext(cls) -> str:
        """Generate a new plaintext API key."""
        return cls.KEY_PREFIX + secrets.token_urlsafe(32)

    @classmethod
    def create_key(cls, owner, name: str):
        """Generate a new key. Returns (instance, plaintext) — plaintext is shown once, never stored."""
        plaintext = cls.generate_plaintext()
        instance = cls.objects.create(
            owner=owner,
            name=name,
            key_prefix=plaintext[:12],
            key_hash=cls.hash_key(plaintext),
        )
        return instance, plaintext


auditlog.register(ApiKey, exclude_fields=['last_used_at'])

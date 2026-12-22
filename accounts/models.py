import hashlib
import secrets
import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.contrib.auth.models import User
from django.utils.translation import gettext, gettext_lazy as _
from django.views.decorators.debug import sensitive_variables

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
        AUTOMATION_SKIP_NOTICE = 'automation_skip_notice', _('Automation Skip Notice')
        WEBHOOK_ENDPOINT_CREATED = 'webhook_endpoint_created', _('Webhook Endpoint Created')
        WEBHOOK_ENDPOINT_DELETED = 'webhook_endpoint_deleted', _('Webhook Endpoint Deleted')
        WEBHOOK_ENDPOINT_TESTED = 'webhook_endpoint_tested', _('Webhook Endpoint Tested')
        SSO_IDENTITY_LINKED = 'sso_identity_linked', _('SSO Identity Linked')
        SSO_LINK_REFUSED = 'sso_link_refused', _('SSO Link Refused')
        SHARE_CREATED = 'share_created', _('Share Created')
        SHARE_UPDATED = 'share_updated', _('Share Updated')
        SHARE_REVOKED = 'share_revoked', _('Share Revoked')
        SHARE_LEFT = 'share_left', _('Share Removed by Recipient')
        SHARED_OPEN = 'shared_open', _('Shared Transcription Opened')
        SHARED_PLAY = 'shared_play', _('Shared Recording Played')
        SHARED_EDIT = 'shared_edit', _('Shared Transcription Edited')
        SHARED_EXPORT = 'shared_export', _('Shared Transcription Exported')
        SHARE_JOINED = 'share_joined', _('Share Link Opened')
        OWNERSHIP_TRANSFERRED = 'ownership_transferred', _('Transcription Ownership Transferred')
        API_READ = 'api_read', _('API Read')
        API_SEARCH = 'api_search', _('API Search')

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


def default_scopes():
    return ['upload']


class ApiKey(models.Model):
    """Generic per-user API key (Bearer token). Only the SHA-256 hash is stored."""

    KEY_PREFIX = 'ink_'
    SCOPES = ('read', 'upload', 'automation')
    SCOPE_CHOICES = (
        ('read', _('Read transcriptions')),
        ('upload', _('Upload recordings')),
        ('automation', _('Read transcriptions announced by a webhook')),
    )
    # a key with this scope holds nothing else
    EXCLUSIVE_SCOPES = ('automation',)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='api_keys')
    name = models.CharField(max_length=100, help_text=_('User label, e.g. "AI Noter"'))
    key_prefix = models.CharField(max_length=12, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True)
    scopes = models.JSONField(
        default=default_scopes,
        help_text=_('What the key may do: "read" (list, search and read transcriptions) '
                    'and/or "upload" (upload recordings and poll their jobs), or alone '
                    '"automation" (read only the transcriptions a webhook announced)')
    )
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
    @sensitive_variables('plaintext')
    def hash_key(plaintext: str) -> str:
        return hashlib.sha256(plaintext.encode()).hexdigest()

    @classmethod
    def generate_plaintext(cls) -> str:
        """Generate a new plaintext API key."""
        return cls.KEY_PREFIX + secrets.token_urlsafe(32)

    @classmethod
    def validate_scopes(cls, scopes):
        """Return the scopes as a list or raise ValidationError.

        The one place that knows the rules: only known scopes, at least one,
        and an exclusive scope (automation) is never combined with another.
        """
        if isinstance(scopes, (str, bytes)) or not isinstance(scopes, (list, tuple)):
            raise ValidationError(_('Select at least one permission.'))
        # element types first: an unhashable item must not reach the de-duplication
        if any(not isinstance(s, str) or s not in cls.SCOPES for s in scopes):
            raise ValidationError(_('Unknown API key permission.'))
        # duplicates are dropped, order kept
        scopes = list(dict.fromkeys(scopes))
        if not scopes:
            raise ValidationError(_('Select at least one permission.'))
        if any(s in cls.EXCLUSIVE_SCOPES for s in scopes) and len(set(scopes)) > 1:
            raise ValidationError(_('The automation permission cannot be combined with another one.'))
        return scopes

    def clean(self):
        super().clean()
        self.scopes = self.validate_scopes(self.scopes)

    def effective_scope(self, accepted):
        """The first of `accepted` that this key holds, or None.

        Goes through has_scope, so a key holding an exclusive scope can only
        ever act with that scope.
        """
        for scope in accepted:
            if self.has_scope(scope):
                return scope
        return None

    @classmethod
    @sensitive_variables('plaintext')
    def create_key(cls, owner, name: str, scopes=('upload',)):
        """Generate a new key. Returns (instance, plaintext) — plaintext is shown once, never stored."""
        scopes = cls.validate_scopes(scopes)
        plaintext = cls.generate_plaintext()
        instance = cls.objects.create(
            owner=owner,
            name=name,
            key_prefix=plaintext[:12],
            key_hash=cls.hash_key(plaintext),
            scopes=list(scopes),
        )
        return instance, plaintext

    def has_scope(self, scope: str) -> bool:
        """True when the key may act with `scope`.

        Fails closed on a scope list written past validation: when an exclusive
        scope (automation) is among the scopes, only that scope counts, so a row
        such as ["automation", "read"] never passes a read or upload gate.
        """
        if not isinstance(self.scopes, list):
            return False
        exclusive = [s for s in self.EXCLUSIVE_SCOPES if s in self.scopes]
        if exclusive:
            return scope in exclusive
        return scope in self.scopes


class Organization(models.Model):
    """The organization users belong to. One per installation for now.

    Sharing works only between users of the same organization; an account
    without one (local, demo, test accounts) is outside of it.
    """

    DEFAULT_NAME = 'Organization'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = _('Organization')
        verbose_name_plural = _('Organizations')

    def __str__(self):
        return self.name

    @classmethod
    def get_default(cls):
        """The organization SSO accounts are put into (the oldest one)."""
        organization = cls.objects.order_by('created_at', 'pk').first()
        if organization is None:
            organization = cls.objects.create(name=cls.DEFAULT_NAME)
        return organization


class UserIdentity(models.Model):
    """An identity at an identity provider, bound to one account.

    The account is found by issuer + subject. The email address is never used
    to find it: providers let it change and some let the user set it.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='identities')
    provider = models.CharField(max_length=50, default='entra')
    issuer = models.CharField(max_length=255)
    subject = models.CharField(max_length=255)
    tenant_id = models.CharField(max_length=100, blank=True)
    groups = models.JSONField(
        default=list, blank=True,
        help_text=_('Group identifiers from the last sign-in'))
    email_at_link = models.EmailField(
        blank=True, help_text=_('Email address the provider sent when the identity was bound'))
    created_at = models.DateTimeField(auto_now_add=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('SSO Identity')
        verbose_name_plural = _('SSO Identities')
        constraints = [
            models.UniqueConstraint(fields=['issuer', 'subject'], name='unique_issuer_subject'),
        ]

    def __str__(self):
        return f'{self.user.username} ({self.provider})'


# key_hash: the hash of a bearer token is never copied into the change log
auditlog.register(ApiKey, exclude_fields=['last_used_at', 'key_hash'])
auditlog.register(Organization)
auditlog.register(UserIdentity, exclude_fields=['last_login_at'])

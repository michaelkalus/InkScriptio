import secrets

from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import AuditEvent, ApiKey


@admin.register(AuditEvent)
class AuditEventAdmin(ModelAdmin):
    """Admin interface for audit events."""

    list_display = ['timestamp', 'event_type', 'user', 'username', 'ip_address']
    list_filter = ['event_type', 'timestamp']
    search_fields = ['user__username', 'username', 'ip_address', 'details']
    readonly_fields = [
        'user', 'username', 'event_type', 'ip_address',
        'user_agent', 'details', 'timestamp'
    ]
    date_hierarchy = 'timestamp'
    ordering = ['-timestamp']

    def has_add_permission(self, request):
        """Prevent manual creation of audit events."""
        return False

    def has_change_permission(self, request, obj=None):
        """Prevent modification of audit events."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Allow deletion only for superusers (log cleanup)."""
        return request.user.is_superuser


@admin.register(ApiKey)
class ApiKeyAdmin(ModelAdmin):
    list_display = ('name', 'owner', 'key_prefix', 'is_active', 'last_used_at', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'owner__username', 'key_prefix')
    readonly_fields = ('key_prefix', 'last_used_at', 'created_at')
    fields = ('owner', 'name', 'is_active', 'key_prefix', 'last_used_at', 'created_at')

    def save_model(self, request, obj, form, change):
        if not change:
            plaintext = ApiKey.KEY_PREFIX + secrets.token_urlsafe(32)
            obj.key_prefix = plaintext[:12]
            obj.key_hash = ApiKey.hash_key(plaintext)
            # single-use server-side flash (NOT messages — default fallback
            # message storage is cookie-backed)
            request.session['new_api_key_admin'] = plaintext
        super().save_model(request, obj, form, change)

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['new_api_key_admin'] = request.session.pop('new_api_key_admin', None)
        return super().changelist_view(request, extra_context)

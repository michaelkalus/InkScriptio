from django.contrib import admin
from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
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

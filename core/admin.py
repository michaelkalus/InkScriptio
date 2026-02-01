from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from .models import MediaFile, Transcription, AIToolResult, SiteSettings, UserProfile


@admin.register(MediaFile)
class MediaFileAdmin(admin.ModelAdmin):
    list_display = ['original_filename', 'owner', 'mime_type', 'file_size', 'created_at']
    list_filter = ['mime_type', 'created_at']
    search_fields = ['original_filename', 'owner__username']
    readonly_fields = ['id', 'created_at']


@admin.register(Transcription)
class TranscriptionAdmin(admin.ModelAdmin):
    list_display = ['media_file', 'status', 'whisper_model', 'language', 'created_at']
    list_filter = ['status', 'whisper_model', 'language', 'created_at']
    search_fields = ['media_file__original_filename', 'text']
    readonly_fields = ['id', 'created_at', 'processing_started_at', 'completed_at']


@admin.register(AIToolResult)
class AIToolResultAdmin(admin.ModelAdmin):
    list_display = ['transcription', 'tool_type', 'llm_provider', 'created_at']
    list_filter = ['tool_type', 'llm_provider', 'created_at']
    readonly_fields = ['id', 'created_at']


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    """Admin for organization-wide settings (singleton)."""

    fieldsets = (
        ('Default Values for New Users', {
            'fields': (
                'default_model',
                'default_strategy',
                'default_retention_files_days',
                'default_retention_transcriptions_days',
            ),
            'description': 'These values are used when a user has not set their own preference.'
        }),
        ('Organization-wide Limits', {
            'fields': (
                'max_retention_files_days',
                'max_retention_transcriptions_days',
            ),
            'description': 'Maximum retention allowed. Overrides user preferences if exceeded.'
        }),
        ('Chunking Configuration', {
            'fields': ('chunk_duration_minutes', 'chunk_overlap_seconds'),
            'description': 'Settings for processing large audio files (>15 min) in chunks'
        }),
    )

    def has_add_permission(self, request):
        """Only allow one instance."""
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        """Prevent deletion of settings."""
        return False


class UserProfileInline(admin.StackedInline):
    """Inline UserProfile on User admin page."""
    model = UserProfile
    can_delete = False
    verbose_name = 'Profile & Settings'
    verbose_name_plural = 'Profile & Settings'

    fieldsets = (
        ('User Preferences', {
            'fields': (
                'default_model',
                'default_strategy',
                'retention_files_days',
                'retention_transcriptions_days',
                'delete_file_after_transcription',
                'secure_mode_user',
            ),
            'description': 'Values the user can change at /settings/'
        }),
        ('Admin Controls', {
            'fields': (
                'secure_mode_enforced',
                'max_retention_files_days',
                'max_retention_transcriptions_days',
            ),
            'classes': ('collapse',),
            'description': 'Admin-only overrides (user cannot change these)'
        }),
    )


class UserAdmin(BaseUserAdmin):
    """Extended User admin with UserProfile inline."""
    inlines = [UserProfileInline]


# Re-register User with new admin
admin.site.unregister(User)
admin.site.register(User, UserAdmin)

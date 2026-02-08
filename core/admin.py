from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import path, reverse
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.admin import StackedInline as UnfoldStackedInline
from .models import MediaFile, Transcription, AIToolResult, SiteSettings, UserProfile, SummaryTemplate


@admin.register(MediaFile)
class MediaFileAdmin(UnfoldModelAdmin):
    list_display = ['original_filename', 'owner', 'mime_type', 'file_size', 'created_at']
    list_filter = ['mime_type', 'created_at']
    search_fields = ['original_filename', 'owner__username']
    readonly_fields = ['id', 'created_at']


@admin.register(Transcription)
class TranscriptionAdmin(UnfoldModelAdmin):
    list_display = ['media_file', 'status', 'whisper_model', 'language', 'notify_on_completion', 'created_at']
    list_filter = ['status', 'whisper_model', 'language', 'notify_on_completion', 'created_at']
    search_fields = ['media_file__original_filename', 'text']
    readonly_fields = ['id', 'created_at', 'processing_started_at', 'completed_at']


@admin.register(AIToolResult)
class AIToolResultAdmin(UnfoldModelAdmin):
    list_display = ['transcription', 'tool_type', 'template', 'llm_provider', 'model_name', 'created_at']
    list_filter = ['tool_type', 'llm_provider', 'created_at']
    readonly_fields = ['id', 'created_at']

    fieldsets = [
        (None, {
            'fields': ['transcription', 'tool_type', 'template']
        }),
        ('Model Info', {
            'fields': ['llm_provider', 'model_name', 'tokens_used', 'generation_time_seconds']
        }),
        ('Result', {
            'fields': ['result']
        }),
        ('Metadata', {
            'fields': ['created_at'],
            'classes': ['collapse']
        }),
    ]


@admin.register(SummaryTemplate)
class SummaryTemplateAdmin(UnfoldModelAdmin):
    list_display = ['name', 'is_global', 'owner', 'created_at']
    list_filter = ['is_global', 'created_at']
    search_fields = ['name', 'prompt']
    readonly_fields = ['created_at']

    fieldsets = [
        (None, {
            'fields': ['name', 'prompt']
        }),
        ('Permissions', {
            'fields': ['is_global', 'owner']
        }),
        ('Metadata', {
            'fields': ['created_at'],
            'classes': ['collapse']
        }),
    ]

    def get_queryset(self, request):
        """Non-superusers can only see their own templates + global ones."""
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        # Show global templates + user's own templates
        from django.db.models import Q
        return qs.filter(Q(is_global=True) | Q(owner=request.user))

    def save_model(self, request, obj, form, change):
        """Auto-set owner if not set and not global."""
        if not obj.is_global and not obj.owner:
            obj.owner = request.user
        super().save_model(request, obj, form, change)


@admin.register(SiteSettings)
class SiteSettingsAdmin(UnfoldModelAdmin):
    """Admin for organization-wide settings (singleton)."""
    change_form_template = 'admin/core/sitesettings/change_form.html'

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
        ('AI Summarization (Ollama)', {
            'fields': (
                'ollama_base_url',
                'ollama_model',
                'enabled_summary_providers',
            ),
            'description': 'Configuration for AI-powered summarization using Ollama'
        }),
        ('Email Notifications', {
            'fields': ('email_notifications_enabled',),
            'description': 'Global kill-switch for email notifications. Requires EMAIL_HOST to be configured in .env'
        }),
    )

    def has_add_permission(self, request):
        """Only allow one instance."""
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        """Prevent deletion of settings."""
        return False

    def changelist_view(self, request, extra_context=None):
        """Redirect list view directly to the singleton change form."""
        obj = SiteSettings.get()
        return redirect(
            reverse('admin:core_sitesettings_change', args=[obj.pk])
        )

    def get_urls(self):
        custom_urls = [
            path('diagnostics/<str:test_name>/',
                 self.admin_site.admin_view(self.run_diagnostic),
                 name='sitesettings_diagnostic'),
        ]
        return custom_urls + super().get_urls()

    def run_diagnostic(self, request, test_name):
        """AJAX endpoint for running diagnostic tests. Superuser only."""
        if not request.user.is_superuser:
            return JsonResponse({'ok': False, 'message': 'Permission denied'}, status=403)

        from core import diagnostics

        tests = {
            'smtp': lambda: diagnostics.test_smtp(request.user.email),
            'ollama': diagnostics.test_ollama,
            'openai': diagnostics.test_openai,
            'google_cloud': diagnostics.test_google_cloud,
            'redis_celery': diagnostics.test_redis_celery,
            'whisper_models': diagnostics.test_whisper_models,
        }

        test_fn = tests.get(test_name)
        if not test_fn:
            return JsonResponse({'ok': False, 'message': f'Unknown test: {test_name}'}, status=400)

        result = test_fn()
        return JsonResponse(result)


class UserProfileInline(UnfoldStackedInline):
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
                'email_notifications',
                'secure_mode_user',
            ),
            'description': 'Values the user can change at /settings/'
        }),
        ('Admin Controls', {
            'fields': (
                'secure_mode_enforced',
                'is_sso_user',
                'max_retention_files_days',
                'max_retention_transcriptions_days',
            ),
            'classes': ('collapse',),
            'description': 'Admin-only overrides (user cannot change these)'
        }),
    )


class UserAdmin(BaseUserAdmin, UnfoldModelAdmin):
    """Extended User admin with UserProfile inline."""
    inlines = [UserProfileInline]


# Re-register User with new admin
admin.site.unregister(User)
admin.site.register(User, UserAdmin)

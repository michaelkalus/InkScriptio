import logging

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import path, reverse
from django.utils.translation import gettext, gettext_lazy as _

logger = logging.getLogger('inkscriptio')
from accounts.backends import has_sso_identity  # noqa: E402
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.admin import StackedInline as UnfoldStackedInline
from unfold.forms import UserChangeForm, UserCreationForm
from .models import MediaFile, Share, ShareGroup, Transcription, TranscriptionRevision, AIToolResult, SiteSettings, UserProfile, SummaryTemplate, TranscriptionLog, SummaryLog, LiveSession, Tag, Automation, AutomationStep, AutomationRun
from .admin_widgets import DomainListField, ModelListField
from . import languages as transcription_languages
from .transcription_policy import CLOUD_MODELS as _CLOUD_MODEL_KEYS


def _local_model_choices():
    return [(k, v) for k, v in Transcription.WhisperModel.choices if k not in _CLOUD_MODEL_KEYS]


def _cloud_model_choices():
    return [(k, v) for k, v in Transcription.WhisperModel.choices if k in _CLOUD_MODEL_KEYS]


def _live_local_model_choices():
    # Only faster-whisper based local models can stream in real time.
    return [(k, v) for k, v in Transcription.WhisperModel.choices
            if k in SiteSettings.LIVE_CAPABLE_LOCAL_MODELS]


def _live_cloud_model_choices():
    # Only Deepgram Nova-3 supports real-time streaming among cloud models.
    return [(k, v) for k, v in Transcription.WhisperModel.choices
            if k in SiteSettings.LIVE_CAPABLE_CLOUD_MODELS]


@admin.register(MediaFile)
class MediaFileAdmin(UnfoldModelAdmin):
    list_display = ['original_filename', 'owner', 'mime_type', 'file_size', 'created_at']
    list_filter = ['mime_type', 'created_at']
    search_fields = ['original_filename', 'owner__username']
    readonly_fields = ['id', 'created_at']

    def has_add_permission(self, request):
        return False


def _transfer_page(model_admin, request, queryset, action, source=None):
    """Second step of the two transfer actions: choose the new owner, then move.

    `queryset` is what was ticked in the list (transcriptions, or one user as `source`).
    """
    from . import ownership
    candidates = User.objects.filter(is_active=True).order_by('username')
    site = SiteSettings.get()
    if site.demo_user_id:
        candidates = candidates.exclude(pk=site.demo_user_id)
    if source is not None:
        candidates = candidates.exclude(pk=source.pk)
        count = Transcription.objects.filter(owner=source, is_ephemeral=False).count()
    else:
        count = queryset.count()

    if request.POST.get('apply'):
        chosen = request.POST.get('new_owner') or ''
        new_owner = candidates.filter(pk=int(chosen)).first() if chosen.isdigit() else None
        try:
            if source is not None:
                result = ownership.transfer_all(source, new_owner, request.user, request=request)
            else:
                result = ownership.transfer(
                    list(queryset.values_list('pk', flat=True)), new_owner, request.user, request=request)
        except ownership.TransferError as error:
            model_admin.message_user(request, error.message, level=messages.ERROR)
            return None
        model_admin.message_user(request, gettext(
            '%(moved)d transcriptions and %(files)d recordings moved to %(owner)s; '
            '%(shares)d shares ended.') % {
                'moved': result['moved'], 'files': result['files'], 'owner': new_owner.username,
                'shares': result['shares_ended']})
        skipped = sum(result['skipped'].values())
        if skipped:
            model_admin.message_user(request, gettext(
                '%(count)d transcriptions stayed with their owner (still being processed, '
                'run by an automation, sharing a recording with such a transcription, or device notes).'
            ) % {'count': skipped}, level=messages.WARNING)
        return None

    return render(request, 'admin/core/transfer_ownership.html', {
        **model_admin.admin_site.each_context(request),
        'title': gettext('Transfer ownership'),
        'opts': model_admin.model._meta,
        'action': action,
        'selected': [str(pk) for pk in queryset.values_list('pk', flat=True)],
        'source': source,
        'count': count,
        'candidates': candidates,
    })


@admin.register(Transcription)
class TranscriptionAdmin(UnfoldModelAdmin):
    list_display = ['media_file', 'owner', 'status', 'whisper_model', 'language', 'notify_on_completion', 'created_at']
    list_filter = ['status', 'whisper_model', 'language', 'notify_on_completion', 'created_at']
    search_fields = ['media_file__original_filename', 'text', 'owner__username']
    readonly_fields = ['id', 'created_at', 'processing_started_at', 'completed_at',
                       'revision', 'last_edited_by', 'last_edited_at']
    actions = ['transfer_ownership']

    def has_add_permission(self, request):
        return False

    def has_transfer_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    @admin.action(description=_('Transfer the selected transcriptions to another owner'),
                  permissions=['transfer'])
    def transfer_ownership(self, request, queryset):
        return _transfer_page(self, request, queryset, 'transfer_ownership')


@admin.register(TranscriptionRevision)
class TranscriptionRevisionAdmin(UnfoldModelAdmin):
    """Who edited which transcription and when. The changed text itself is not shown."""
    list_display = ['transcription', 'number', 'author_name', 'kind', 'created_at']
    list_filter = ['kind', 'created_at']
    search_fields = ['author_name', 'author__username']
    fields = ['transcription', 'number', 'author', 'author_name', 'kind', 'restored_from', 'created_at']
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


from django.utils.translation import pgettext_lazy  # noqa: E402


class ShareStateFilter(admin.SimpleListFilter):
    """By the life of the share itself: neither ended nor expired, expired, ended.
    A running share can still be suspended for other reasons (an account
    deactivated, a switch off), which this list does not tell."""
    title = _('State')
    parameter_name = 'state'

    def lookups(self, request, model_admin):
        return [('current', pgettext_lazy('share state', 'Running')), ('expired', _('Expired')), ('ended', _('Ended'))]

    def queryset(self, request, queryset):
        from django.utils import timezone
        now = timezone.now()
        if self.value() == 'current':
            return queryset.current()
        if self.value() == 'expired':
            return queryset.active().filter(expires_at__lte=now)
        if self.value() == 'ended':
            return queryset.filter(revoked_at__isnull=False)
        return queryset


@admin.register(Share)
class ShareAdmin(UnfoldModelAdmin):
    """Who shares which transcription with whom. Shares are made by owners; here they can only be ended."""
    list_display = ['transcription', 'owner_name', 'scope', 'recipient', 'role', 'created_at',
                    'expires_at', 'revoked_at']
    list_filter = [ShareStateFilter, 'scope', 'role', 'created_at', 'revoked_at']
    search_fields = ['recipient__username', 'recipient__email', 'transcription__owner__username',
                     'group__name']
    fields = ['transcription', 'scope', 'recipient', 'group', 'organization', 'role', 'include_summary',
              'include_audio', 'allow_export', 'expires_at', 'opened_by', 'created_by', 'created_at',
              'revoked_at', 'revoked_by']
    readonly_fields = fields
    actions = ['revoke_selected']

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'transcription', 'transcription__owner', 'recipient', 'group')

    @admin.display(description=_('Owner'))
    def owner_name(self, obj):
        return obj.transcription.owner

    @admin.display(description=_('Opened by'))
    def opened_by(self, obj):
        if obj.scope != Share.Scope.ORG:
            return '-'
        return ', '.join(str(member.user) for member in obj.members.select_related('user')) or '-'

    def has_revoke_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    @admin.action(description=_('End the selected shares'), permissions=['revoke'])
    def revoke_selected(self, request, queryset):
        from .sharing import revoke
        ended = sum(revoke(share, request.user, request=request, reason='admin')
                    for share in queryset.select_related('transcription'))
        self.message_user(request, gettext('%(count)d shares ended.') % {'count': ended})

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ShareGroup)
class ShareGroupAdmin(UnfoldModelAdmin):
    """Groups of the identity provider that owners may share transcriptions with."""
    list_display = ['name', 'external_id', 'organization', 'created_at']
    search_fields = ['name', 'external_id']
    list_filter = ['organization']
    fields = ['organization', 'name', 'external_id']

    def get_readonly_fields(self, request, obj=None):
        # Which directory group a row stands for is fixed once it exists:
        # changing it would hand the existing shares to other people. For
        # another group, add a new row (and delete this one, which ends its shares).
        return ['organization', 'external_id'] if obj is not None else []


@admin.register(TranscriptionLog)
class TranscriptionLogAdmin(UnfoldModelAdmin):
    list_display = ['username', 'whisper_model', 'processing_strategy', 'status', 'audio_duration_seconds', 'processing_duration_seconds', 'language', 'created_at']
    list_filter = ['status', 'processing_strategy', 'whisper_model', 'language', 'created_at']
    search_fields = ['username', 'original_filename']
    readonly_fields = ['id', 'user', 'username', 'created_at', 'completed_at', 'audio_duration_seconds', 'processing_duration_seconds', 'processing_strategy', 'whisper_model', 'status', 'original_filename', 'language']
    ordering = ['-created_at']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(SummaryLog)
class SummaryLogAdmin(UnfoldModelAdmin):
    list_display = ['username', 'llm_provider', 'model_name', 'status', 'tokens_used', 'generation_time_seconds', 'created_at']
    list_filter = ['status', 'llm_provider', 'model_name', 'created_at']
    search_fields = ['username', 'transcription_filename']
    readonly_fields = [
        'id', 'user', 'username', 'created_at', 'llm_provider', 'model_name',
        'tokens_used', 'generation_time_seconds', 'status', 'transcription_filename',
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(LiveSession)
class LiveSessionAdmin(UnfoldModelAdmin):
    list_display = ('id', 'owner', 'status', 'model_name', 'language', 'started_at', 'audio_duration_seconds')
    list_filter = ('status', 'strategy', 'model_name')
    readonly_fields = ('id', 'started_at', 'last_seen_at', 'stopped_at', 'completed_at', 'streaming_segments')
    search_fields = ('owner__username',)


@admin.register(Tag)
class TagAdmin(UnfoldModelAdmin):
    list_display = ['name', 'owner', 'transcription_count', 'created_at']
    list_filter = ['owner']
    search_fields = ['name', 'owner__username']
    readonly_fields = ['id', 'created_at']

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(transcription_count_val=Count('transcriptions'))

    def transcription_count(self, obj):
        return obj.transcription_count_val
    transcription_count.short_description = _('Transcriptions')
    transcription_count.admin_order_field = 'transcription_count_val'


@admin.register(AIToolResult)
class AIToolResultAdmin(UnfoldModelAdmin):
    list_display = ['transcription', 'tool_type', 'template', 'llm_provider', 'model_name', 'created_at']
    list_filter = ['tool_type', 'llm_provider', 'created_at']
    readonly_fields = ['id', 'created_at']

    def has_add_permission(self, request):
        return False

    fieldsets = [
        (None, {
            'fields': ['transcription', 'tool_type', 'template']
        }),
        (_('Model Info'), {
            'fields': ['llm_provider', 'model_name', 'tokens_used', 'generation_time_seconds']
        }),
        (_('Result'), {
            'fields': ['result']
        }),
        (_('Metadata'), {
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
        (_('Permissions'), {
            'fields': ['is_global', 'owner']
        }),
        (_('Metadata'), {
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


class SiteSettingsAdminForm(forms.ModelForm):
    secure_mode_both = forms.BooleanField(
        required=False,
        label=_('Secure Mode (transcription + summarization)'),
        help_text=_('Shortcut: turns both switches below on or off at once. What is saved are the values of the two switches.'),
    )

    # Model lists edited via checkboxes (built-in models) + a free-text field for
    # custom keys not in the built-in list. Stored value stays a plain JSON list.
    enabled_local_models = ModelListField(known_choices=_local_model_choices(), label=_('Enabled local models'))
    enabled_cloud_models = ModelListField(known_choices=_cloud_model_choices(), label=_('Enabled cloud models'))
    enabled_live_local_models = ModelListField(known_choices=_live_local_model_choices(), label=_('Enabled live local models'))
    enabled_live_cloud_models = ModelListField(known_choices=_live_cloud_model_choices(), label=_('Enabled live cloud models'))
    enabled_transcription_languages = ModelListField(
        known_choices=transcription_languages.LANGUAGE_CHOICES, label=_('Enabled transcription languages'))
    # Closed list: nothing checked = automations cannot send content anywhere.
    automation_external_channels = forms.MultipleChoiceField(
        choices=SiteSettings.AUTOMATION_CHANNEL_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label=_('Automation external channels'),
        help_text=_('Nothing checked = automations cannot send content anywhere'),
    )
    automation_webhook_allowed_hosts = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 5}),
        required=False,
        label=_('Allowed webhook hosts'),
        help_text=_('One host per line: an exact host (hook.eu2.make.com) or a leading wildcard '
                    '(*.logic.azure.com, any sub-domain but not the bare domain). ASCII only, '
                    'no scheme, path or port. Empty = webhooks are off.'),
    )
    # Closed list: only formats the export views can produce.
    enabled_export_formats = forms.MultipleChoiceField(
        choices=SiteSettings.EXPORT_FORMATS,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label=_('Enabled export formats'),
        help_text=SiteSettings._meta.get_field('enabled_export_formats').help_text,
    )

    sso_allowed_email_domains = DomainListField(
        required=False,
        label=_('Allowed email domains'),
        help_text=SiteSettings._meta.get_field('sso_allowed_email_domains').help_text,
    )

    class Meta:
        model = SiteSettings
        fields = '__all__'

    def clean_sso_allowed_group_ids(self):
        value = self.cleaned_data.get('sso_allowed_group_ids')
        if value is None:
            return []
        if (not isinstance(value, list)
                or not all(isinstance(item, str) and item.strip() and item == item.strip() for item in value)):
            raise forms.ValidationError(
                _('Enter a JSON list of non-empty strings without leading or trailing spaces, for example ["group-a", "group-b"].'))
        return value

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        instance = kwargs.get('instance')
        if instance and instance.pk:
            self.fields['secure_mode_both'].initial = (
                instance.secure_mode_transcription and instance.secure_mode_summarization
            )
            self.initial['automation_webhook_allowed_hosts'] = '\n'.join(
                instance.automation_webhook_allowed_hosts or [])
            # A live model is offered only when it is enabled in general too
            # (an empty general list enables every model).
            for live_field, enabled, note in (
                ('enabled_live_local_models', instance.enabled_local_models,
                 _('not enabled in Enabled local models, will not be offered')),
                ('enabled_live_cloud_models', instance.enabled_cloud_models,
                 _('not enabled in Enabled cloud models, will not be offered')),
            ):
                field = self.fields[live_field]
                field.widget.notes = {
                    key: note for key, _label in field.known_choices if enabled and key not in enabled}

    def clean_automation_webhook_allowed_hosts(self):
        from core.automations.hosts import normalize_pattern
        patterns, errors = [], []
        for number, line in enumerate((self.cleaned_data.get('automation_webhook_allowed_hosts') or '').splitlines(), 1):
            if not line.strip():
                continue
            try:
                pattern = normalize_pattern(line)
            except forms.ValidationError as exc:
                errors.append(forms.ValidationError(
                    _('Line %(number)s: %(reason)s'),
                    params={'number': number, 'reason': ' '.join(exc.messages)}))
                continue
            if pattern not in patterns:
                patterns.append(pattern)
        if errors:
            raise forms.ValidationError(errors)
        return patterns


@admin.register(SiteSettings)
class SiteSettingsAdmin(UnfoldModelAdmin):
    """Admin for organization-wide settings (singleton)."""
    form = SiteSettingsAdminForm
    change_form_template = 'admin/core/sitesettings/change_form.html'

    fieldsets = (
        (_('Default Values for New Users'), {
            'fields': (
                'default_model',
                'default_strategy',
                'default_retention_files_days',
                'default_retention_transcriptions_days',
            ),
            'description': _('These values are used when a user has not set their own preference.')
        }),
        (_('Enabled Models'), {
            'fields': (
                'enabled_local_models',
                'enabled_cloud_models',
            ),
            'description': _('Check the models available in the upload form dropdown. '
                           'Nothing checked = all models shown. Listed models are the '
                           'built-in ones; availability still depends on installed '
                           'dependencies (e.g. nvidia-parakeet needs NeMo). '
                           'Use the text field to add custom keys not in the built-in list.')
        }),
        (_('Transcription Languages'), {
            'fields': ('enabled_transcription_languages',),
            'description': _('Languages users can choose when they start a transcription. '
                           'Nothing checked = every language is offered. Not every model '
                           'supports every language: a model that cannot transcribe the '
                           'chosen language is refused with a message. See the language '
                           'table in the documentation.')
        }),
        (_('Export Formats'), {
            'fields': ('enabled_export_formats',),
            'description': _('Formats offered in the Export menu of a transcription and its summaries. '
                             'Disabled formats are also refused by the export URLs. The switch '
                             '"metadata formats only" in the AI Disclosure section narrows this list further.')
        }),
        (_('Organization-wide Limits'), {
            'fields': (
                'max_retention_files_days',
                'max_retention_transcriptions_days',
                'default_retention_summaries_days',
                'audit_retention_days',
            ),
            'description': _('Maximum retention allowed. Overrides user preferences if exceeded. '
                           'audit_retention_days limits how long audit logs are kept '
                           '(GDPR minimisation vs. NIS2 traceability; recommended 365-730).')
        }),
        (_('Chunking Configuration'), {
            'fields': ('chunk_duration_minutes', 'chunk_overlap_seconds', 'note_retention_hours'),
            'description': _('Settings for processing large audio files (>15 min) in chunks. '
                           'note_retention_hours controls how long ephemeral device notes are kept before purge.')
        }),
        (_('AI Summarization (Ollama)'), {
            'fields': (
                'ollama_base_url',
                'ollama_model',
                'ollama_model_large',
                'enabled_summary_providers',
            ),
            'description': _('Configuration for AI-powered summarization using Ollama. '
                           'Default model runs on GPU (fast, limited context). '
                           'Large model is CPU fallback for long transcriptions.')
        }),
        (_('Cloud Summarization (Anthropic)'), {
            'fields': (
                'cloud_summarization_enabled',
                'anthropic_model',
            ),
        }),
        (_('Security'), {
            'fields': ('secure_mode_both', 'secure_mode_transcription', 'secure_mode_summarization'),
            'description': _('Force secure mode for all users — disables cloud processing site-wide (superusers exempt).')
        }),
        (_('Live Transcription'), {
            'fields': (
                'live_streaming_enabled',
                'max_concurrent_live_sessions',
                'enabled_live_local_models',
                'enabled_live_cloud_models',
            ),
            'description': _('Live recording and real-time transcription settings. '
                           'For cloud, only Deepgram Nova-3 supports real-time streaming — '
                           'other cloud models (OpenAI, Google STT, ElevenLabs) are batch-only. '
                           'For local, Turbo is recommended for best real-time performance.')
        }),
        (_('Email Notifications'), {
            'fields': ('email_notifications_enabled', 'sso_admin_notification_enabled'),
            'description': _('Global kill-switch for email notifications. Requires EMAIL_HOST to be configured in .env')
        }),
        (_('Automations'), {
            'fields': ['automations_enabled', 'automation_external_channels',
                       'automation_webhook_allowed_hosts', 'automation_webhook_allow_private',
                       'automation_summaries_per_hour'],
        }),
        (_('AI Disclosure (AI Act art. 50)'), {
            'fields': (
                'ai_disclosure_summary_enabled',
                'ai_disclosure_summary_text',
                'ai_disclosure_transcription_enabled',
                'ai_disclosure_transcription_text',
                'ai_disclosure_metadata_formats_only',
            ),
            'description': _('Notice that the text was created by AI. Added as a visible line to '
                           'TXT/PDF/DOCX exports and clipboard copies, and written to file metadata '
                           '(PDF Subject/Keywords/XMP, DOCX properties, WebVTT NOTE).')
        }),
        (_('SSO (OpenID Connect)'), {
            'fields': (
                'sso_enabled',
                'sso_provider_name',
                'sso_auto_create_users',
                'sso_allowed_group_ids',
                'sso_allowed_email_domains',
            ),
            'description': _('Single sign-on with an OpenID Connect provider (Entra ID, Google, Keycloak, '
                           'AD FS and others). Requires OIDC_ISSUER, OIDC_CLIENT_ID and OIDC_CLIENT_SECRET '
                           'in .env (or the AZURE_SSO_* variables for Entra ID).')
        }),
        (_('API'), {
            'fields': ('api_enabled', 'api_read_sign_in_max_age_days', 'mcp_enabled',
                       'automation_keys_self_service'),
        }),
        (_('Sharing'), {
            'fields': (
                'sharing_enabled',
                'sharing_max_role',
                'sharing_recipient_lookup',
                'sharing_org_links_enabled',
                'sharing_org_link_max_role',
                'sharing_groups_enabled',
                'sharing_group_max_role',
                'sharing_default_expiry_days',
                'sharing_max_expiry_days',
                'sharing_default_allow_export',
                'sharing_email_notifications',
            ),
            'description': _('Sharing of transcriptions between users of the same organization. '
                           'An account takes part only when it has an organization in its profile '
                           '(SSO accounts get it at sign-in); the demo account never does.')
        }),
        (_('Demo Access'), {
            'fields': (
                'demo_user',
                'demo_link_default_days',
            ),
            'description': _('Configure a demo user account and generate time-limited login links. '
                           'The selected user should have secure mode enforced to restrict cloud access.')
        }),
    )

    def save_model(self, request, obj, form, change):
        """Validate SSO configuration on save."""
        super().save_model(request, obj, form, change)

        if obj.sso_enabled:
            from django.conf import settings as django_settings

            from accounts.oidc_claims import is_shared_issuer
            missing = []
            if not getattr(django_settings, 'OIDC_ISSUER', ''):
                missing.append('OIDC_ISSUER')
            if not getattr(django_settings, 'OIDC_RP_CLIENT_ID', ''):
                missing.append('OIDC_CLIENT_ID')
            if not getattr(django_settings, 'OIDC_RP_CLIENT_SECRET', ''):
                missing.append('OIDC_CLIENT_SECRET')

            if missing:
                messages.warning(
                    request,
                    gettext(
                        'SSO is enabled but the following environment variables are not set: '
                        '%(variables)s (Entra ID may use the AZURE_SSO_* variables instead). '
                        'The SSO button will NOT appear on the login page '
                        'until these are configured in .env and the app is restarted.'
                    ) % {'variables': ', '.join(missing)}
                )

            if (is_shared_issuer(getattr(django_settings, 'OIDC_ISSUER', ''))
                    and not obj.sso_allowed_email_domains):
                messages.warning(
                    request,
                    gettext('The configured provider serves accounts of every organisation. '
                            'Nobody can sign in until at least one allowed email domain is set.'))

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

    def change_view(self, request, object_id, form_url='', extra_context=None):
        """Texts for the panel scripts (demo link, Celery monitor, diagnostics)."""
        extra_context = extra_context or {}
        extra_context['sitesettings_i18n'] = {
            'refreshing': gettext('Refreshing...'),
            'updated': gettext('Updated'),
            'failedToLoad': gettext('Failed to load:'),
            'error': gettext('Error'),
            'workers': gettext('Workers'),
            'noWorkers': gettext('No workers detected'),
            'worker': gettext('Worker'),
            'status': gettext('Status'),
            'queues': gettext('Queues'),
            'currentTask': gettext('Current Task'),
            'online': gettext('online'),
            'offline': gettext('offline'),
            'idle': gettext('idle'),
            'queue': gettext('Queue'),
            'pending': gettext('Pending'),
            'processing': gettext('Processing'),
            'activeTranscriptions': gettext('Active Transcriptions'),
            'file': gettext('File'),
            'model': gettext('Model'),
            'strategy': gettext('Strategy'),
            'running': gettext('Running'),
            'badgeProcessing': gettext('processing'),
            'badgePending': gettext('pending'),
            'testing': gettext('Testing...'),
            'runningTest': gettext('Running test...'),
            'requestFailed': gettext('Request failed:'),
            'retest': gettext('Retest'),
            'activeLink': gettext('Active link'),
            'expires': gettext('Expires:'),
            'revoke': gettext('Revoke'),
            'noActiveLink': gettext('No active demo link.'),
            'copy': gettext('Copy'),
            'copied': gettext('Copied!'),
            'revokeConfirm': gettext(
                'Revoke the active demo link? Anyone with the link will no longer be able to log in.'),
        }
        return super().change_view(request, object_id, form_url, extra_context)

    def get_urls(self):
        custom_urls = [
            path('diagnostics/<str:test_name>/',
                 self.admin_site.admin_view(self.run_diagnostic),
                 name='sitesettings_diagnostic'),
            path('usage-report/',
                 self.admin_site.admin_view(self.usage_report),
                 name='sitesettings_usage_report'),
            path('generate-demo-link/',
                 self.admin_site.admin_view(self.generate_demo_link),
                 name='sitesettings_generate_demo_link'),
            path('revoke-demo-link/',
                 self.admin_site.admin_view(self.revoke_demo_link),
                 name='sitesettings_revoke_demo_link'),
        ]
        return custom_urls + super().get_urls()

    def run_diagnostic(self, request, test_name):
        """AJAX endpoint for running diagnostic tests. Superuser only."""
        if not request.user.is_superuser:
            return JsonResponse({'ok': False, 'message': gettext('Permission denied')}, status=403)

        from core import diagnostics

        tests = {
            'smtp': lambda: diagnostics.test_smtp(request.user.email),
            'ollama': diagnostics.test_ollama,
            'openai': diagnostics.test_openai,
            'anthropic': diagnostics.test_anthropic,
            'google_cloud': diagnostics.test_google_cloud,
            'elevenlabs': diagnostics.test_elevenlabs,
            'deepgram': diagnostics.test_deepgram,
            'redis_celery': diagnostics.test_redis_celery,
            'whisper_models': diagnostics.test_whisper_models,
            'sso': diagnostics.test_sso,
            'celery_monitor': diagnostics.test_celery_monitor,
        }

        test_fn = tests.get(test_name)
        if not test_fn:
            return JsonResponse({
                'ok': False,
                'message': gettext('Unknown test: %(name)s') % {'name': test_name},
            }, status=400)

        result = test_fn()
        return JsonResponse(result)

    def generate_demo_link(self, request):
        """AJAX endpoint for generating signed demo login links. Superuser only."""
        if not request.user.is_superuser:
            return JsonResponse({'ok': False, 'message': gettext('Permission denied')}, status=403)
        if request.method != 'POST':
            return JsonResponse({'ok': False, 'message': gettext('POST required')}, status=405)

        import json
        from django.core.signing import TimestampSigner

        site_settings = SiteSettings.get()
        if not site_settings.demo_user:
            return JsonResponse({
                'ok': False,
                'message': gettext('No demo user configured. Select a user in Demo Access settings and save first.')
            })

        if not site_settings.demo_user.is_active:
            return JsonResponse({'ok': False, 'message': gettext('Demo user account is inactive.')})

        try:
            body = json.loads(request.body) if request.body else {}
        except json.JSONDecodeError:
            body = {}
        days = body.get('days', site_settings.demo_link_default_days)
        try:
            days = int(days)
            if days < 1 or days > 365:
                raise ValueError
        except (ValueError, TypeError):
            return JsonResponse({'ok': False, 'message': gettext('Days must be between 1 and 365.')})

        import secrets
        max_age = days * 86400
        nonce = secrets.token_hex(16)
        signer = TimestampSigner(salt='demo-login')
        token = signer.sign(f"{site_settings.demo_user.pk}:{max_age}:{nonce}")

        from django.utils import timezone
        from datetime import timedelta
        expires = timezone.now() + timedelta(days=days)

        # Save nonce and expiry — invalidates any previous link
        site_settings.demo_link_nonce = nonce
        site_settings.demo_link_expires_at = expires
        site_settings.save(update_fields=['demo_link_nonce', 'demo_link_expires_at'])

        url = request.build_absolute_uri(f'/demo/{token}/')

        return JsonResponse({
            'ok': True,
            'url': url,
            'expires': expires.strftime('%Y-%m-%d %H:%M'),
            'days': days,
            'username': site_settings.demo_user.username,
        })

    def revoke_demo_link(self, request):
        """AJAX endpoint for revoking the active demo link. Superuser only."""
        if not request.user.is_superuser:
            return JsonResponse({'ok': False, 'message': gettext('Permission denied')}, status=403)
        if request.method != 'POST':
            return JsonResponse({'ok': False, 'message': gettext('POST required')}, status=405)

        site_settings = SiteSettings.get()
        site_settings.demo_link_nonce = ''
        site_settings.demo_link_expires_at = None
        site_settings.save(update_fields=['demo_link_nonce', 'demo_link_expires_at'])

        return JsonResponse({'ok': True})

    def usage_report(self, request):
        """Usage report view. Superuser only."""
        if not request.user.is_superuser:
            from django.http import HttpResponseForbidden
            return HttpResponseForbidden(gettext('Permission denied'))

        from django.db.models import Sum, Count, Avg, Q
        from django.utils import timezone
        from core.models import TranscriptionLog, SummaryLog

        # Parse date filters
        period = request.GET.get('period', 'all')
        now = timezone.now()

        if period == 'month':
            date_from = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        elif period == 'quarter':
            quarter_month = ((now.month - 1) // 3) * 3 + 1
            date_from = now.replace(month=quarter_month, day=1, hour=0, minute=0, second=0, microsecond=0)
        elif period == 'year':
            date_from = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            date_from = None

        logs = TranscriptionLog.objects.all()
        if date_from:
            logs = logs.filter(created_at__gte=date_from)

        # Overall summary
        summary = logs.aggregate(
            total_count=Count('id'),
            completed_count=Count('id', filter=Q(status='completed')),
            failed_count=Count('id', filter=Q(status='failed')),
            total_audio_seconds=Sum('audio_duration_seconds', filter=Q(status='completed')),
            total_processing_seconds=Sum('processing_duration_seconds', filter=Q(status='completed')),
            avg_processing_seconds=Avg('processing_duration_seconds', filter=Q(status='completed')),
        )

        # By strategy
        by_strategy = logs.filter(status='completed').values('processing_strategy').annotate(
            count=Count('id'),
            total_audio=Sum('audio_duration_seconds'),
            total_processing=Sum('processing_duration_seconds'),
            avg_processing=Avg('processing_duration_seconds'),
        ).order_by('processing_strategy')

        # By model
        by_model = logs.filter(status='completed').values('whisper_model').annotate(
            count=Count('id'),
            total_audio=Sum('audio_duration_seconds'),
            avg_processing=Avg('processing_duration_seconds'),
        ).order_by('-count')

        # By user
        by_user = logs.filter(status='completed').values('username').annotate(
            count=Count('id'),
            total_audio=Sum('audio_duration_seconds'),
            local_count=Count('id', filter=Q(processing_strategy='local_secure')),
            cloud_count=Count('id', filter=Q(processing_strategy='cloud_fast')),
        ).order_by('-count')

        # ====== AI Summary Statistics ======
        summary_logs = SummaryLog.objects.all()
        if date_from:
            summary_logs = summary_logs.filter(created_at__gte=date_from)

        # Summary overall
        summary_stats = summary_logs.aggregate(
            total_count=Count('id'),
            completed_count=Count('id', filter=Q(status='completed')),
            failed_count=Count('id', filter=Q(status='failed')),
            total_tokens=Sum('tokens_used', filter=Q(status='completed')),
            total_generation_seconds=Sum('generation_time_seconds', filter=Q(status='completed')),
        )

        # By provider
        by_provider = summary_logs.filter(status='completed').values('llm_provider').annotate(
            count=Count('id'),
            total_tokens=Sum('tokens_used'),
            total_generation=Sum('generation_time_seconds'),
        ).order_by('-count')

        # Summary counts per user
        summary_by_user = summary_logs.filter(status='completed').values('username').annotate(
            summary_count=Count('id'),
            summary_tokens=Sum('tokens_used'),
        )
        summary_by_user_dict = {r['username']: r for r in summary_by_user}

        context = {
            **self.admin_site.each_context(request),
            'title': gettext('Usage Report'),
            'period': period,
            'summary': summary,
            'by_strategy': by_strategy,
            'by_model': by_model,
            'by_user': by_user,
            'summary_stats': summary_stats,
            'by_provider': by_provider,
            'summary_by_user_dict': summary_by_user_dict,
        }
        return render(request, 'admin/core/sitesettings/usage_report.html', context)


class UserProfileInline(UnfoldStackedInline):
    """Inline UserProfile on User admin page."""
    model = UserProfile
    can_delete = False
    verbose_name = _('Profile & Settings')
    verbose_name_plural = _('Profile & Settings')

    fieldsets = (
        (_('User Preferences'), {
            'fields': (
                'default_model',
                'default_strategy',
                'retention_files_days',
                'retention_transcriptions_days',
                'delete_file_after_transcription',
                'email_notifications',
                'secure_mode_transcription_user',
                'secure_mode_summarization_user',
            ),
            'description': _('Values the user can change at /settings/')
        }),
        (_('Admin Controls'), {
            'fields': (
                'secure_mode_transcription_enforced',
                'secure_mode_summarization_enforced',
                'max_retention_files_days',
                'max_retention_transcriptions_days',
                'organization',
                'is_sso_user',
                'sso_link_allowed',
            ),
            'classes': ('collapse',),
            'description': _('Admin-only overrides (user cannot change these)')
        }),
    )
    readonly_fields = ('is_sso_user',)


sensitive_post_parameters_m = method_decorator(sensitive_post_parameters())


class UserAdmin(BaseUserAdmin, UnfoldModelAdmin):
    """Extended User admin with UserProfile inline."""
    form = UserChangeForm
    add_form = UserCreationForm
    change_form_template = 'admin/auth/user/change_form.html'
    list_display = ['username', 'email', 'first_name', 'last_name', 'auth_method', 'is_staff']
    list_filter = ['is_staff', 'is_superuser', 'is_active', 'profile__is_sso_user']
    inlines = [UserProfileInline]
    actions = ['transfer_transcriptions']

    def has_transfer_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    @admin.action(description=_('Transfer all transcriptions of the selected user to another owner'),
                  permissions=['transfer'])
    def transfer_transcriptions(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, gettext('Select exactly one user.'), level=messages.ERROR)
            return None
        return _transfer_page(self, request, queryset, 'transfer_transcriptions', source=queryset.get())

    @admin.display(description=_('Auth'), ordering='profile__is_sso_user')
    def auth_method(self, obj):
        try:
            if obj.profile.is_sso_user:
                return 'SSO'
        except Exception:
            pass
        return gettext('Local')

    def get_inlines(self, request, obj):
        # Don't show UserProfileInline on add view — the signal creates the profile,
        # and the inline would try to INSERT a second one (UNIQUE constraint error).
        if obj is None:
            return []
        return super().get_inlines(request, obj)
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'email', 'usable_password', 'password1', 'password2'),
        }),
    )

    def get_urls(self):
        custom_urls = [
            path('<id>/send-password-reset/',
                 self.admin_site.admin_view(self.send_password_reset),
                 name='auth_user_send_password_reset'),
        ]
        return custom_urls + super().get_urls()

    @sensitive_post_parameters_m
    def user_change_password(self, request, id, form_url=''):
        """Django's password page, except for accounts linked to SSO.

        The permission check comes first (same 403 as Django's own view), then the
        identity check; every other guard stays in super().
        """
        user = self.get_object(request, unquote(id))
        if user is not None:
            if not self.has_change_permission(request, user):
                raise PermissionDenied
            if has_sso_identity(user):
                messages.error(request, gettext('This account signs in through SSO; a password cannot be set.'))
                return redirect(reverse('admin:auth_user_change', args=[user.pk]))
        return super().user_change_password(request, id, form_url)

    def send_password_reset(self, request, id):
        """Send password reset email to a user."""
        user = User.objects.get(pk=id)

        if has_sso_identity(user):
            messages.error(request, gettext('User "%(username)s" signs in through SSO; a password reset is not possible.') % {'username': user.username})
            return redirect(reverse('admin:auth_user_change', args=[id]))

        if not user.email:
            messages.error(request, gettext('User "%(username)s" has no email address.') % {'username': user.username})
            return redirect(reverse('admin:auth_user_change', args=[id]))

        if not user.has_usable_password():
            messages.error(request, gettext('User "%(username)s" does not use password authentication (SSO).') % {'username': user.username})
            return redirect(reverse('admin:auth_user_change', args=[id]))

        from django.conf import settings as django_settings
        if not django_settings.EMAIL_HOST:
            messages.error(request, gettext('SMTP is not configured (EMAIL_HOST).'))
            return redirect(reverse('admin:auth_user_change', args=[id]))

        try:
            from core.notifications import send_notification_email
            send_notification_email.delay('password_reset', user.id)
            messages.success(request, gettext('Password reset email queued for %(email)s.') % {'email': user.email})
        except Exception as e:
            messages.error(request, gettext('Failed to queue password reset email: %(error)s') % {'error': e})

        return redirect(reverse('admin:auth_user_change', args=[id]))

    def change_view(self, request, object_id, form_url='', extra_context=None):
        extra_context = extra_context or {}
        user = User.objects.get(pk=object_id)
        extra_context['show_password_reset_button'] = bool(user.email and user.has_usable_password() and not has_sso_identity(user))
        extra_context['password_reset_url'] = reverse('admin:auth_user_send_password_reset', args=[object_id])
        return super().change_view(request, object_id, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)

        # Only send welcome email for newly created users
        if change:
            return

        if not obj.email:
            messages.warning(request, gettext('User "%(username)s" created without email — no welcome email sent.') % {'username': obj.username})
            return

        from core.models import SiteSettings
        site_settings = SiteSettings.get()
        if not site_settings.email_notifications_enabled:
            messages.info(request, gettext('User "%(username)s" created. Email notifications are disabled globally — no welcome email sent.') % {'username': obj.username})
            return

        from django.conf import settings as django_settings
        if not django_settings.EMAIL_HOST:
            messages.warning(request, gettext('User "%(username)s" created. SMTP is not configured (EMAIL_HOST) — no welcome email sent.') % {'username': obj.username})
            return

        # Queue welcome email after transaction commits (avoid race condition
        # where Celery picks up the task before the User row is committed)
        try:
            from django.db import transaction
            from core.notifications import send_notification_email
            transaction.on_commit(lambda: send_notification_email.delay('welcome', obj.id))
        except Exception as e:
            logger.error(f"Failed to queue welcome email for {obj.username}: {e}")
            messages.error(request, gettext('User "%(username)s" created, but failed to queue welcome email: %(error)s') % {'username': obj.username, 'error': e})
            return

        # Check if any Celery worker is alive
        worker_warning = ''
        try:
            from inkscriptio.celery import app
            ping = app.control.inspect(timeout=2).ping()
            if not ping:
                worker_warning = ' ' + gettext('No Celery workers detected — email will be delivered when a worker starts.')
        except Exception:
            pass

        messages.success(request, gettext('User "%(username)s" created. Welcome email queued for %(email)s.') % {'username': obj.username, 'email': obj.email} + worker_warning)


# Re-register User with new admin
admin.site.unregister(User)
admin.site.register(User, UserAdmin)


def _guard_own_password_change(site):
    """The admin's own password page refuses an account linked to SSO.

    Same message as UserAdmin.user_change_password; the stored hash stays as it is.
    The wrapper replaces the site's bound method, which get_urls() reads, so
    password_change_done and the URL names stay as they are.
    """
    original = site.password_change

    def password_change(request, extra_context=None):
        user = request.user
        if user.is_authenticated and has_sso_identity(user):
            messages.error(request, gettext('This account signs in through SSO; a password cannot be set.'))
            return redirect(reverse('admin:index'))
        return original(request, extra_context)

    site.password_change = password_change


_guard_own_password_change(admin.site)


class AutomationStepInline(UnfoldStackedInline):
    model = AutomationStep
    extra = 0
    can_delete = False
    readonly_fields = ('order', 'action_type', 'config', 'summary_template')

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Automation)
class AutomationAdmin(UnfoldModelAdmin):
    """Read-only view of user automations."""
    list_display = ('name', 'owner', 'enabled', 'trigger_type', 'updated_at')
    list_filter = ('enabled', 'trigger_type')
    search_fields = ('name', 'owner__username')
    inlines = [AutomationStepInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AutomationRun)
class AutomationRunAdmin(UnfoldModelAdmin):
    """Read-only view of automation runs."""
    list_display = ('automation', 'transcription', 'status', 'transcript_incomplete', 'started_at')
    list_filter = ('status', 'transcript_incomplete')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

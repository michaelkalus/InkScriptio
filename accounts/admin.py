from django import forms
from django.contrib import admin
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin

from .models import AuditEvent, ApiKey, Organization, UserIdentity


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


class ApiKeyAdminForm(forms.ModelForm):
    scopes = forms.MultipleChoiceField(
        label=_('scopes'),
        choices=ApiKey.SCOPE_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        initial=['upload'],
        help_text=ApiKey._meta.get_field('scopes').help_text,
    )

    def clean_scopes(self):
        return ApiKey.validate_scopes(self.cleaned_data['scopes'])

    class Meta:
        model = ApiKey
        fields = '__all__'


@admin.register(ApiKey)
class ApiKeyAdmin(ModelAdmin):
    form = ApiKeyAdminForm
    list_display = ('name', 'owner', 'key_prefix', 'scopes', 'is_active', 'last_used_at', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'owner__username', 'key_prefix')
    readonly_fields = ('key_prefix', 'last_used_at', 'created_at')
    fields = ('owner', 'name', 'scopes', 'is_active', 'key_prefix', 'last_used_at', 'created_at')

    # Owner and scopes of an existing key never change: a token must not move to
    # another person or gain a permission quietly. Anything else = revoke and create.
    LOCKED_ON_CHANGE = ('owner', 'scopes')

    def get_readonly_fields(self, request, obj=None):
        fields = tuple(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields += self.LOCKED_ON_CHANGE
        return fields

    def save_model(self, request, obj, form, change):
        if change:
            # belt and braces: whatever reaches save_model, the stored values stay
            stored = ApiKey.objects.filter(pk=obj.pk).values('owner_id', 'scopes').first()
            if stored is not None:
                obj.owner_id = stored['owner_id']
                obj.scopes = stored['scopes']
            super().save_model(request, obj, form, change)
            return
        plaintext = ApiKey.generate_plaintext()
        obj.key_prefix = plaintext[:12]
        obj.key_hash = ApiKey.hash_key(plaintext)
        obj.scopes = ApiKey.validate_scopes(obj.scopes)
        # the key row and its audit row are written together or not at all
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            AuditEvent.log(
                AuditEvent.EventType.API_KEY_CREATED,
                request=request,
                user=request.user,
                details={'key_id': str(obj.pk), 'name': obj.name,
                         'key_prefix': obj.key_prefix, 'scopes': list(obj.scopes),
                         'owner_id': obj.owner_id, 'created_by_admin': True},
            )
        # single-use server-side flash (NOT messages - default fallback message
        # storage is cookie-backed), set only after both rows were written
        request.session['new_api_key_admin'] = plaintext

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['new_api_key_admin'] = request.session.pop('new_api_key_admin', None)
        return super().changelist_view(request, extra_context)


@admin.register(Organization)
class OrganizationAdmin(ModelAdmin):
    list_display = ('name', 'member_count', 'created_at')
    search_fields = ('name',)
    readonly_fields = ('created_at',)

    @admin.display(description=_('Members'))
    def member_count(self, obj):
        return obj.profiles.count()


@admin.register(UserIdentity)
class UserIdentityAdmin(ModelAdmin):
    """Read-only list of bound identities. Deleting one unbinds the account."""
    list_display = ('user', 'provider', 'tenant_id', 'created_at', 'last_login_at')
    list_filter = ('provider',)
    search_fields = ('user__username', 'user__email', 'subject')
    readonly_fields = (
        'user', 'provider', 'issuer', 'subject', 'tenant_id', 'groups',
        'email_at_link', 'created_at', 'last_login_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

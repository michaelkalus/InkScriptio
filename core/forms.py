from django import forms
from django.utils.translation import get_language, gettext_lazy as _

from . import languages as transcription_languages
from .models import SiteSettings, Transcription, UserProfile


class UploadForm(forms.Form):
    file = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={
            'accept': 'audio/*,video/*',
            'class': 'block w-full text-sm text-stone-500 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-ink-50 file:text-ink-700 hover:file:bg-ink-100',
            'required': 'required'
        })
    )
    url = forms.URLField(
        required=False,
        widget=forms.URLInput(attrs={
            'placeholder': 'https://example.com/audio.mp3',
            'class': 'block w-full rounded-md border-0 py-1.5 pl-3 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 placeholder:text-stone-400 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:text-sm sm:leading-6'
        })
    )
    language = forms.ChoiceField(
        # Replaced in __init__ by the languages enabled in Site Settings
        choices=transcription_languages.LANGUAGE_CHOICES,
        initial=Transcription.Language.CZECH,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6'
        })
    )
    processing_strategy = forms.ChoiceField(
        choices=Transcription.Strategy.choices,
        initial=Transcription.Strategy.LOCAL,
        widget=forms.RadioSelect(attrs={
            'class': 'h-4 w-4 border-stone-300 text-ink-600 focus:ring-ink-600'
        })
    )
    whisper_model = forms.ChoiceField(
        # We load all choices here, but frontend will filter them
        choices=Transcription.WhisperModel.choices,
        initial=Transcription.WhisperModel.BASE,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6'
        })
    )
    delete_after_transcription = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={
            'class': 'h-4 w-4 rounded border-stone-300 text-ink-600 focus:ring-ink-600'
        })
    )
    notify_on_completion = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={
            'class': 'h-4 w-4 rounded border-stone-300 text-ink-600 focus:ring-ink-600'
        })
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        site_settings = SiteSettings.get()
        self.fields['language'].choices = site_settings.get_transcription_language_choices()
        self.fields['language'].initial = transcription_languages.default_code(site_settings, get_language())

        if user and hasattr(user, 'profile'):
            profile = user.profile

            # Set defaults from profile
            self.fields['whisper_model'].initial = profile.effective_default_model
            self.fields['processing_strategy'].initial = profile.effective_default_strategy
            self.fields['delete_after_transcription'].initial = profile.delete_file_after_transcription
            self.fields['notify_on_completion'].initial = profile.email_notifications

            # Hide cloud options if secure mode
            if profile.is_transcription_secure:
                self.fields['processing_strategy'].choices = [
                    ('local_secure', _('Local Secure (100% Private)'))
                ]


    def clean(self):
        cleaned_data = super().clean()
        file = cleaned_data.get('file')
        url = cleaned_data.get('url')

        model = cleaned_data.get('whisper_model')
        language = cleaned_data.get('language')
        if model and language and not transcription_languages.model_supports(model, language):
            self.add_error('language', _('The selected model does not support %(language)s. Choose another model or language.') % {
                'language': transcription_languages.label(language),
            })

        if not file and not url:
            raise forms.ValidationError(
                _('Please provide either a file upload or a URL to download from.')
            )

        if file and url:
            raise forms.ValidationError(
                _('Please provide either a file upload or a URL, not both.')
            )

        return cleaned_data


class UserSettingsForm(forms.ModelForm):
    """Form for user self-service settings at /settings/."""

    class Meta:
        model = UserProfile
        fields = [
            'default_model',
            'default_strategy',
            'language',
            'retention_files_days',
            'retention_transcriptions_days',
            'delete_file_after_transcription',
            'email_notifications',
            'secure_mode_transcription_user',
            'secure_mode_summarization_user',
        ]
        widgets = {
            'default_model': forms.Select(attrs={
                'class': 'block w-full rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6'
            }),
            'default_strategy': forms.Select(attrs={
                'class': 'block w-full rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6'
            }),
            'language': forms.Select(attrs={
                'class': 'block w-full rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6'
            }),
            'retention_files_days': forms.NumberInput(attrs={
                'class': 'block w-full rounded-md border-0 py-1.5 pl-3 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6',
                'min': '1',
                'placeholder': _('Leave empty for default')
            }),
            'retention_transcriptions_days': forms.NumberInput(attrs={
                'class': 'block w-full rounded-md border-0 py-1.5 pl-3 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6',
                'min': '1',
                'placeholder': _('Leave empty for default')
            }),
        }

    def __init__(self, *args, site_settings=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.site_settings = site_settings
        instance = kwargs.get('instance')

        # Add empty option for "use default" fields, filtered by enabled models
        ss = site_settings or SiteSettings.get()
        enabled_models = ss.get_local_model_choices() + ss.get_cloud_model_choices()
        self.fields['default_model'].choices = [('', _('-- Use site default --'))] + enabled_models
        self.fields['default_strategy'].choices = [('', _('-- Use site default --'))] + list(Transcription.Strategy.choices)

        # Hide/disable fields based on admin or global enforcement (superusers exempt from global)
        ss = site_settings or SiteSettings.get()
        global_secure_transcription = ss.secure_mode_transcription and not instance.user.is_superuser
        global_secure_summarization = ss.secure_mode_summarization and not instance.user.is_superuser
        if instance and (instance.secure_mode_transcription_enforced or global_secure_transcription):
            # Remove strategy field if secure mode is enforced
            if 'default_strategy' in self.fields:
                del self.fields['default_strategy']
            # Disable secure_mode_transcription_user toggle
            self.fields['secure_mode_transcription_user'].disabled = True
            if global_secure_transcription:
                self.fields['secure_mode_transcription_user'].help_text = _('Secure mode for transcription is enabled globally by administrator')
            else:
                self.fields['secure_mode_transcription_user'].help_text = _('Secure mode for transcription is enforced by administrator')
        if instance and (instance.secure_mode_summarization_enforced or global_secure_summarization):
            self.fields['secure_mode_summarization_user'].disabled = True
            if global_secure_summarization:
                self.fields['secure_mode_summarization_user'].help_text = _('Secure mode for summarization is enabled globally by administrator')
            else:
                self.fields['secure_mode_summarization_user'].help_text = _('Secure mode for summarization is enforced by administrator')

        # Retention: show the inherited default and cap the input at the admin limit
        if instance:
            for field_name, default, cap in (
                ('retention_files_days', instance.default_retention_files_days, instance.retention_files_cap),
                ('retention_transcriptions_days', instance.default_retention_transcriptions_days,
                 instance.retention_transcriptions_cap),
            ):
                attrs = self.fields[field_name].widget.attrs
                if default is not None:
                    attrs['placeholder'] = _('Default: %(days)s days') % {'days': default}
                else:
                    attrs['placeholder'] = _('Default: never delete')
                if cap is not None:
                    attrs['max'] = cap

    def _clean_retention(self, field_name, cap):
        value = self.cleaned_data.get(field_name)
        if value is not None and cap is not None and value > cap:
            raise forms.ValidationError(
                _('Maximum allowed by administrator is %(days)s days.') % {'days': cap}
            )
        return value

    def clean_retention_files_days(self):
        return self._clean_retention('retention_files_days', self.instance.retention_files_cap)

    def clean_retention_transcriptions_days(self):
        return self._clean_retention('retention_transcriptions_days', self.instance.retention_transcriptions_cap)


_SELECT_CLASS = (
    'block w-full rounded-md border-0 py-1.5 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 '
    'focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6'
)
_NUMBER_CLASS = (
    'block w-full rounded-md border-0 py-1.5 pl-3 text-stone-900 shadow-sm ring-1 ring-inset ring-stone-300 '
    'focus:ring-2 focus:ring-inset focus:ring-ink-600 sm:max-w-xs sm:text-sm sm:leading-6'
)


class _ProfileSettingsFormBase(forms.ModelForm):
    """Shared logic of the settings section forms.

    Every adjustment applies only when the section owns the field. save() writes
    only the section's own enabled fields, so a save from a stale page never
    overwrites what another section (or the language switch) stored meanwhile.
    """

    class Meta:
        model = UserProfile
        fields = []
        widgets = {
            'default_model': forms.Select(attrs={'class': _SELECT_CLASS}),
            'default_strategy': forms.Select(attrs={'class': _SELECT_CLASS}),
            'language': forms.Select(attrs={'class': _SELECT_CLASS}),
            'retention_files_days': forms.NumberInput(attrs={
                'class': _NUMBER_CLASS, 'min': '1', 'placeholder': _('Leave empty for default'),
            }),
            'retention_transcriptions_days': forms.NumberInput(attrs={
                'class': _NUMBER_CLASS, 'min': '1', 'placeholder': _('Leave empty for default'),
            }),
        }

    def __init__(self, *args, site_settings=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.site_settings = site_settings or SiteSettings.get()
        ss = self.site_settings
        instance = self.instance
        fields = self.fields

        if 'default_model' in fields:
            enabled_models = ss.get_local_model_choices() + ss.get_cloud_model_choices()
            fields['default_model'].choices = [('', _('-- Use site default --'))] + enabled_models
        if 'default_strategy' in fields:
            fields['default_strategy'].choices = (
                [('', _('-- Use site default --'))] + list(Transcription.Strategy.choices))

        # Admin or global enforcement (superusers exempt from global)
        is_superuser = instance.user.is_superuser
        global_secure_transcription = ss.secure_mode_transcription and not is_superuser
        global_secure_summarization = ss.secure_mode_summarization and not is_superuser
        if instance.secure_mode_transcription_enforced or global_secure_transcription:
            fields.pop('default_strategy', None)
            if 'secure_mode_transcription_user' in fields:
                field = fields['secure_mode_transcription_user']
                field.disabled = True
                if global_secure_transcription:
                    field.help_text = _('Secure mode for transcription is enabled globally by administrator')
                else:
                    field.help_text = _('Secure mode for transcription is enforced by administrator')
        if (instance.secure_mode_summarization_enforced or global_secure_summarization) \
                and 'secure_mode_summarization_user' in fields:
            field = fields['secure_mode_summarization_user']
            field.disabled = True
            if global_secure_summarization:
                field.help_text = _('Secure mode for summarization is enabled globally by administrator')
            else:
                field.help_text = _('Secure mode for summarization is enforced by administrator')

        # Retention: show the inherited default and cap the input at the admin limit
        for field_name, default, cap in (
            ('retention_files_days', instance.default_retention_files_days, instance.retention_files_cap),
            ('retention_transcriptions_days', instance.default_retention_transcriptions_days,
             instance.retention_transcriptions_cap),
        ):
            if field_name not in fields:
                continue
            attrs = fields[field_name].widget.attrs
            if default is not None:
                attrs['placeholder'] = _('Default: %(days)s days') % {'days': default}
            else:
                attrs['placeholder'] = _('Default: never delete')
            if cap is not None:
                attrs['max'] = cap

    def save(self, commit=True):
        instance = super().save(commit=False)
        if commit:
            instance.save(update_fields=[
                name for name, field in self.fields.items() if not field.disabled
            ])
        return instance


class GeneralSettingsForm(_ProfileSettingsFormBase):
    """Settings section: interface language and email notifications."""

    class Meta(_ProfileSettingsFormBase.Meta):
        fields = ['language', 'email_notifications']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Hidden on the page when notifications are off globally: drop the field,
        # otherwise every save would reset the stored preference to False.
        if not self.site_settings.email_notifications_enabled:
            self.fields.pop('email_notifications', None)


class TranscriptionSettingsForm(_ProfileSettingsFormBase):
    """Settings section: transcription defaults."""

    class Meta(_ProfileSettingsFormBase.Meta):
        fields = ['default_strategy', 'default_model', 'delete_file_after_transcription']


class PrivacySettingsForm(_ProfileSettingsFormBase):
    """Settings section: data retention and secure mode."""

    class Meta(_ProfileSettingsFormBase.Meta):
        fields = [
            'retention_files_days',
            'retention_transcriptions_days',
            'secure_mode_transcription_user',
            'secure_mode_summarization_user',
        ]

    def _clean_retention(self, field_name, cap):
        value = self.cleaned_data.get(field_name)
        if value is not None and cap is not None and value > cap:
            raise forms.ValidationError(
                _('Maximum allowed by administrator is %(days)s days.') % {'days': cap}
            )
        return value

    def clean_retention_files_days(self):
        return self._clean_retention('retention_files_days', self.instance.retention_files_cap)

    def clean_retention_transcriptions_days(self):
        return self._clean_retention('retention_transcriptions_days', self.instance.retention_transcriptions_cap)

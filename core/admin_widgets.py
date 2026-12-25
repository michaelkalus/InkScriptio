"""Admin form widgets for SiteSettings.

Renders the JSONField "enabled models" lists as checkboxes over the built-in
model keys (the WhisperModel enum) plus a free-text field for adding custom keys
that are not in the built-in list. The stored/submitted value stays a plain list
of strings, so the model helpers that read these JSONFields
(get_local_model_choices, etc.) keep working unchanged and no migration is needed.

Note: a built-in model being listed does NOT mean it works on this deployment -
availability still depends on installed dependencies (e.g. nvidia-parakeet needs
the NeMo toolkit) and downloaded model files.

Admin-facing strings are translatable (the admin follows the active language).
No inline scripts are emitted (CSP-friendly).
"""

import re

from django import forms
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.utils.translation import gettext
from unfold.widgets import UnfoldAdminTextInputWidget

from accounts.oidc_claims import normalize_domains


class ModelChoiceCheckboxWidget(forms.Widget):
    """Checkbox list over known model keys + a comma-separated custom text input.

    - Built-in choices render as checkboxes (checked when present in the value).
    - Stored values that are not among the built-in choices render as extra
      checked checkboxes so the admin can see and remove them.
    - The text input lets the admin add custom keys not in the built-in list.
    """

    class Media:
        css = {'all': ('admin/inkscriptio_model_field.css',)}

    def __init__(self, known_choices=(), attrs=None):
        self.known_choices = list(known_choices)
        self.notes = {}  # model key -> short note shown next to it
        super().__init__(attrs)

    def value_from_datadict(self, data, files, name):
        if hasattr(data, 'getlist'):
            checked = data.getlist(name)
        else:
            checked = data.get(name, [])
            if not isinstance(checked, list):
                checked = [checked]

        custom_raw = data.get(name + '_custom', '') or ''
        customs = [part.strip() for part in custom_raw.split(',') if part.strip()]

        merged = []
        for key in list(checked) + customs:
            key = (key or '').strip()
            if key and key not in merged:
                merged.append(key)
        return merged

    def render(self, name, value, attrs=None, renderer=None):
        selected = list(value or [])
        selected_set = set(selected)
        known_keys = {key for key, _ in self.known_choices}

        verified_rows = format_html_join(
            '',
            '<label class="inkscriptio-model-checkbox">'
            '<input type="checkbox" name="{}" value="{}"{}> '
            '<span class="inkscriptio-model-label">{}{}</span> <code>{}</code>'
            '</label>',
            (
                (name, key, mark_safe(' checked') if key in selected_set else '', label,
                 format_html('<small class="inkscriptio-model-note">{}</small>', self.notes[key])
                 if key in self.notes else '', key)
                for key, label in self.known_choices
            ),
        )

        extras = [v for v in selected if v not in known_keys]
        custom_section = ''
        if extras:
            extra_rows = format_html_join(
                '',
                '<label class="inkscriptio-model-checkbox">'
                '<input type="checkbox" name="{}" value="{}" checked> '
                '<code>{}</code></label>',
                ((name, v, v) for v in extras),
            )
            custom_section = format_html(
                '<div class="inkscriptio-model-custom-section">'
                '<p class="inkscriptio-model-subhead">{}</p>'
                '<div class="inkscriptio-model-grid">{}</div>'
                '</div>',
                gettext('Custom'), extra_rows,
            )

        custom_input = UnfoldAdminTextInputWidget().render(
            name + '_custom', '',
            attrs={
                'id': 'id_%s_custom' % name,
                'placeholder': gettext('e.g. my-finetuned-model, another-key'),
            },
        )

        return format_html(
            '<div class="inkscriptio-model-field">'
            '<div class="inkscriptio-model-section">'
            '<p class="inkscriptio-model-subhead">{}</p>'
            '<div class="inkscriptio-model-grid">{}</div>'
            '</div>'
            '{}'
            '<p class="help inkscriptio-model-help">{}</p>'
            '<div class="inkscriptio-model-add">'
            '<label for="id_{}_custom">{}</label>'
            '{}'
            '</div>'
            '</div>',
            gettext('Built-in models'), verified_rows, custom_section,
            gettext('Nothing checked = all models available to users. '
                    'Check only the models you want to expose.'),
            name, gettext('Add custom model keys (comma-separated)'), custom_input,
        )


class ModelListField(forms.Field):
    """Form field storing a JSON list of model keys, edited via checkboxes.

    Accepts arbitrary (custom) keys - it does NOT validate against known_choices,
    so admins can enable models that are not in the built-in list.
    """

    widget = ModelChoiceCheckboxWidget

    def __init__(self, known_choices=(), **kwargs):
        self.known_choices = list(known_choices)
        kwargs.setdefault('required', False)
        kwargs['widget'] = ModelChoiceCheckboxWidget(known_choices=self.known_choices)
        super().__init__(**kwargs)

    def clean(self, value):
        if value is None:
            value = []
        cleaned = []
        for key in value:
            key = (key or '').strip()
            if key and key not in cleaned:
                cleaned.append(key)
        if self.required and not cleaned:
            raise forms.ValidationError(self.error_messages['required'], code='required')
        return cleaned


_DOMAIN_RE = re.compile(r'^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$')


class DomainListField(forms.Field):
    """Form field storing a JSON list of email domains, edited as plain text.

    Shown as "example.com, acme.cz"; split on commas and whitespace, lower-cased
    and de-duplicated. An entry without a dot or with characters outside
    [a-z0-9.-] is rejected.
    """

    widget = UnfoldAdminTextInputWidget

    def prepare_value(self, value):
        if isinstance(value, (list, tuple)):
            return ', '.join(str(item) for item in value)
        return value or ''

    def to_python(self, value):
        if not value:
            return []
        return normalize_domains(re.split(r'[,\s]+', str(value)))

    def clean(self, value):
        domains = self.to_python(value)
        for domain in domains:
            if not _DOMAIN_RE.match(domain):
                raise forms.ValidationError(
                    gettext('"%(domain)s" is not a valid email domain (example: example.com).'),
                    code='invalid', params={'domain': domain})
        if self.required and not domains:
            raise forms.ValidationError(self.error_messages['required'], code='required')
        return domains

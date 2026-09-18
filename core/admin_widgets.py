"""Admin form widgets for SiteSettings.

Renders the JSONField "enabled models" lists as checkboxes over the known
(verified) model keys plus a free-text field for adding custom, not-yet-verified
keys. The stored/submitted value stays a plain list of strings, so the model
helpers that read these JSONFields (get_local_model_choices, etc.) keep working
unchanged and no migration is needed.

Admin-facing strings are English on purpose (the admin stays in English).
No inline scripts are emitted (CSP-friendly).
"""

from django import forms
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe


class ModelChoiceCheckboxWidget(forms.Widget):
    """Checkbox list over known model keys + a comma-separated custom text input.

    - Known choices render as checkboxes (checked when present in the value).
    - Stored values that are not among the known choices render as extra checked
      checkboxes so the admin can see and remove them.
    - The text input lets the admin add new custom keys we have not verified yet.
    """

    def __init__(self, known_choices=(), attrs=None):
        self.known_choices = list(known_choices)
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

        rows = []
        for key, label in self.known_choices:
            checked = mark_safe(' checked') if key in selected_set else ''
            rows.append(format_html(
                '<label class="inkscriptio-model-checkbox" style="display:block;margin:2px 0">'
                '<input type="checkbox" name="{}" value="{}"{}> {} <code>{}</code>'
                '</label>',
                name, key, checked, label, key,
            ))
        boxes = mark_safe(''.join(rows))

        extras = [v for v in selected if v not in known_keys]
        extra_html = ''
        if extras:
            extra_rows = format_html_join(
                '',
                '<label class="inkscriptio-model-checkbox" style="display:block;margin:2px 0">'
                '<input type="checkbox" name="{}" value="{}" checked> <code>{}</code> (custom)'
                '</label>',
                ((name, v, v) for v in extras),
            )
            extra_html = format_html(
                '<div class="inkscriptio-model-extras" style="margin-top:6px">'
                '<p style="margin:0 0 2px">Custom (unverified) models:</p>{}</div>',
                extra_rows,
            )

        return format_html(
            '<div class="inkscriptio-model-field">'
            '<div class="inkscriptio-model-boxes">{}</div>'
            '{}'
            '<p class="inkscriptio-model-custom" style="margin-top:6px">'
            'Add custom model keys (comma-separated): '
            '<input type="text" name="{}_custom" value="" size="40" '
            'placeholder="e.g. my-finetuned-model, another-key">'
            '</p>'
            '<p class="help">Nothing checked = all models available to users. '
            'Check only the models you want to expose.</p>'
            '</div>',
            boxes, extra_html, name,
        )


class ModelListField(forms.Field):
    """Form field storing a JSON list of model keys, edited via checkboxes.

    Accepts arbitrary (custom) keys - it does NOT validate against known_choices,
    so admins can enable models we have not verified yet.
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

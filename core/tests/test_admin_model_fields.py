from django import forms
from django.http import QueryDict
from django.test import TestCase

from core.admin_widgets import ModelChoiceCheckboxWidget, ModelListField
from core.models import SiteSettings, Transcription


CLOUD_KEYS = ('openai-whisper', 'google-stt', 'elevenlabs-stt', 'deepgram-nova3')
LOCAL_CHOICES = [
    (k, v) for k, v in Transcription.WhisperModel.choices if k not in CLOUD_KEYS
]


class _LocalModelsForm(forms.Form):
    models = ModelListField(known_choices=LOCAL_CHOICES, required=False)


def _post(pairs):
    """Build a QueryDict mimicking an HTML form submission (repeated keys allowed)."""
    qd = QueryDict(mutable=True)
    for key, value in pairs:
        qd.appendlist(key, value)
    return qd


class ModelListFieldCleanTest(TestCase):
    def test_checked_boxes_become_list(self):
        form = _LocalModelsForm(data=_post([('models', 'turbo'), ('models', 'large-v3')]))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['models'], ['turbo', 'large-v3'])

    def test_empty_submission_is_empty_list(self):
        # Nothing checked, no custom text -> empty list, which the model treats as "all".
        form = _LocalModelsForm(data=_post([]))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['models'], [])

    def test_custom_text_added(self):
        form = _LocalModelsForm(data=_post([
            ('models', 'turbo'),
            ('models_custom', 'my-model, another-one'),
        ]))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['models'], ['turbo', 'my-model', 'another-one'])

    def test_custom_text_deduped_with_checkbox(self):
        form = _LocalModelsForm(data=_post([
            ('models', 'turbo'),
            ('models_custom', 'turbo, x'),
        ]))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['models'], ['turbo', 'x'])

    def test_custom_text_strips_whitespace_and_blanks(self):
        form = _LocalModelsForm(data=_post([
            ('models_custom', '  ,  spaced-model ,, x '),
        ]))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['models'], ['spaced-model', 'x'])

    def test_unverified_checkbox_value_is_preserved(self):
        # A value not in known_choices, submitted as a checkbox, must survive.
        form = _LocalModelsForm(data=_post([('models', 'weird-custom')]))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['models'], ['weird-custom'])


class ModelListWidgetRenderTest(TestCase):
    def test_render_marks_selected_checkboxes(self):
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo'])
        # turbo checkbox present and checked
        self.assertIn('value="turbo"', html)
        self.assertRegex(html, r'value="turbo"[^>]*checked')
        # base present but not checked
        self.assertIn('value="base"', html)
        self.assertNotRegex(html, r'value="base"[^>]*checked')

    def test_render_shows_stored_unverified_value_as_checkbox(self):
        # A stored value not among known choices must render as a checked checkbox
        # so the admin can see and remove it.
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo', 'weird-custom'])
        self.assertIn('value="weird-custom"', html)
        self.assertRegex(html, r'value="weird-custom"[^>]*checked')

    def test_render_includes_custom_text_input(self):
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', [])
        self.assertIn('name="models_custom"', html)

    def test_render_does_not_emit_inline_script(self):
        # CSP: no inline JS in the widget markup.
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo'])
        self.assertNotIn('<script', html.lower())

    def test_render_uses_grid_container_for_verified_models(self):
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo'])
        self.assertIn('inkscriptio-model-grid', html)

    def test_render_separates_verified_and_custom_sections(self):
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo', 'weird-custom'])
        # A distinct custom section wraps unverified stored values.
        self.assertIn('inkscriptio-model-custom-section', html)

    def test_no_custom_section_when_no_extras(self):
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo'])
        self.assertNotIn('inkscriptio-model-custom-section', html)

    def test_widget_declares_css_media(self):
        # Assert on the raw declaration (str(media) would resolve URLs via the
        # staticfiles manifest, which is not built in the test env).
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        self.assertIn('admin/inkscriptio_model_field.css', widget.media._css['all'])

    def test_help_text_precedes_add_custom_input(self):
        # "Nothing checked = all" applies to every checkbox, so it must sit
        # above the add-custom block, not read as part of it.
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo'])
        self.assertLess(html.index('Nothing checked'), html.index('name="models_custom"'))

    def test_custom_input_uses_unfold_styling(self):
        # The free-text input must match the rest of the admin form inputs.
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', [])
        self.assertIn('border-base-200', html)

    def test_builtin_section_not_labelled_verified(self):
        # These are the built-in enum models, not a curated "verified" list -
        # availability still depends on installed deps (e.g. Parakeet needs NeMo).
        widget = ModelListField(known_choices=LOCAL_CHOICES).widget
        html = widget.render('models', ['turbo'])
        self.assertIn('Built-in models', html)
        self.assertNotIn('Verified models', html)


class SiteSettingsAdminFormIntegrationTest(TestCase):
    def _form_class(self):
        from core.admin import SiteSettingsAdminForm
        return SiteSettingsAdminForm

    def test_model_list_fields_use_checkbox_widget(self):
        form = self._form_class()()
        for name in (
            'enabled_local_models',
            'enabled_cloud_models',
            'enabled_live_local_models',
            'enabled_live_cloud_models',
        ):
            self.assertIsInstance(
                form.fields[name].widget, ModelChoiceCheckboxWidget,
                msg=f'{name} should render as checkboxes',
            )

    def test_initial_reflects_stored_values(self):
        settings = SiteSettings.get()
        settings.enabled_local_models = ['turbo', 'weird-custom']
        settings.save()
        form = self._form_class()(instance=settings)
        html = str(form['enabled_local_models'])
        self.assertRegex(html, r'value="turbo"[^>]*checked')
        # Stored unverified value survives round-trip through the form.
        self.assertRegex(html, r'value="weird-custom"[^>]*checked')

    def test_cloud_field_only_offers_cloud_models(self):
        form = self._form_class()()
        html = str(form['enabled_cloud_models'])
        self.assertIn('value="google-stt"', html)
        self.assertNotIn('value="turbo"', html)


class LiveModelHintTest(TestCase):
    LOCAL = 'not enabled in Enabled local models, will not be offered'
    CLOUD = 'not enabled in Enabled cloud models, will not be offered'

    def html(self, field, **stored):
        from core.admin import SiteSettingsAdminForm
        site = SiteSettings.get()
        for name, value in stored.items():
            setattr(site, name, value)
        return str(SiteSettingsAdminForm(instance=site)[field])

    def test_live_model_missing_from_the_general_list_is_marked(self):
        html = self.html('enabled_live_local_models', enabled_local_models=['turbo', 'whisperx-large-v3'])
        self.assertEqual(html.count(self.LOCAL), 1)
        row = html[html.index('value="large-v3"'):]
        self.assertIn(self.LOCAL, row[:row.index('</label>')])

    def test_cloud_model_is_marked(self):
        html = self.html('enabled_live_cloud_models', enabled_cloud_models=['openai-whisper'])
        self.assertEqual(html.count(self.CLOUD), 1)

    def test_empty_general_list_means_all_models(self):
        self.assertNotIn(self.LOCAL, self.html('enabled_live_local_models', enabled_local_models=[]))

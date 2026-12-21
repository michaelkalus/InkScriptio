"""The admin interface is available in Czech as well as English.

The coverage tests walk everything an administrator can see for the models
registered in the admin (model names, field names, help texts, fieldset
titles and descriptions, sidebar) and fail when a string has no Czech
translation. A new field or fieldset therefore needs an entry in
locale/cs/LC_MESSAGES/django.po (and compilemessages) before the suite passes.
"""
from io import StringIO

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from django.utils.functional import Promise

from core import diagnostics
from core.models import SiteSettings

OUR_APPS = ('core', 'accounts')

# Identical in both languages (brand names, technical terms)
SAME_IN_CZECH = {'Metadata', 'SSO (OpenID Connect)', 'prompt', 'text', 'user agent'}


def _czech_catalog():
    return translation.trans_real.translation('cs')._catalog


def _msgid(value):
    """The source string of a lazy translation, or None for a plain string."""
    if isinstance(value, Promise):
        return value._args[0]
    return None


def _admin_models():
    seen = []
    for model, model_admin in admin.site._registry.items():
        models = [model] + [inline.model for inline in model_admin.inlines]
        for m in models:
            if m._meta.app_label in OUR_APPS and m not in seen:
                seen.append(m)
    return seen


class AdminCzechCoverageTest(TestCase):
    def assertTranslated(self, value, where):
        msgid = _msgid(value)
        self.assertIsNotNone(msgid, f'{where}: "{value}" is not marked for translation')
        if msgid in SAME_IN_CZECH:
            return
        self.assertIn(msgid, _czech_catalog(), f'{where}: no Czech translation for "{msgid}"')

    def test_model_names(self):
        for model in _admin_models():
            opts = model._meta
            self.assertTranslated(opts.verbose_name, opts.label)
            self.assertTranslated(opts.verbose_name_plural, opts.label)

    def test_field_names_and_help_texts(self):
        for model in _admin_models():
            for field in model._meta.get_fields():
                if not hasattr(field, '_verbose_name') or field.auto_created:
                    continue  # reverse relation, implicit "ID" primary key
                where = f'{model._meta.label}.{field.name}'
                self.assertTranslated(field.verbose_name, where)
                if field.help_text:
                    self.assertTranslated(field.help_text, where + ' help_text')

    def test_fieldsets(self):
        for model, model_admin in admin.site._registry.items():
            if model._meta.app_label not in OUR_APPS and model is not User:
                continue
            holders = [model_admin] + [inline for inline in model_admin.inlines]
            for holder in holders:
                for title, options in (getattr(holder, 'fieldsets', None) or ()):
                    where = f'{holder.__name__ if isinstance(holder, type) else type(holder).__name__} fieldset'
                    if title is not None:
                        self.assertTranslated(title, where)
                    if options.get('description'):
                        self.assertTranslated(options['description'], where)

    def test_site_settings_form_fields(self):
        from core.admin import SiteSettingsAdminForm
        for name in ('secure_mode_both', 'automation_external_channels'):
            field = SiteSettingsAdminForm.base_fields[name]
            self.assertTranslated(field.label, name)
            self.assertTranslated(field.help_text, name)

    def test_sidebar(self):
        for group in settings.UNFOLD['SIDEBAR']['navigation']:
            self.assertTranslated(group['title'], 'sidebar')
            for item in group['items']:
                self.assertTranslated(item['title'], 'sidebar')

    def test_derived_field_label_is_czech(self):
        field = SiteSettings._meta.get_field('chunk_duration_minutes')
        with translation.override('cs'):
            self.assertEqual(str(field.verbose_name), 'délka části (min)')
        with translation.override('en'):
            self.assertEqual(str(field.verbose_name), 'chunk duration minutes')

    def test_translatable_labels_create_no_migration(self):
        out = StringIO()
        try:
            call_command('makemigrations', '--check', '--dry-run', stdout=out, stderr=out)
        except SystemExit:
            self.fail('Model changes without a migration:\n' + out.getvalue())


@override_settings(OIDC_RP_CLIENT_ID='')  # no SSO session-refresh redirect
class AdminCzechPagesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_superuser('root', 'root@example.com', 'pw')
        cls.settings_pk = SiteSettings.get().pk

    def setUp(self):
        self.client.force_login(self.admin_user)
        # a request under /cs/ leaves Czech active for the following tests
        self.addCleanup(translation.deactivate)

    def _settings_page(self, lang):
        with translation.override(lang):
            url = reverse('admin:core_sitesettings_change', args=[self.settings_pk])
        return self.client.get(url)

    def test_site_settings_in_czech(self):
        response = self._settings_page('cs')
        self.assertEqual(response.status_code, 200)
        for text in ('Diagnostika systému', 'Povolené modely', 'Generátor demo odkazu',
                     'Celery workery a fronty', 'Bezpečný režim (přepis + sumarizace)',
                     'Vestavěné modely', 'Statistiky a logy'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'System Diagnostics')
        # texts of the panel scripts come from the server, too
        self.assertEqual(response.context['sitesettings_i18n']['retest'], 'Otestovat znovu')

    def test_site_settings_in_english(self):
        response = self._settings_page('en')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'System Diagnostics')
        self.assertContains(response, 'Enabled Models')
        self.assertNotContains(response, 'Diagnostika systému')

    def test_language_switch_is_offered(self):
        response = self._settings_page('cs')
        self.assertContains(response, reverse('set_language'))
        self.assertContains(response, 'name="language" type="hidden" value="en"')
        self.assertContains(response, 'name="language" type="hidden" value="cs"')

    def test_switching_language_saves_it_to_the_profile(self):
        self.client.post(reverse('set_language'), {'language': 'cs', 'next': '/en/admin/'})
        self.admin_user.profile.refresh_from_db()
        self.assertEqual(self.admin_user.profile.language, 'cs')

    def test_usage_report_in_czech(self):
        with translation.override('cs'):
            url = reverse('admin:sitesettings_usage_report')
        response = self.client.get(url)
        self.assertContains(response, 'Přehled využití')
        self.assertContains(response, 'Podle strategie')

    def test_user_list_and_changelists_render_in_czech(self):
        with translation.override('cs'):
            urls = [reverse(f'admin:{opts.app_label}_{opts.model_name}_changelist')
                    for opts in (m._meta for m in admin.site._registry)
                    if opts.model_name != 'sitesettings']
        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)

    @override_settings(EMAIL_HOST='')
    def test_diagnostic_message_follows_the_language(self):
        with translation.override('cs'):
            self.assertEqual(diagnostics.test_smtp('root@example.com')['message'],
                             'EMAIL_HOST není nastaveno v .env')
        with translation.override('en'):
            self.assertEqual(diagnostics.test_smtp('root@example.com')['message'],
                             'EMAIL_HOST is not configured in .env')

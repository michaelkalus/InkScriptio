"""Settings frame: a page per section with a shared sidebar."""
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from accounts.models import ApiKey
from core.models import Automation, SiteSettings, Transcription, UserProfile

SECTION_URLS = ('core:user_settings', 'core:settings_transcription',
                'core:settings_privacy', 'core:settings_api_keys')
SIDEBAR_URLS = SECTION_URLS + ('core:automation_list', 'core:template_list')


class SettingsPagesTestBase(TestCase):
    def setUp(self):
        # requests under /cs/ leave Czech active in this thread
        self.addCleanup(translation.activate, settings.LANGUAGE_CODE)
        self.site = SiteSettings.get()
        self.user = User.objects.create_user('pageuser', 'page@example.com', 'pw')
        self.client.login(username='pageuser', password='pw')

    def _profile(self):
        return UserProfile.objects.get(user=self.user)


class SettingsFrameTest(SettingsPagesTestBase):
    def test_each_section_renders_in_frame_with_current_item(self):
        for name in SECTION_URLS:
            with self.subTest(section=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                for other in SIDEBAR_URLS:
                    self.assertIn(f'href="{reverse(other)}"', html)
                self.assertIn(f'href="{reverse(name)}" aria-current="page"', html)

    def test_anonymous_redirected_to_login(self):
        self.client.logout()
        for name in SECTION_URLS:
            with self.subTest(section=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn('/accounts/login/', response['Location'])


class SettingsSaveTest(SettingsPagesTestBase):
    def test_privacy_invalid_post_rerenders_in_frame(self):
        self.site.max_retention_files_days = 60
        self.site.save()
        response = self.client.post(reverse('core:settings_privacy'), {'retention_files_days': 90})
        self.assertEqual(response.status_code, 200)
        self.assertIn('retention_files_days', response.context['form'].errors)
        self.assertContains(response, reverse('core:settings_api_keys'))
        self.assertIsNone(self._profile().retention_files_days)

    def test_invalid_post_hints_show_saved_values(self):
        self.site.max_retention_files_days = 60
        self.site.default_retention_transcriptions_days = None
        self.site.save()
        response = self.client.post(reverse('core:settings_privacy'),
                                    {'retention_files_days': 90, 'retention_transcriptions_days': 3})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Currently applied: 3 days')
        self.assertContains(response, 'Currently applied: never delete')

    def test_general_save_redirects_and_keeps_privacy(self):
        UserProfile.objects.filter(user=self.user).update(retention_files_days=7)
        response = self.client.post(reverse('core:user_settings'), {'language': ''})
        self.assertRedirects(response, reverse('core:user_settings'), fetch_redirect_response=False)
        self.assertEqual(self._profile().retention_files_days, 7)

    def test_language_change_redirects_to_new_prefix(self):
        response = self.client.post('/en/settings/', {'language': 'cs'})
        self.assertTrue(response['Location'].startswith('/cs/settings/'), response['Location'])
        response = self.client.post('/cs/settings/', {'language': 'en'})
        self.assertTrue(response['Location'].startswith('/en/settings/'), response['Location'])
        response = self.client.post('/cs/settings/', {'language': ''})
        self.assertTrue(response['Location'].startswith('/cs/settings/'), response['Location'])

    def test_transcription_page_shows_effective_model(self):
        self.site.default_model = 'large-v3'
        self.site.save()
        label = dict(Transcription.WhisperModel.choices)['large-v3']
        response = self.client.get(reverse('core:settings_transcription'))
        self.assertContains(response, f'In use: {label}')

    def test_transcription_page_shows_forced_strategy(self):
        self.site.secure_mode_transcription = True
        self.site.default_strategy = Transcription.Strategy.CLOUD
        self.site.save()
        response = self.client.get(reverse('core:settings_transcription'))
        self.assertNotContains(response, 'name="default_strategy"')
        self.assertContains(response, f'In use: {Transcription.Strategy.LOCAL.label}')


class ApiKeysPageTest(SettingsPagesTestBase):
    def setUp(self):
        super().setUp()
        self.site.api_enabled = True
        self.site.save()

    def test_api_key_created_shown_once_on_api_page(self):
        response = self.client.post(
            reverse('core:api_key_create'), {'name': 'AI Noter', 'scopes': ['upload']})
        self.assertRedirects(response, reverse('core:settings_api_keys'), fetch_redirect_response=False)
        plaintext = self.client.session['new_api_key']
        first = self.client.get(reverse('core:settings_api_keys'))
        self.assertEqual(first.content.decode().count(plaintext), 1)
        second = self.client.get(reverse('core:settings_api_keys'))
        self.assertNotIn(plaintext, second.content.decode())

    def test_api_keys_isolated(self):
        owner = User.objects.create_user('keyowner', 'k@example.com', 'pw')
        ApiKey.create_key(owner, 'Owner device key')
        response = self.client.get(reverse('core:settings_api_keys'))
        self.assertNotContains(response, 'Owner device key')
        self.assertIsNone(response.context['settings_nav_counts']['api_keys'])

    def test_api_keys_count_in_sidebar(self):
        ApiKey.create_key(self.user, 'Mine')
        response = self.client.get(reverse('core:settings_api_keys'))
        self.assertEqual(response.context['settings_nav_counts']['api_keys'], 1)


class SettingsToolsInFrameTest(SettingsPagesTestBase):
    def setUp(self):
        super().setUp()
        self.site.automations_enabled = True
        self.site.save()

    def test_templates_moved(self):
        self.assertTrue(reverse('core:template_list').endswith('/settings/templates/'))

    def test_old_templates_url_redirects(self):
        for lang in ('cs', 'en'):
            with self.subTest(lang=lang):
                response = self.client.get(f'/{lang}/templates/')
                self.assertEqual(response.status_code, 301)
                self.assertTrue(response['Location'].endswith(f'/{lang}/settings/templates/'),
                                response['Location'])

    def test_template_list_in_frame(self):
        response = self.client.get(reverse('core:template_list'))
        html = response.content.decode()
        self.assertIn(f'href="{reverse("core:template_list")}" aria-current="page"', html)
        self.assertIn(f'href="{reverse("core:settings_privacy")}"', html)
        self.assertIn('id="create-form"', html)

    def test_automation_edit_in_frame(self):
        automation = Automation.objects.create(
            owner=self.user, name='Meetings', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        url = reverse('core:automation_edit', args=[automation.pk])
        list_url = reverse('core:automation_list')
        for response in (self.client.get(url), self.client.post(url, {'name': '', 'trigger_type': 'transcription_completed'})):
            with self.subTest(method=response.request['REQUEST_METHOD']):
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn(f'href="{list_url}" aria-current="page"', html)
                self.assertIn(f'href="{reverse("core:settings_privacy")}"', html)
                self.assertIn('name="trigger_type"', html)

    def test_automation_list_in_frame(self):
        response = self.client.get(reverse('core:automation_list'))
        self.assertContains(response, f'href="{reverse("core:automation_list")}" aria-current="page"')


class SettingsCzechTest(SettingsPagesTestBase):
    def test_czech_labels(self):
        response = self.client.get('/cs/settings/transcription/', HTTP_ACCEPT_LANGUAGE='cs')
        for text in ('Soukromí a data', 'API klíče', 'Šablony shrnutí', 'Pro vývojáře', 'Sekce:',
                     'Používá se:'):
            self.assertContains(response, text)

"""Processing step messages are shown in the user's language.

Czech expected values are written with unicode escapes to keep the file ASCII.
"""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import translation

from core.models import MediaFile, Transcription
from core.steps import STEP_PATTERNS, match_step, translate_step

# Calls that write a step message: Transcription.update_step() in the tasks
# and the status callback of the Google Cloud helper.
_CALL = re.compile(r'\b(?:update_step|update_status)\(\s*(f?)(["\'])(.+?)\2\s*\)', re.S)
_ASSIGNMENT = re.compile(r'current_step\s*=\s*(f?)(["\'])(.+?)\2')


def _written_messages():
    """Step messages found in the source, f-string fields replaced by 7."""
    messages = set()
    for name in ('core/tasks.py', 'core/cloud_utils.py', 'core/models.py'):
        source = (Path(settings.BASE_DIR) / name).read_text(encoding='utf-8')
        for regex in (_CALL, _ASSIGNMENT):
            for is_fstring, _quote, text in regex.findall(source):
                if is_fstring:
                    text = re.sub(r'\{[^{}]+\}', '7', text)
                if text:
                    messages.add(text)
    return messages


class StepPatternTests(SimpleTestCase):
    def test_every_written_message_has_a_pattern(self):
        messages = _written_messages()
        self.assertGreater(len(messages), 15)
        missing = sorted(m for m in messages if match_step(m) is None)
        self.assertEqual(missing, [], 'add these messages to core/steps.py')

    def test_every_pattern_has_a_czech_translation(self):
        catalogue = (Path(settings.BASE_DIR) / 'locale/cs/LC_MESSAGES/django.po').read_text(encoding='utf-8')
        for _pattern, template in STEP_PATTERNS:
            with translation.override('cs'):
                self.assertNotEqual(translation.gettext(template), template, template)
            self.assertIn(f'msgid "{template}"', catalogue)

    def test_plain_message(self):
        with translation.override('cs'):
            self.assertEqual(translate_step('Transcribing locally...'), 'P\u0159episuji lok\u00e1ln\u011b...')
        with translation.override('en'):
            self.assertEqual(translate_step('Transcribing locally...'), 'Transcribing locally...')

    def test_parameters_are_kept(self):
        with translation.override('cs'):
            self.assertEqual(translate_step('Transcribing chunk 2/4...'), 'P\u0159episuji \u010d\u00e1st 2/4...')
            self.assertEqual(translate_step('Transcribing chunk 2/4 (Qwen3)...'), 'P\u0159episuji \u010d\u00e1st 2/4 (Qwen3)...')
            self.assertEqual(translate_step('Processing with WhisperX...'), 'Zpracov\u00e1v\u00e1m pomoc\u00ed WhisperX...')
            self.assertEqual(
                translate_step('Chunk 3 failed, retry 2/3 in 30s...'),
                '\u010c\u00e1st 3 selhala, pokus 2/3 za 30 s...',
            )
            self.assertEqual(
                translate_step('Google Cloud: Transcribing with Chirp 3... (12 min)'),
                'Google Cloud: p\u0159episuji pomoc\u00ed Chirp 3... (12 min)',
            )
        with translation.override('en'):
            self.assertEqual(translate_step('Chunk 3 failed, retry 2/3 in 30s...'), 'Chunk 3 failed, retry 2/3 in 30s...')

    def test_unknown_and_empty_messages_pass_through(self):
        with translation.override('cs'):
            self.assertEqual(translate_step('Something new 100%...'), 'Something new 100%...')
            self.assertEqual(translate_step(''), '')
            self.assertEqual(translate_step(None), '')


class StepDisplayTests(TestCase):
    def setUp(self):
        self.addCleanup(translation.activate, settings.LANGUAGE_CODE)
        self.user = get_user_model().objects.create_user('steps', password='x')
        media = MediaFile.objects.create(
            owner=self.user, original_filename='a.mp3', file='uploads/a.mp3',
            mime_type='audio/mpeg', file_size=1024,
        )
        self.transcription = Transcription.objects.create(
            owner=self.user, media_file=media, status='processing', current_step='Transcribing chunk 2/4...',
        )
        self.client.force_login(self.user)

    def test_model_property_follows_active_language(self):
        with translation.override('cs'):
            self.assertEqual(self.transcription.current_step_display, 'P\u0159episuji \u010d\u00e1st 2/4...')
        self.assertEqual(self.transcription.current_step, 'Transcribing chunk 2/4...')

    def test_detail_page_shows_czech_step(self):
        with translation.override('cs'):
            url = reverse('core:transcription_detail', args=[self.transcription.pk])
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE='cs')
        self.assertContains(response, 'P\u0159episuji \u010d\u00e1st 2/4...')
        self.assertNotContains(response, 'Transcribing chunk 2/4...')

    def test_dashboard_shows_czech_step(self):
        with translation.override('cs'):
            url = reverse('core:dashboard')
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE='cs')
        self.assertContains(response, 'P\u0159episuji \u010d\u00e1st 2/4...')


class InterfaceLanguageTests(TestCase):
    """Strings that used to be untranslated or in the wrong language."""

    def setUp(self):
        self.addCleanup(translation.activate, settings.LANGUAGE_CODE)
        self.user = get_user_model().objects.create_user('labels', password='x')
        self.client.force_login(self.user)

    def _get(self, name, language, args=None):
        with translation.override(language):
            url = reverse(name, args=args)
        return self.client.get(url, HTTP_ACCEPT_LANGUAGE=language)

    def test_english_settings_page_has_english_secure_mode_labels(self):
        response = self._get('core:settings_privacy', 'en')
        self.assertContains(response, 'Secure Mode (transcription + summarization)')
        self.assertContains(response, 'Cloud transcription will be disabled.')
        self.assertContains(response, 'Secure Mode summarization')
        html = response.content.decode()
        for czech_word in ('p\u0159epis', 'sumarizace', 'Zak\u00e1\u017ee', 'zak\u00e1z\u00e1n'):
            self.assertNotIn(czech_word, html)

    def test_czech_settings_page_keeps_czech_secure_mode_labels(self):
        response = self._get('core:settings_privacy', 'cs')
        self.assertContains(response, 'Bezpe\u010dn\u00fd re\u017eim (p\u0159epis + sumarizace)')
        self.assertContains(response, 'Cloud p\u0159epis bude zak\u00e1z\u00e1n.')
        self.assertNotContains(response, 'Cloud transcription will be disabled.')
        self.assertNotContains(response, 'Disables all cloud options.')

    def test_speed_label_is_translated(self):
        media = MediaFile.objects.create(
            owner=self.user, original_filename='a.mp3', file='uploads/a.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=800,
        )
        transcription = Transcription.objects.create(
            owner=self.user, media_file=media, status='completed', text='x',
            processing_duration_seconds=100,
        )
        czech = self._get('core:transcription_detail', 'cs', [transcription.pk])
        self.assertContains(czech, 'x rychleji')
        self.assertNotContains(czech, 'x speed')
        english = self._get('core:transcription_detail', 'en', [transcription.pk])
        self.assertContains(english, 'x speed')

    def test_navigation_link_to_the_manual_is_translated(self):
        response = self._get('core:dashboard', 'cs')
        self.assertContains(response, 'P\u0159\u00edru\u010dka')

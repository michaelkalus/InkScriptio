"""Configurable transcription languages (Site Settings) and model capabilities."""
from unittest.mock import patch

from django.contrib.auth.models import User
from django.template import Context, Template
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from core import languages
from core.forms import UploadForm
from core.models import SiteSettings, Transcription


def _enable(*codes):
    site = SiteSettings.get()
    site.enabled_transcription_languages = list(codes)
    site.save()
    return site


class LanguageRegistryTest(TestCase):
    def test_every_language_has_a_label_and_english_name(self):
        self.assertEqual(set(languages.LANGUAGE_LABELS), set(languages.LANGUAGE_NAMES_EN))
        self.assertGreaterEqual(len(languages.ALL_CODES), 100)

    def test_capability_sets_only_use_known_codes(self):
        for model, codes in languages.MODEL_LANGUAGES.items():
            self.assertTrue(set(codes) <= set(languages.ALL_CODES), model)

    def test_default_is_czech_and_english(self):
        self.assertEqual(sorted(languages.enabled_codes()), ['cs', 'en'])

    def test_empty_list_means_every_language(self):
        site = _enable()
        self.assertEqual(len(languages.enabled_codes(site)), len(languages.ALL_CODES))

    def test_unknown_codes_are_ignored(self):
        site = _enable('de', 'xx-nonsense')
        self.assertEqual(languages.enabled_codes(site), ['de'])

    def test_model_capabilities(self):
        self.assertTrue(languages.model_supports('whisperx-large-v3', 'ja'))
        self.assertTrue(languages.model_supports('nvidia-parakeet', 'sk'))
        self.assertFalse(languages.model_supports('nvidia-parakeet', 'ja'))
        self.assertFalse(languages.model_supports('nvidia-canary-1b-v2', 'zh'))
        self.assertTrue(languages.model_supports('qwen3-asr-1.7b', 'ja'))
        self.assertFalse(languages.model_supports('qwen3-asr-1.7b', 'sk'))
        # Providers whose list is not tracked are not restricted here
        self.assertTrue(languages.model_supports('deepgram-nova3', 'ja'))

    def test_provider_specific_names(self):
        self.assertEqual(languages.qwen_language('cs'), 'Czech')
        self.assertEqual(languages.qwen_language('tl'), 'Filipino')
        self.assertIsNone(languages.qwen_language('sk'))
        self.assertEqual(languages.google_locale('cs'), 'cs-CZ')
        self.assertEqual(languages.google_locale('da'), 'da-DK')
        self.assertEqual(languages.google_locale('zh'), 'cmn-Hans-CN')
        self.assertIsNone(languages.google_locale('la'))

    def test_default_code_prefers_interface_language(self):
        site = _enable('cs', 'en', 'de')
        self.assertEqual(languages.default_code(site, 'en'), 'en')
        self.assertEqual(languages.default_code(site, 'fr'), 'cs')
        # Neither preferred nor Czech: first of the list (ordered by English name)
        site = _enable('de', 'fr')
        self.assertEqual(languages.default_code(site, 'en'), 'fr')


class UploadFormLanguageTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('lang', 'lang@example.com', 'pw-lang-1')

    def _form(self, language, model='whisperx-large-v3'):
        return UploadForm({
            'url': 'https://recordings.example.com/a.mp3',
            'language': language,
            'processing_strategy': 'local_secure',
            'whisper_model': model,
        }, user=self.user)

    def test_only_enabled_languages_are_offered(self):
        codes = [c for c, _ in UploadForm(user=self.user).fields['language'].choices]
        self.assertEqual(sorted(codes), ['cs', 'en'])

    def test_language_outside_the_list_is_rejected(self):
        form = self._form('de')
        self.assertFalse(form.is_valid())
        self.assertIn('language', form.errors)

    def test_enabled_language_is_accepted(self):
        _enable('cs', 'en', 'de', 'ja')
        self.assertTrue(self._form('de').is_valid())
        self.assertTrue(self._form('ja').is_valid())

    def test_model_that_cannot_transcribe_the_language_is_rejected(self):
        _enable('cs', 'ja')
        form = self._form('ja', model='nvidia-parakeet')
        self.assertFalse(form.is_valid())
        self.assertIn('language', form.errors)
        self.assertTrue(self._form('cs', model='nvidia-parakeet').is_valid())

    def test_initial_language_follows_interface_language(self):
        with translation.override('en'):
            self.assertEqual(UploadForm(user=self.user).fields['language'].initial, 'en')
        with translation.override('cs'):
            self.assertEqual(UploadForm(user=self.user).fields['language'].initial, 'cs')


class LanguageViewsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('lv', 'lv@example.com', 'pw-lv-1')
        self.client.login(username='lv', password='pw-lv-1')

    def test_upload_page_lists_enabled_languages(self):
        _enable('cs', 'en', 'de')
        html = self.client.get(reverse('core:upload')).content.decode()
        self.assertIn('<option value="de"', html)
        self.assertNotIn('<option value="ja"', html)

    def test_record_page_lists_enabled_languages(self):
        _enable('cs', 'sk')
        site = SiteSettings.get()
        site.live_streaming_enabled = True
        site.save()
        html = self.client.get(reverse('core:record')).content.decode()
        self.assertIn('<option value="sk"', html)
        self.assertNotIn('<option value="en"', html)

    def test_upload_with_disabled_language_creates_nothing(self):
        with patch('core.views.MediaFile.objects.create') as create:
            self.client.post(reverse('core:upload'), {
                'url': 'https://recordings.example.com/a.mp3',
                'language': 'ja',
                'processing_strategy': 'local_secure',
                'whisper_model': 'whisperx-large-v3',
            })
        create.assert_not_called()

    def test_template_tags(self):
        _enable('cs', 'en', 'de')
        tpl = Template(
            '{% load transcription_tags %}{% transcription_languages_enabled as l %}'
            '{% transcription_language_default as d %}{% for c, n in l %}{{ c }},{% endfor %}|{{ d }}'
        )
        with translation.override('en'):
            out = tpl.render(Context())
        codes, default = out.split('|')
        self.assertEqual(sorted(c for c in codes.split(',') if c), ['cs', 'de', 'en'])
        self.assertEqual(default, 'en')


class WhisperxAlignFallbackTest(TestCase):
    def test_missing_alignment_model_keeps_segment_timestamps(self):
        from core.tasks import _whisperx_align

        class FakeWhisperx:
            @staticmethod
            def load_align_model(language_code, device):
                raise ValueError(f'No default align-model for language: {language_code}')

        result = {'segments': [{'start': 0.0, 'end': 1.0, 'text': 'x'}]}
        self.assertIs(_whisperx_align(FakeWhisperx, result, None, 'la', 'cpu'), result)

    def test_alignment_is_used_when_available(self):
        from core.tasks import _whisperx_align

        class FakeWhisperx:
            @staticmethod
            def load_align_model(language_code, device):
                return object(), {'language': language_code}

            @staticmethod
            def align(segments, model, metadata, audio, device, return_char_alignments=False):
                return {'segments': segments, 'aligned': True}

        out = _whisperx_align(FakeWhisperx, {'segments': []}, None, 'cs', 'cpu')
        self.assertTrue(out['aligned'])


class LanguageFieldTest(TestCase):
    def test_transcription_accepts_any_known_language(self):
        field = Transcription._meta.get_field('language')
        self.assertEqual(field.clean('ja', None), 'ja')
        self.assertEqual(Transcription(language='ja').get_language_display(), 'Japanese')


class QwenTokenBudgetTest(TestCase):
    def test_budget_follows_audio_length(self):
        from core.tasks import _qwen_max_new_tokens, QWEN_MAX_NEW_TOKENS, QWEN_MIN_NEW_TOKENS

        self.assertEqual(_qwen_max_new_tokens(5), QWEN_MIN_NEW_TOKENS)
        self.assertEqual(_qwen_max_new_tokens(120), 1440)
        # The library default of 512 cut a 10-minute chunk after about a minute
        self.assertGreater(_qwen_max_new_tokens(600), 5000)
        self.assertEqual(_qwen_max_new_tokens(1200), QWEN_MAX_NEW_TOKENS)

    def test_unknown_length_uses_the_hard_limit(self):
        from core.tasks import _qwen_max_new_tokens, QWEN_MAX_NEW_TOKENS

        self.assertEqual(_qwen_max_new_tokens(0), QWEN_MAX_NEW_TOKENS)
        self.assertEqual(_qwen_max_new_tokens(None), QWEN_MAX_NEW_TOKENS)


class SplitAudioTest(TestCase):
    def _split(self, duration, chunk_minutes=10, overlap=5):
        from core import utils

        with patch('core.utils.get_audio_duration', return_value=duration), \
                patch('core.utils.subprocess.run'):
            return [(s, e) for _, s, e in utils.split_audio('a.wav', chunk_minutes, overlap, '/tmp')]

    def test_exact_multiple_has_no_empty_last_chunk(self):
        self.assertEqual(self._split(1200), [(0, 605), (600, 1200)])

    def test_tail_inside_the_overlap_is_not_a_chunk_of_its_own(self):
        self.assertEqual(self._split(1203.5), [(0, 605), (600, 1203.5)])

    def test_tail_longer_than_the_overlap_is_kept(self):
        self.assertEqual(self._split(1230), [(0, 605), (600, 1205), (1200, 1230)])

    def test_short_audio_is_one_chunk(self):
        self.assertEqual(self._split(90), [(0, 90)])

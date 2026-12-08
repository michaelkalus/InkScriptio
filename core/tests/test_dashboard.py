"""Dashboard: quick upload defaults, recent list, in-progress polling, relative dates."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from core.forms import UploadForm
from core.models import AIToolResult, SiteSettings, Transcription
from core.templatetags.transcription_tags import relative_day
from core.upload_defaults import resolve_quick_upload_defaults

PARAKEET = Transcription.WhisperModel.PARAKEET


class QuickUploadDefaultsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('dash', 'dash@example.com', 'pw')
        self.profile = self.user.profile
        self.profile.default_model = PARAKEET
        self.profile.default_strategy = Transcription.Strategy.LOCAL
        self.profile.save()
        self.client.login(username='dash', password='pw')

    def test_local_defaults_offer_quick_upload_form(self):
        result = resolve_quick_upload_defaults(self.user)
        self.assertTrue(result['ok'])
        response = self.client.get(reverse('core:dashboard'))
        self.assertContains(response, 'data-quick-upload')
        self.assertContains(response, f'name="whisper_model" value="{PARAKEET}"')
        self.assertContains(response, 'name="processing_strategy" value="local_secure"')

    def test_cloud_default_goes_to_full_form(self):
        self.profile.default_strategy = Transcription.Strategy.CLOUD
        self.profile.save()
        result = resolve_quick_upload_defaults(self.user)
        self.assertFalse(result['ok'])
        self.assertEqual(result['reason'], 'cloud')
        response = self.client.get(reverse('core:dashboard'))
        self.assertNotContains(response, 'data-quick-upload')
        self.assertContains(response, reverse('core:upload'))

    def test_secure_mode_forces_local_even_with_cloud_preference(self):
        self.profile.default_strategy = Transcription.Strategy.CLOUD
        self.profile.secure_mode_transcription_user = True
        self.profile.save()
        result = resolve_quick_upload_defaults(self.user)
        self.assertTrue(result['ok'])
        self.assertEqual(result['strategy'], Transcription.Strategy.LOCAL)

    def test_model_disabled_by_admin_is_not_submitted(self):
        site = SiteSettings.get()
        site.enabled_local_models = ['large-v3']
        site.save()
        result = resolve_quick_upload_defaults(self.user)
        self.assertFalse(result['ok'])
        self.assertEqual(result['reason'], 'model_not_allowed')

    def test_unsupported_language_is_not_submitted(self):
        with mock.patch('core.upload_defaults.transcription_languages.model_supports', return_value=False):
            result = resolve_quick_upload_defaults(self.user)
        self.assertFalse(result['ok'])
        self.assertEqual(result['reason'], 'language_unsupported')

    def test_delete_after_transcription_is_carried_and_shown(self):
        self.profile.delete_file_after_transcription = True
        self.profile.save()
        response = self.client.get(reverse('core:dashboard'))
        self.assertContains(response, 'name="delete_after_transcription" value="on"')

    def test_submitted_fields_pass_the_upload_form(self):
        result = resolve_quick_upload_defaults(self.user)
        data = {
            'language': result['language'],
            'processing_strategy': result['strategy'],
            'whisper_model': result['model'],
        }
        upload = SimpleUploadedFile('a.mp3', b'ID3' + b'\x00' * 64, content_type='audio/mpeg')
        form = UploadForm(data, {'file': upload}, user=self.user)
        self.assertTrue(form.is_valid(), form.errors)


class DashboardListTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('list', 'list@example.com', 'pw')
        self.client.login(username='list', password='pw')

    def _transcription(self, **kwargs):
        defaults = dict(owner=self.user, status='completed', completed_at=timezone.now(),
                        whisper_model=PARAKEET, segments=[])
        defaults.update(kwargs)
        return Transcription.objects.create(**defaults)

    def test_speaker_count_and_summary_badge(self):
        t = self._transcription(segments=[
            {'start': 0, 'end': 1, 'text': 'a', 'speaker': 'Jana'},
            {'start': 1, 'end': 2, 'text': 'b', 'speaker': 'Tomas'},
            {'start': 2, 'end': 3, 'text': 'c', 'speaker': 'Jana'},
        ])
        AIToolResult.objects.create(transcription=t, tool_type='summary', result={'status': 'completed', 'text': 'x'})
        response = self.client.get(reverse('core:dashboard'))
        row = response.context['recent'][0]
        self.assertEqual(row.speaker_count, 2)
        self.assertTrue(row.has_summary)

    def test_unfinished_summary_or_flashcards_do_not_count(self):
        t = self._transcription()
        AIToolResult.objects.create(transcription=t, tool_type='summary', result={'status': 'queued'})
        AIToolResult.objects.create(transcription=t, tool_type='flashcards', result={'status': 'completed'})
        response = self.client.get(reverse('core:dashboard'))
        self.assertFalse(response.context['recent'][0].has_summary)

    def test_empty_dashboard(self):
        response = self.client.get(reverse('core:dashboard'))
        self.assertContains(response, 'No transcriptions yet')
        self.assertNotContains(response, 'id="processing-heading"')


class DashboardProcessingPollTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('poll', 'poll@example.com', 'pw')
        self.client.login(username='poll', password='pw')

    def test_initial_render_includes_active_summaries(self):
        t = Transcription.objects.create(owner=self.user, status='completed', whisper_model=PARAKEET)
        AIToolResult.objects.create(transcription=t, tool_type='summary', llm_provider='ollama',
                                    result={'status': 'processing'})
        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(len(response.context['active_summaries']), 1)
        self.assertContains(response, 'id="processing-heading"')

    def test_poll_keeps_polling_while_work_remains(self):
        Transcription.objects.create(owner=self.user, status='processing', whisper_model=PARAKEET)
        response = self.client.get(reverse('core:dashboard_processing') + '?had=1')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'hx-trigger="every 3s"')

    def test_poll_refreshes_page_once_when_drained(self):
        response = self.client.get(reverse('core:dashboard_processing') + '?had=1')
        self.assertEqual(response['HX-Refresh'], 'true')

    def test_chunked_progress_is_measured(self):
        Transcription.objects.create(owner=self.user, status='processing', whisper_model=PARAKEET,
                                     is_chunked=True, total_chunks=4, completed_chunks=1)
        response = self.client.get(reverse('core:dashboard_processing'))
        self.assertContains(response, 'width: 25%')


class RelativeDayTest(TestCase):
    def test_today_yesterday_and_older(self):
        now = timezone.now()
        with translation.override('cs'):
            self.assertTrue(relative_day(now).startswith('dnes '))
            self.assertTrue(relative_day(now - timedelta(days=1)).startswith('včera '))
        with translation.override('en'):
            self.assertTrue(relative_day(now).startswith('today '))
            older = now - timedelta(days=3)
            self.assertNotIn(':', relative_day(older))

    def test_empty(self):
        self.assertEqual(relative_day(None), '')

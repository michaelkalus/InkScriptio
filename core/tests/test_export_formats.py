"""Export formats: admin-configurable list, SRT/VTT in the UI, AI Act switch
"metadata formats only" for the web export and the API."""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.models import ApiKey
from core.admin import SiteSettingsAdminForm
from core.models import AIToolResult, MediaFile, SiteSettings, Transcription

SEGMENTS = [
    {'start': 0.0, 'end': 2.5, 'speaker': 'SPEAKER_00', 'text': 'Dobry den.'},
    {'start': 2.5, 'end': 4.0, 'text': 'Ano.'},
]


def _settings(**fields):
    s = SiteSettings.get()
    for name, value in fields.items():
        setattr(s, name, value)
    s.save()
    return s


class ExportFormatsHelperTest(TestCase):
    def test_empty_means_all(self):
        s = SiteSettings.get()
        self.assertEqual(s.get_export_formats(), ['txt', 'pdf', 'docx', 'srt', 'vtt'])
        self.assertEqual(s.get_summary_export_formats(), ['txt', 'pdf', 'docx'])

    def test_subset_in_canonical_order(self):
        s = SiteSettings.get()
        s.enabled_export_formats = ['vtt', 'pdf', 'unknown']
        self.assertEqual(s.get_export_formats(), ['pdf', 'vtt'])
        self.assertEqual(s.get_summary_export_formats(), ['pdf'])

    def test_metadata_only_drops_txt_and_srt(self):
        s = SiteSettings.get()
        s.ai_disclosure_metadata_formats_only = True
        self.assertEqual(s.get_export_formats(), ['pdf', 'docx', 'vtt'])
        self.assertEqual(s.get_summary_export_formats(), ['pdf', 'docx'])
        s.enabled_export_formats = ['txt', 'pdf']
        self.assertEqual(s.get_export_formats(), ['pdf'])

    def test_api_format_allowed(self):
        s = SiteSettings.get()
        self.assertTrue(all(s.is_api_format_allowed(f) for f in ('text', 'segments', 'txt', 'srt', 'vtt')))
        s.ai_disclosure_metadata_formats_only = True
        self.assertFalse(s.is_api_format_allowed('txt'))
        self.assertFalse(s.is_api_format_allowed('srt'))
        self.assertTrue(all(s.is_api_format_allowed(f) for f in ('text', 'segments', 'vtt')))


class ExportFormatsViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('exp', 'exp@example.com', 'pw')
        self.client.login(username='exp', password='pw')
        media = MediaFile.objects.create(
            owner=self.user, original_filename='meeting.wav', file_size=1000,
            duration_seconds=4)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=media,
            status=Transcription.Status.COMPLETED, language='cs',
            text='Dobry den. Ano.', segments=SEGMENTS)
        self.summary = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'completed', 'text': 'Shrnuti.'})

    def _export(self, fmt):
        return self.client.get(reverse(
            'core:export_transcription', kwargs={'pk': self.t.id, 'format': fmt}))

    def _export_summary(self, fmt):
        return self.client.get(reverse(
            'core:export_summary',
            kwargs={'pk': self.t.id, 'summary_id': self.summary.id, 'format': fmt}))

    def _export_url(self, fmt):
        return reverse('core:export_transcription', kwargs={'pk': self.t.id, 'format': fmt})

    def _detail(self):
        resp = self.client.get(reverse('core:transcription_detail', kwargs={'pk': self.t.id}))
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()

    def test_srt_export(self):
        resp = self._export('srt')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('application/x-subrip', resp['Content-Type'])
        self.assertIn('filename="meeting.wav.srt"', resp['Content-Disposition'])
        body = resp.content.decode()
        self.assertIn('00:00:00,000 --> 00:00:02,500', body)
        self.assertIn('SPEAKER_00: Dobry den.', body)

    def test_vtt_export_carries_notice(self):
        _settings(ai_disclosure_transcription_enabled=True)
        resp = self._export('vtt')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('text/vtt', resp['Content-Type'])
        self.assertIn('filename="meeting.wav.vtt"', resp['Content-Disposition'])
        body = resp.content.decode()
        self.assertTrue(body.startswith('WEBVTT'))
        self.assertIn('NOTE ', body)

    def test_all_formats_allowed_by_default(self):
        for fmt in ('txt', 'pdf', 'docx', 'srt', 'vtt'):
            self.assertEqual(self._export(fmt).status_code, 200, fmt)
        for fmt in ('txt', 'pdf', 'docx'):
            self.assertEqual(self._export_summary(fmt).status_code, 200, fmt)

    def test_disabled_format_is_refused(self):
        _settings(enabled_export_formats=['pdf', 'docx', 'srt', 'vtt'])
        self.assertEqual(self._export('txt').status_code, 404)
        self.assertEqual(self._export_summary('txt').status_code, 404)
        self.assertEqual(self._export('srt').status_code, 200)

    def test_metadata_only_refuses_txt_and_srt(self):
        _settings(ai_disclosure_metadata_formats_only=True)
        self.assertEqual(self._export('txt').status_code, 404)
        self.assertEqual(self._export('srt').status_code, 404)
        self.assertEqual(self._export_summary('txt').status_code, 404)
        self.assertEqual(self._export('vtt').status_code, 200)
        self.assertEqual(self._export_summary('pdf').status_code, 200)

    def test_subtitles_never_for_summary(self):
        self.assertEqual(self._export_summary('srt').status_code, 404)
        self.assertEqual(self._export_summary('vtt').status_code, 404)

    def test_unknown_format_404(self):
        self.assertEqual(self._export('exe').status_code, 404)

    def test_detail_menu_lists_only_allowed(self):
        _settings(enabled_export_formats=['txt', 'pdf', 'srt'], ai_disclosure_metadata_formats_only=True)
        html = self._detail()
        self.assertIn(self._export_url('pdf'), html)
        for fmt in ('txt', 'docx', 'srt', 'vtt'):
            self.assertNotIn(self._export_url(fmt), html)

    def test_detail_hides_summary_export_without_document_formats(self):
        _settings(enabled_export_formats=['srt', 'vtt'])
        self.assertNotIn(f'/summaries/{self.summary.id}/export/', self._detail())

    def test_detail_hides_export_menu_when_nothing_allowed(self):
        _settings(enabled_export_formats=['txt', 'srt'], ai_disclosure_metadata_formats_only=True)
        html = self._detail()
        self.assertNotIn('/export/', html)


class ApiV1AiDisclosureTest(TestCase):
    base = '/api/v1/jobs'

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('dev', 'dev@example.com', 'pw')
        SiteSettings.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        key, token = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
        media = MediaFile.objects.create(
            owner=self.user, original_filename='meeting.wav', file_size=1000,
            duration_seconds=4)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=media,
            status=Transcription.Status.COMPLETED, language='cs',
            text='Dobry den. Ano.', segments=SEGMENTS, created_by_api_key=key)

    def _get(self, fmt=None):
        url = f'{self.base}/{self.t.id}' + (f'?format={fmt}' if fmt else '')
        return self.client.get(url, **self.auth)

    def test_metadata_only_refuses_txt_and_srt(self):
        _settings(ai_disclosure_metadata_formats_only=True)
        for fmt in ('txt', 'srt'):
            resp = self._get(fmt)
            self.assertEqual(resp.status_code, 400, fmt)
            data = resp.json()
            self.assertEqual(data['error'], 'format disabled')
            self.assertEqual(data['supported'], ['text', 'segments', 'vtt'])
        for fmt in (None, 'text', 'segments', 'vtt'):
            self.assertEqual(self._get(fmt).status_code, 200, fmt)

    def test_formats_allowed_without_switch(self):
        for fmt in ('txt', 'srt'):
            self.assertEqual(self._get(fmt).status_code, 200, fmt)

    def test_no_disclosure_key_when_notice_off(self):
        self.assertNotIn('ai_disclosure', self._get().json())

    def test_disclosure_key_for_transcript_and_summary(self):
        _settings(ai_disclosure_transcription_enabled=True,
                  ai_disclosure_transcription_text='Prepis vytvorila AI',
                  ai_disclosure_summary_enabled=True,
                  ai_disclosure_summary_text='Shrnuti vytvorila AI')
        self.assertEqual(self._get().json()['ai_disclosure'],
                         {'transcript': 'Prepis vytvorila AI'})
        AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'completed', 'text': 'Shrnuti.'})
        self.assertEqual(self._get('segments').json()['ai_disclosure'],
                         {'transcript': 'Prepis vytvorila AI', 'summary': 'Shrnuti vytvorila AI'})


class ExportFormatsAdminFormTest(TestCase):
    def test_field_is_closed_checkbox_list(self):
        form = SiteSettingsAdminForm(instance=SiteSettings.get())
        field = form.fields['enabled_export_formats']
        self.assertEqual([k for k, _ in field.choices], ['txt', 'pdf', 'docx', 'srt', 'vtt'])
        self.assertFalse(field.required)
        self.assertFalse(field.valid_value('exe'))
        self.assertIn('ai_disclosure_metadata_formats_only', form.fields)

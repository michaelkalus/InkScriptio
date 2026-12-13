"""Device API status endpoints: optional ?format= output (text/segments/txt/srt/vtt)."""
import re
import uuid

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from accounts.models import ApiKey
from core.export_utils import generate_transcription_txt
from core.models import MediaFile, SiteSettings, Transcription

SEGMENTS = [
    {'start': 22.0, 'end': 24.1, 'speaker': 'SPEAKER_00', 'text': ' Konec.'},
    {'start': 52.0, 'end': 55.3, 'text': 'Dobry den, slysime se?'},
    {'start': 52.0, 'speaker': '', 'text': 'Ano.'},
]
TEXT = 'Konec. Dobry den, slysime se? Ano.'
CONSUMER_HEADER = re.compile(r'^\[\d{2}:\d{2}:\d{2}\]( SPEAKER_\d+:)?$')


class ApiV1JobsFormatTest(TestCase):
    base = '/api/v1/jobs'
    ephemeral = False

    def setUp(self):
        cache.clear()
        SiteSettings.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        self.user = User.objects.create_user('fmt', 'fmt@example.com', 'pw')
        self.key, self.pt = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.pt}'}
        media = MediaFile.objects.create(
            owner=self.user, original_filename='meeting.wav', file_size=1000,
            duration_seconds=2903)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=media,
            status=Transcription.Status.COMPLETED, language='cs',
            text=TEXT, segments=SEGMENTS,
            is_ephemeral=self.ephemeral, created_by_api_key=self.key)

    def _get(self, job_id, fmt=None):
        url = f'{self.base}/{job_id}'
        if fmt is not None:
            url += f'?format={fmt}'
        return self.client.get(url, **self.auth)

    def test_default_is_unchanged(self):
        """Regression: without ?format= the payload is exactly the old one."""
        self.assertEqual(self._get(self.t.id).json(),
                         {'status': 'done', 'transcript': TEXT})

    def test_format_text_equals_default(self):
        self.assertEqual(self._get(self.t.id, 'text').json(),
                         self._get(self.t.id).json())

    def test_format_segments(self):
        data = self._get(self.t.id, 'segments').json()
        self.assertEqual(data['status'], 'done')
        self.assertEqual(data['transcript'], TEXT)
        self.assertEqual(data['language'], 'cs')
        self.assertEqual(data['duration_s'], 2903.0)
        self.assertTrue(data['diarization'])
        self.assertEqual(data['segments'], [
            {'start': 22.0, 'end': 24.1, 'speaker': 'SPEAKER_00', 'text': 'Konec.'},
            {'start': 52.0, 'end': 55.3, 'speaker': None,
             'text': 'Dobry den, slysime se?'},
            {'start': 52.0, 'end': None, 'speaker': None, 'text': 'Ano.'},
        ])
        joined = ' '.join(s['text'] for s in data['segments'])
        self.assertEqual(' '.join(joined.split()), ' '.join(TEXT.split()))

    def test_format_segments_without_diarization(self):
        self.t.segments = [{'start': 0.0, 'end': 1.0, 'text': 'x'}]
        self.t.save(update_fields=['segments'])
        data = self._get(self.t.id, 'segments').json()
        self.assertFalse(data['diarization'])
        self.assertEqual(data['segments'][0]['speaker'], None)

    def test_format_segments_plain_text_only_record(self):
        """Older records with text but no segments: empty list, not an error."""
        self.t.segments = []
        self.t.save(update_fields=['segments'])
        r = self._get(self.t.id, 'segments')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data['segments'], [])
        self.assertFalse(data['diarization'])
        self.assertEqual(data['transcript'], TEXT)

    def test_format_txt_matches_ui_export(self):
        r = self._get(self.t.id, 'txt')
        data = r.json()
        # Same generator + same request host as the UI export view.
        expected = generate_transcription_txt(self.t, request=r.wsgi_request)
        self.assertEqual(data['transcript'].encode('utf-8'), expected.encode('utf-8'))
        headers = [ln for ln in data['transcript'].split('\n') if ln.startswith('[')]
        self.assertEqual(headers, ['[00:00:22] SPEAKER_00:', '[00:00:52]', '[00:00:52]'])
        for ln in headers:
            self.assertRegex(ln, CONSUMER_HEADER)

    def test_format_srt(self):
        body = self._get(self.t.id, 'srt').json()['transcript']
        self.assertTrue(body.startswith(
            '1\n00:00:22,000 --> 00:00:24,100\nSPEAKER_00: Konec.\n\n'
            '2\n00:00:52,000 --> 00:00:55,300\nDobry den, slysime se?\n\n'))
        # Missing end falls back to a positive-length cue.
        self.assertIn('3\n00:00:52,000 --> 00:00:54,000\nAno.\n', body)

    def test_format_vtt(self):
        body = self._get(self.t.id, 'vtt').json()['transcript']
        self.assertTrue(body.startswith('WEBVTT\n\n'))
        self.assertIn('00:00:22.000 --> 00:00:24.100\n<v SPEAKER_00>Konec.\n', body)
        self.assertIn('00:00:52.000 --> 00:00:55.300\nDobry den, slysime se?\n', body)

    def test_unknown_format_400(self):
        r = self._get(self.t.id, 'xml')
        self.assertEqual(r.status_code, 400)
        data = r.json()
        self.assertEqual(data['error'], 'unsupported format')
        self.assertEqual(data['supported'], ['text', 'segments', 'txt', 'srt', 'vtt'])

    def test_format_ignored_while_processing(self):
        self.t.status = Transcription.Status.PROCESSING
        self.t.save(update_fields=['status'])
        self.assertEqual(self._get(self.t.id, 'segments').json(),
                         {'status': 'processing'})

    def test_unknown_job_404_with_format(self):
        self.assertEqual(self._get(uuid.uuid4(), 'segments').status_code, 404)


@override_settings(OIDC_RP_CLIENT_ID='')  # no SSO session-refresh redirect
class ApiV1JobsTxtMatchesWebExportTest(ApiV1JobsFormatTest):
    """format=txt vs. the real UI download (/transcriptions/<pk>/export/txt/)."""

    def test_txt_byte_identical_to_web_export(self):
        from django.urls import reverse
        from django.utils import translation
        # secure=True on both: the footer embeds the request scheme + host.
        api_txt = self.client.get(f'{self.base}/{self.t.id}?format=txt',
                                  secure=True, **self.auth).json()['transcript']
        self.client.force_login(self.user)
        with translation.override('en'):
            url = reverse('core:export_transcription', args=[self.t.pk, 'txt'])
        web = self.client.get(url, secure=True)
        self.assertEqual(web.status_code, 200, web.get('Location'))
        self.assertEqual(api_txt.encode('utf-8'), web.content)


class ApiV1JobsNotesFormatTest(ApiV1JobsFormatTest):
    ephemeral = True

    def test_expired_note_404(self):
        from datetime import timedelta
        from django.utils import timezone
        from core.tasks import cleanup_expired_notes
        Transcription.objects.filter(pk=self.t.pk).update(
            created_at=timezone.now() - timedelta(days=30))
        cleanup_expired_notes()
        self.assertEqual(self._get(self.t.id, 'segments').status_code, 404)

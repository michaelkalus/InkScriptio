from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from core.models import MediaFile, Transcription


class TranscriptionStatusViewTest(TestCase):
    """HTMX polling endpoint (core:transcription_status) HX-Refresh behavior.

    Regression: a live recording is 'completed' immediately while speaker
    diarization runs in the background (diarization_pending=True). The status
    endpoint must NOT ask HTMX to reload the whole page while diarization is
    pending, otherwise polling turns into a full-page-reload loop and the
    detail page appears stuck on 'Assigning speakers...'. The page must only
    refresh once the work is truly done.
    """

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user('testuser', 'test@example.com', 'pw')
        self.client.login(username='testuser', password='pw')
        self.media_file = MediaFile.objects.create(
            owner=self.user,
            file='rec.webm',
            original_filename='recording.webm',
            mime_type='audio/webm',
            file_size=1024,
            source='recording',
        )
        self.transcription = Transcription.objects.create(
            owner=self.user,
            media_file=self.media_file,
            is_live=True,
            status='completed',
            segments=[{'text': 'Hello.', 'start': 0.0, 'end': 1.0}],
            text='Hello.',
        )

    def _status_url(self):
        return reverse('core:transcription_status', kwargs={'pk': self.transcription.id})

    def test_no_refresh_while_diarization_pending(self):
        """Completed but diarization still running: must NOT trigger a reload."""
        self.transcription.diarization_pending = True
        self.transcription.save(update_fields=['diarization_pending'])

        response = self.client.get(self._status_url())

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('HX-Refresh', response)

    def test_refresh_when_diarization_done(self):
        """Diarization finished: the next poll refreshes to show final result."""
        self.transcription.diarization_pending = False
        self.transcription.save(update_fields=['diarization_pending'])

        response = self.client.get(self._status_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get('HX-Refresh'), 'true')

    def test_refresh_when_failed(self):
        """Failed transcription refreshes the page to show the error state."""
        self.transcription.status = 'failed'
        self.transcription.diarization_pending = False
        self.transcription.save(update_fields=['status', 'diarization_pending'])

        response = self.client.get(self._status_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get('HX-Refresh'), 'true')

    def test_no_refresh_while_processing(self):
        """Still processing (e.g. 'Analyzing speakers...'): no reload."""
        self.transcription.status = 'processing'
        self.transcription.diarization_pending = False
        self.transcription.save(update_fields=['status', 'diarization_pending'])

        response = self.client.get(self._status_url())

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('HX-Refresh', response)


class TranscriptionDetailPollerTest(TestCase):
    """The detail page must render exactly ONE self-polling status element.

    Regression: the detail template wrapped the status partial in a second
    <div id="transcription-status"> that also polled, producing a duplicate id
    and two nested 'every 2s' pollers. That broke HTMX polling, so the page
    stayed stuck on 'Initializing...' and only revealed completion/failure
    after a manual page reload.
    """

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user('poller', 'poller@example.com', 'pw')
        self.client.login(username='poller', password='pw')
        self.media_file = MediaFile.objects.create(
            owner=self.user,
            file='a.mp3',
            original_filename='a.mp3',
            mime_type='audio/mpeg',
            file_size=1024,
            duration_seconds=5,
        )

    def _make(self, **kwargs):
        return Transcription.objects.create(
            owner=self.user, media_file=self.media_file, **kwargs
        )

    def _detail_html(self, transcription):
        url = reverse('core:transcription_detail', kwargs={'pk': transcription.id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_single_poller_while_processing(self):
        t = self._make(status='processing', current_step='Initializing...')
        html = self._detail_html(t)
        self.assertEqual(html.count('id="transcription-status"'), 1)
        self.assertEqual(html.count('every 2s'), 1)

    def test_no_poller_when_failed(self):
        t = self._make(status='failed', error_message='boom')
        html = self._detail_html(t)
        self.assertEqual(html.count('id="transcription-status"'), 1)
        self.assertEqual(html.count('every 2s'), 0)

    def test_single_poller_while_diarization_pending(self):
        t = self._make(status='completed', diarization_pending=True, text='hi')
        html = self._detail_html(t)
        self.assertEqual(html.count('id="transcription-status"'), 1)
        self.assertEqual(html.count('every 2s'), 1)

"""Status auto-refresh on the transcription list and speaker-aware segment search.

Regression (2026-12): the list never polled, so a transcription stayed
"Pending" / "Processing" there until a manual reload. The detail status
endpoint was rate limited per user only, so several open tabs shared one
budget and the badge stopped moving once it ran out.
"""
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from core.models import MediaFile, Transcription
from core.tests.ratelimit_clock import frozen_ratelimit_clock


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.user = User.objects.create_user('lister', 'l@example.com', 'pw')
        self.client.login(username='lister', password='pw')

    def _make(self, status, segments=None):
        media = MediaFile.objects.create(
            owner=self.user, file='a.mp3', original_filename='a.mp3',
            mime_type='audio/mpeg', file_size=10, duration_seconds=60,
        )
        return Transcription.objects.create(
            owner=self.user, media_file=media, status=status,
            segments=segments or [], text='x' if segments else '',
        )


class TranscriptionListPollingTest(_Base):
    url = reverse('core:transcription_list')

    def test_list_polls_while_a_transcription_is_active(self):
        self._make('completed')
        self._make('processing')
        response = self.client.get(self.url)
        self.assertContains(response, 'id="transcription-list-items"')
        self.assertContains(response, 'hx-trigger="every 3s"')

    def test_list_does_not_poll_when_everything_finished(self):
        self._make('completed')
        self._make('failed')
        response = self.client.get(self.url)
        self.assertContains(response, 'id="transcription-list-items"')
        self.assertNotContains(response, 'hx-trigger="every 3s"')

    def test_poll_request_returns_only_the_rows(self):
        self._make('pending')
        response = self.client.get(
            self.url, HTTP_HX_REQUEST='true', HTTP_HX_TARGET='transcription-list-items',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/partials/transcription_list_items.html')
        self.assertTemplateNotUsed(response, 'core/transcription_list.html')
        self.assertContains(response, 'hx-trigger="every 3s"')

    def test_poll_stops_once_rows_finish(self):
        t = self._make('processing')
        t.status = 'completed'
        t.save(update_fields=['status'])
        response = self.client.get(
            self.url, HTTP_HX_REQUEST='true', HTTP_HX_TARGET='transcription-list-items',
        )
        self.assertNotContains(response, 'hx-trigger')

    def test_other_htmx_requests_still_get_the_full_page(self):
        self._make('pending')
        response = self.client.get(self.url, HTTP_HX_REQUEST='true')
        self.assertTemplateUsed(response, 'core/transcription_list.html')


class StatusPollRateLimitTest(_Base):
    @frozen_ratelimit_clock()
    def test_rate_limit_is_per_transcription(self):
        """Exhausting one transcription's poll budget must not block another."""
        a = self._make('processing')
        b = self._make('processing')
        url_a = reverse('core:transcription_status', kwargs={'pk': a.id})
        url_b = reverse('core:transcription_status', kwargs={'pk': b.id})
        for _ in range(120):
            self.assertEqual(self.client.get(url_a).status_code, 200)
        self.assertNotEqual(self.client.get(url_a).status_code, 200)
        self.assertEqual(self.client.get(url_b).status_code, 200)


class SegmentSpeakerSearchTest(_Base):
    def test_detail_search_covers_speakers(self):
        t = self._make('completed', segments=[
            {'start': 0, 'end': 1, 'text': 'Ahoj', 'speaker': 'SPEAKER_00'},
            {'start': 1, 'end': 2, 'text': 'Dobry den', 'speaker': 'Jan Novak'},
        ])
        response = self.client.get(reverse('core:transcription_detail', kwargs={'pk': t.id}))
        self.assertContains(response, 'id="segment-search"')
        # every segment row carries its speaker for the search script
        self.assertContains(response, 'class="segment-speaker-btn')
        self.assertContains(response, 'data-speaker="SPEAKER_00"')
        self.assertContains(response, 'data-speaker="Jan Novak"')

    def test_search_script_matches_speaker_as_well_as_text(self):
        script = (Path(settings.BASE_DIR) / 'static' / 'js' / 'transcription_detail.js').read_text(encoding='utf-8')
        self.assertIn('seg.querySelector(".segment-speaker-btn")', script)
        self.assertIn('exactSpeaker ? speaker === query', script)

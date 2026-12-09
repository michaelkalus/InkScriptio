"""Transcription detail: segment grouping, states, summaries, and the controls that must not disappear."""
import json
import re

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import AIToolResult, MediaFile, Transcription
from core.views import SPEAKER_PALETTE, _segment_groups, _speaker_styles

PARAKEET = Transcription.WhisperModel.PARAKEET


def seg(start, speaker=None, text='x', **extra):
    data = {'start': start, 'end': start + 1, 'text': text}
    if speaker:
        data['speaker'] = speaker
    data.update(extra)
    return data


class SegmentGroupsTest(TestCase):
    def test_consecutive_segments_of_one_speaker_share_a_group(self):
        segments = [seg(0, 'A'), seg(1, 'A'), seg(2, 'B'), seg(3, 'A')]
        groups = _segment_groups(list(enumerate(segments)), _speaker_styles(segments))
        self.assertEqual([g['speaker'] for g in groups], ['A', 'B', 'A'])
        self.assertEqual([i for i, _ in groups[0]['segments']], [0, 1])

    def test_gap_in_indexes_breaks_the_group(self):
        # ?flagged=1 shows segments 0 and 2 only: both A, but not one group.
        segments = [seg(0, 'A', flagged=True), seg(1, 'A'), seg(2, 'A', flagged=True)]
        display = [(i, s) for i, s in enumerate(segments) if s.get('flagged')]
        groups = _segment_groups(display, _speaker_styles(segments))
        self.assertEqual(len(groups), 2)
        self.assertEqual([i for i, _ in groups[1]['segments']], [2])

    def test_renaming_one_speaker_merges_groups(self):
        segments = [seg(0, 'A'), seg(1, 'B'), seg(2, 'A')]
        before = _segment_groups(list(enumerate(segments)), _speaker_styles(segments))
        segments[1]['speaker'] = 'A'
        after = _segment_groups(list(enumerate(segments)), _speaker_styles(segments))
        self.assertEqual((len(before), len(after)), (3, 1))

    def test_segments_without_speaker_are_grouped_without_heading(self):
        segments = [seg(0), seg(1)]
        groups = _segment_groups(list(enumerate(segments)), _speaker_styles(segments))
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]['speaker'], '')

    def test_speaker_colours_follow_first_appearance_and_cycle(self):
        names = ['S%d' % i for i in range(len(SPEAKER_PALETTE) + 1)]
        styles = _speaker_styles([seg(i, n) for i, n in enumerate(names)])
        self.assertEqual(styles['S0'], SPEAKER_PALETTE[0])
        self.assertEqual(styles['S1'], SPEAKER_PALETTE[1])
        self.assertEqual(styles[names[-1]], SPEAKER_PALETTE[0])


class DetailPageTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('det', 'det@example.com', 'pw')
        self.client.login(username='det', password='pw')
        self.media = MediaFile.objects.create(
            owner=self.user, file='d.mp3', original_filename='d.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60,
        )

    def _t(self, **kwargs):
        defaults = dict(owner=self.user, media_file=self.media, status='completed',
                        completed_at=timezone.now(), whisper_model=PARAKEET,
                        segments=[seg(0, 'Jana', 'Dobry den'), seg(1, 'Jana', 'Vitejte'), seg(2, 'Tomas', 'Diky')],
                        text='Dobry den Vitejte Diky')
        defaults.update(kwargs)
        return Transcription.objects.create(**defaults)

    def _get(self, t, query=''):
        return self.client.get(reverse('core:transcription_detail', args=[t.pk]) + query)

    def test_completed_page_keeps_row_contract_and_controls(self):
        t = self._t()
        r = self._get(t)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for i in range(3):
            self.assertIn('id="segment-row-%d"' % i, html)
        self.assertEqual(html.count('class="segment-group'), 2)
        self.assertIn('data-start="0"', html)
        self.assertIn('segment-speaker-btn', html)
        self.assertIn(reverse('core:transcription_toggle_flag', args=[t.pk]), html)
        self.assertIn(reverse('core:transcription_edit', args=[t.pk]), html)
        for fmt in ('txt', 'pdf', 'docx'):
            self.assertIn(reverse('core:export_transcription', args=[t.pk, fmt]), html)
        self.assertIn(reverse('core:delete_media_file', args=[t.pk]), html)
        self.assertIn(reverse('core:transcription_delete', args=[t.pk]), html)
        self.assertIn('id="tag-form"', html)
        self.assertIn('id="player-speed"', html)
        self.assertIn('id="player-volume"', html)
        self.assertIn('role="tablist"', html)
        self.assertIn('aria-controls="panel-segments"', html)
        self.assertIn('js/transcription_detail.', html)
        # A finished transcription does not poll.
        self.assertNotIn('hx-trigger="every 2s"', html)

    def test_config_blob_has_urls_and_flags(self):
        t = self._t()
        html = self._get(t).content.decode()
        blob = re.search(r'<script id="detail-config" type="application/json">(.*?)</script>', html, re.S).group(1)
        config = json.loads(blob)
        self.assertEqual(config['urls']['save'], reverse('core:transcription_save', args=[t.pk]))
        self.assertEqual(config['urls']['media'], reverse('core:file_stream', args=[self.media.pk]))
        self.assertIsNone(config['processingSummaryId'])
        self.assertFalse(config['hasSiblings'])

    def test_flagged_filter_shows_only_flagged_rows(self):
        t = self._t(segments=[seg(0, 'Jana', flagged=True), seg(1, 'Jana'), seg(2, 'Jana', flagged=True)])
        html = self._get(t, '?flagged=1').content.decode()
        self.assertIn('id="segment-row-0"', html)
        self.assertNotIn('id="segment-row-1"', html)
        self.assertIn('id="segment-row-2"', html)
        self.assertEqual(html.count('class="segment-group'), 2)

    def test_video_uses_video_element(self):
        self.media.mime_type = 'video/mp4'
        self.media.original_filename = 'v.mp4'
        self.media.save()
        html = self._get(self._t()).content.decode()
        self.assertIn('<video id="media-player"', html)
        self.assertIn('id="player-seek"', html)
        self.assertNotIn('wavesurfer.js', html)

    def test_deleted_media_shows_reason(self):
        t = self._t(media_file=None, media_deleted_at=timezone.now(),
                    media_deleted_reason=Transcription.MediaDeletedReason.AFTER_TRANSCRIPTION)
        r = self._get(t)
        self.assertContains(r, 'Media file was deleted')
        self.assertContains(r, 'after transcription, as requested at upload')
        self.assertNotContains(r, 'id="player-bar"')

    def test_siblings_and_failed_chunks(self):
        failed = [{'index': 1, 'start': 600, 'end': 1200, 'error': 'boom'}]
        t = self._t(failed_chunks=failed, whisper_model='whisperx-large-v3')
        self._t(title='Other run')
        r = self._get(t)
        self.assertContains(r, 'Other run')
        self.assertContains(r, reverse('core:retry_failed_chunk', args=[t.pk, 1]))

    def test_failed_chunk_without_single_retry(self):
        # Parakeet has no single-part retry: the gap is shown, the button is not
        t = self._t(failed_chunks=[{'index': 1, 'start': 600, 'end': 1200, 'error': 'boom'}])
        r = self._get(t)
        self.assertContains(r, 'Retry not available')
        self.assertNotContains(r, reverse('core:retry_failed_chunk', args=[t.pk, 1]))

    def test_pending_polls_once_and_can_be_cancelled(self):
        t = self._t(status='pending', completed_at=None, segments=[])
        html = self._get(t).content.decode()
        self.assertEqual(html.count('hx-trigger="every 2s"'), 1)
        self.assertIn('id="cancel-btn"', html)

    def test_diarization_pending_keeps_polling(self):
        t = self._t(diarization_pending=True)
        r = self._get(t)
        self.assertContains(r, 'hx-trigger="every 2s"')
        self.assertContains(r, 'Assigning speakers')

    def test_failed_and_cancelled(self):
        failed = self._t(status='failed', error_message='decoder error', segments=[])
        self.assertContains(self._get(failed), 'Transcription failed')
        cancelled = self._t(status='cancelled', segments=[])
        self.assertContains(self._get(cancelled), 'Transcription cancelled')


class DetailSummaryTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sum', 'sum@example.com', 'pw')
        self.client.login(username='sum', password='pw')
        self.t = Transcription.objects.create(owner=self.user, status='completed', whisper_model=PARAKEET,
                                              completed_at=timezone.now(), segments=[seg(0, 'A')], text='x')

    def _get(self):
        return self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))

    def test_without_summary_there_is_no_tab_but_a_create_form(self):
        r = self._get()
        self.assertNotContains(r, 'id="tab-summary"')
        self.assertContains(r, 'id="generate-summary-form"')

    def test_unfinished_summary_is_not_shown_and_is_followed_by_id(self):
        running = AIToolResult.objects.create(transcription=self.t, tool_type='summary', result={'status': 'processing'})
        r = self._get()
        self.assertNotContains(r, 'id="tab-summary"')
        self.assertEqual(r.context['detail_config']['processingSummaryId'], str(running.id))

    def test_completed_summary_gets_tab_excerpt_and_retention(self):
        AIToolResult.objects.create(transcription=self.t, tool_type='summary',
                                    result={'status': 'completed', 'text': 'Kratky souhrn porady.'})
        AIToolResult.objects.create(transcription=self.t, tool_type='summary', result={'status': 'failed'})
        r = self._get()
        self.assertContains(r, 'id="tab-summary"')
        self.assertEqual(len(r.context['summaries']), 1)
        self.assertContains(r, 'Kratky souhrn porady.', count=2)  # excerpt + tab


class FlagToggleRowTest(TestCase):
    def test_toggle_returns_the_same_row(self):
        user = User.objects.create_user('flag', 'flag@example.com', 'pw')
        self.client.login(username='flag', password='pw')
        t = Transcription.objects.create(owner=user, status='completed', whisper_model=PARAKEET,
                                         segments=[seg(0, 'A'), seg(1, 'A')])
        r = self.client.post(reverse('core:transcription_toggle_flag', args=[t.pk]), {'segment_index': '1'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="segment-row-1"')
        self.assertContains(r, 'aria-pressed="true"')

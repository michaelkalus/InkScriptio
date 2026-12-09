"""One look across pages: the shared transcription table and the edit page built on the detail layout."""
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from core.models import Transcription

PARAKEET = Transcription.WhisperModel.PARAKEET


def seg(start, speaker=None, text='x', **extra):
    data = {'start': start, 'end': start + 1, 'text': text}
    if speaker:
        data['speaker'] = speaker
    data.update(extra)
    return data


class Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('jana', password='x')
        self.client.force_login(self.user)

    def make(self, **kwargs):
        defaults = dict(
            owner=self.user, status='completed', language='cs', whisper_model=PARAKEET,
            original_filename_snapshot='porada.mp3', original_duration_snapshot=75,
            segments=[seg(0, 'Jana', 'first'), seg(1, 'Jana', 'second'), seg(2, 'Tomas', 'third')],
            text='first second third', completed_at=timezone.now(),
        )
        defaults.update(kwargs)
        return Transcription.objects.create(**defaults)


class SharedTableTest(Base):
    def test_dashboard_and_list_use_the_same_table(self):
        self.make()
        for name in ('core:dashboard', 'core:transcription_list'):
            response = self.client.get(reverse(name))
            self.assertTemplateUsed(response, 'core/partials/transcription_table.html')

    def test_list_shows_speakers_and_duration(self):
        self.make()
        with translation.override('en'):
            html = self.client.get(reverse('core:transcription_list'), HTTP_ACCEPT_LANGUAGE='en').content.decode()
        self.assertIn('2 speakers', html)
        self.assertIn('01:15', html)

    def test_list_marks_unfinished_rows_with_their_status(self):
        self.make(status='processing', completed_at=None, segments=[], text='')
        response = self.client.get(reverse('core:transcription_list'))
        self.assertTemplateUsed(response, 'core/partials/status_badge.html')

    def test_poll_of_the_list_still_renders_rows(self):
        self.make(status='processing', completed_at=None, segments=[], text='')
        response = self.client.get(reverse('core:transcription_list'),
                                   HTTP_HX_REQUEST='true', HTTP_HX_TARGET='transcription-list-items')
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/partials/transcription_table.html')


class EditPageTest(Base):
    def test_edit_page_groups_sentences_by_speaker_like_the_detail(self):
        t = self.make()
        response = self.client.get(reverse('core:transcription_edit', args=[t.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/partials/segment_groups.html')
        self.assertEqual([g['speaker'] for g in response.context['segment_groups']], ['Jana', 'Tomas'])
        html = response.content.decode()
        self.assertIn('js/transcription_detail.', html)
        self.assertEqual(html.count('class="segment-text cursor-text'), 3)

    def test_edit_page_switches_the_script_to_edit_mode(self):
        t = self.make()
        response = self.client.get(reverse('core:transcription_edit', args=[t.pk]))
        config = response.context['detail_config']
        self.assertTrue(config['editMode'])
        self.assertEqual(config['urls']['save'], reverse('core:transcription_save', args=[t.pk]))
        json.dumps(config)  # must be serializable for json_script

    def test_edit_page_works_without_the_recording(self):
        t = self.make()  # no media file, only the snapshot
        response = self.client.get(reverse('core:transcription_edit', args=[t.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateNotUsed(response, 'core/partials/player_bar.html')

    def test_detail_rows_are_not_editable(self):
        t = self.make()
        html = self.client.get(reverse('core:transcription_detail', args=[t.pk])).content.decode()
        self.assertNotIn('segment-text cursor-text', html)

    def test_full_text_save_without_the_recording(self):
        t = self.make()
        response = self.client.post(reverse('core:transcription_save', args=[t.pk]), {'text': 'all new'})
        self.assertEqual(response.status_code, 200)
        t.refresh_from_db()
        self.assertEqual(t.text, 'all new')
        self.assertEqual(t.segments, [{'start': 0.0, 'end': 75.0, 'text': 'all new'}])

    def test_flag_toggle_keeps_the_row_editable_on_the_edit_page(self):
        t = self.make()
        url = reverse('core:transcription_toggle_flag', args=[t.pk])
        editable = self.client.post(url, {'segment_index': 0, 'editable': '1'}).content.decode()
        plain = self.client.post(url, {'segment_index': 0}).content.decode()
        self.assertIn('segment-text cursor-text', editable)
        self.assertNotIn('segment-text cursor-text', plain)

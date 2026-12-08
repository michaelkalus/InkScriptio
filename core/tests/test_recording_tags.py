"""Tags attached at record time, from the Files modal and from the upload form."""
import io
import struct
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import (
    Automation, AutomationRun, AutomationStep, LiveSession, MediaFile, SiteSettings,
    SummaryTemplate, Tag, Transcription,
)
from core import tasks


def wav_bytes():
    data = b'\x00\x00' * 800
    header = b'RIFF' + struct.pack('<I', 36 + len(data)) + b'WAVEfmt ' + struct.pack(
        '<IHHIIHH', 16, 1, 1, 8000, 16000, 2, 16) + b'data' + struct.pack('<I', len(data))
    return header + data


class TagViewsBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('rt', 'rt@example.com', 'pw-rt-1')
        self.client.login(username='rt', password='pw-rt-1')

    def tag_names(self, transcription):
        return set(transcription.tags.values_list('name', flat=True))

    def post_recording(self, **extra):
        data = {'audio': SimpleUploadedFile('r.wav', wav_bytes(), content_type='audio/wav'),
                'language': 'cs', 'mode': 'record'}
        data.update(extra)
        with patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                patch('core.tasks.transcribe_audio.delay', return_value=MagicMock(id='t1')), \
                patch('core.tasks.post_process_live_recording.delay', return_value=MagicMock(id='t2')):
            return self.client.post(reverse('core:record_upload'), data)


class RecordUploadTagsTest(TagViewsBase):
    def test_record_upload_attaches_tags(self):
        resp = self.post_recording(tags='Business Meeting, x')
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(self.tag_names(t), {'business meeting', 'x'})
        self.assertEqual(Tag.objects.filter(owner=self.user).count(), 2)

    def test_blank_tags_create_nothing(self):
        resp = self.post_recording(tags=' , ,')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(Tag.objects.count(), 0)

    def test_tags_attached_before_task_dispatch(self):
        seen = {}

        def fake_delay(pk):
            seen['tags'] = set(Transcription.objects.get(pk=pk).tags.values_list('name', flat=True))
            return MagicMock(id='t1')

        with patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                patch('core.tasks.transcribe_audio.delay', side_effect=fake_delay):
            self.client.post(reverse('core:record_upload'), {
                'audio': SimpleUploadedFile('r.wav', wav_bytes(), content_type='audio/wav'),
                'language': 'cs', 'mode': 'record', 'tags': 'early'})
        self.assertEqual(seen['tags'], {'early'})


class FileModalTagsTest(TagViewsBase):
    def setUp(self):
        super().setUp()
        self.media = MediaFile.objects.create(
            owner=self.user, file='f.mp3', original_filename='f.mp3', mime_type='audio/mpeg',
            file_size=10, duration_seconds=5)

    def post_create(self, **extra):
        site = SiteSettings.get()
        model = site.get_local_model_choices()[0][0]
        data = {'strategy': 'local_secure', 'model': model, 'language': 'cs'}
        data.update(extra)
        with patch('core.tasks.transcribe_audio.delay', return_value=MagicMock(id='t1')):
            return self.client.post(
                reverse('core:file_create_transcription', kwargs={'pk': self.media.pk}), data)

    def test_file_create_transcription_attaches_tags(self):
        self.post_create(tags='Alpha, beta')
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(self.tag_names(t), {'alpha', 'beta'})

    def test_no_tags_field_creates_nothing(self):
        self.post_create()
        self.assertEqual(Tag.objects.count(), 0)


class UploadFormTagsTest(TagViewsBase):
    def test_upload_form_tags_unchanged(self):
        site = SiteSettings.get()
        model = site.get_local_model_choices()[0][0]
        with patch('core.views.magic.from_buffer', return_value='audio/mpeg'), \
                patch('core.tasks.transcribe_audio.delay', return_value=MagicMock(id='t1')):
            self.client.post(reverse('core:upload'), {
                'file': SimpleUploadedFile('u.wav', wav_bytes(), content_type='audio/wav'),
                'language': 'cs', 'processing_strategy': 'local_secure',
                'whisper_model': model, 'tags': ' Foo ,BAR,, ' + 'z' * 80})
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(self.tag_names(t), {'foo', 'bar', 'z' * 50})


class RecordingTagAutomationTest(TagViewsBase):
    def setUp(self):
        super().setUp()
        site = SiteSettings.get()
        site.automations_enabled = True
        site.save()
        self.tag = Tag.objects.create(name='auto', owner=self.user)
        template = SummaryTemplate.objects.create(name='tpl', prompt='p', is_global=True)
        self.automation = Automation.objects.create(
            owner=self.user, name='tagged', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED,
            enabled=True, condition_tag_required=True)
        self.automation.condition_tags.add(self.tag)
        AutomationStep.objects.create(
            automation=self.automation, order=1, action_type='create_summary',
            summary_template=template, config={'mode': 'local'})

    def record_with_session(self, segments):
        session = LiveSession.objects.create(
            owner=self.user, status='active', strategy='local_secure', model_name='large-v3',
            language='cs', streaming_segments=segments)
        resp = self.post_recording(tags='auto', session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        return Transcription.objects.get(owner=self.user)

    def test_streaming_recording_with_tag_fires_tag_automation(self):
        t = self.record_with_session([{'text': 'Hello.', 'start': 0.0, 'end': 1.0}])
        with patch('core.tasks.run_diarization_only', side_effect=RuntimeError('gpu')), \
                patch('core.automations.engine.enqueue_advance'):
            tasks.post_process_live_recording(str(t.id))
        self.assertTrue(AutomationRun.objects.filter(
            automation=self.automation, transcription=t).exists())

    def test_record_only_recording_with_tag_fires_tag_automation(self):
        t = self.record_with_session([])
        segment = MagicMock(start=0.0, end=1.0, text='hello')
        model = MagicMock()
        model.transcribe.return_value = ([segment], MagicMock())
        task_self = MagicMock()
        task_self.request.id = 'task-1'
        with patch('core.utils.is_whisper_model_available', return_value=True), \
                patch('core.tasks.get_whisper_model', return_value=model), \
                patch('core.tasks.get_audio_duration', return_value=5.0), \
                patch('core.automations.engine.enqueue_advance'):
            tasks.transcribe_audio_logic(task_self, str(t.id))
        self.assertTrue(AutomationRun.objects.filter(
            automation=self.automation, transcription=t).exists())


class AttachTagsLimitsTest(TestCase):
    def setUp(self):
        from core.utils import attach_tags_from_string
        self.attach = attach_tags_from_string
        self.user = User.objects.create_user('lim', 'lim@example.com', 'pw-lim-1')
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='x')

    def names(self):
        return sorted(self.t.tags.values_list('name', flat=True))

    def test_normal_input_unchanged(self):
        self.attach(self.t, self.user, ' Alpha, beta ,,ALPHA')
        self.assertEqual(self.names(), ['alpha', 'beta'])

    def test_at_most_20_tags(self):
        self.attach(self.t, self.user, ','.join(f't{i:02d}' for i in range(30)))
        self.assertEqual(len(self.names()), 20)

    def test_only_first_500_characters_are_read(self):
        raw = 'a,' * 249 + 'zz,' + 'late'
        self.attach(self.t, self.user, raw)
        self.assertNotIn('late', self.names())
        self.assertIn('a', self.names())

    def test_nul_characters_dropped(self):
        self.attach(self.t, self.user, 'ab\x00cd, \x00')
        self.assertEqual(self.names(), ['abcd'])

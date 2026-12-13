import json
import shutil
import struct
import tempfile
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import ApiKey, AuditEvent
from core.models import MediaFile, SiteSettings, Tag, Transcription


def make_wav_bytes(num_samples=16000):
    """Valid minimal WAV: 16kHz mono 16-bit PCM."""
    data_size = num_samples * 2
    header = b'RIFF' + struct.pack('<I', 36 + data_size) + b'WAVE'
    header += b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    header += b'data' + struct.pack('<I', data_size)
    return header + b'\x00' * data_size


class ApiV1JobsUploadTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media_root = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=cls._media_root)
        override.enable()
        cls.addClassCleanup(shutil.rmtree, cls._media_root, ignore_errors=True)
        cls.addClassCleanup(override.disable)

    def setUp(self):
        cache.clear()
        SiteSettings.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        self.user = User.objects.create_user('upuser', 'up@example.com', 'pw')
        self.key, self.plaintext = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.plaintext}'}
        self.wav = make_wav_bytes()

    def _post(self, meta=None, audio_bytes=None, **extra):
        data = {}
        if meta is not None:
            data['meta'] = json.dumps(meta) if isinstance(meta, dict) else meta
        if audio_bytes is not None:
            data['audio'] = SimpleUploadedFile(
                'rec.wav', audio_bytes, content_type='audio/wav')
        return self.client.post('/api/v1/recordings', data, **self.auth, **extra)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_happy_path(self, mock_task):
        mock_task.delay.return_value.id = 'task-123'
        meta = {'device_id': 'noter-01', 'recording_id': 'rec_0001',
                'duration_s': 1, 'language': 'en', 'title': 'Standup'}
        response = self._post(meta=meta, audio_bytes=self.wav)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIn('job_id', data)
        self.assertEqual(data['status'], 'queued')

        t = Transcription.objects.get(pk=data['job_id'])
        self.assertEqual(t.owner, self.user)
        self.assertEqual(t.language, 'en')
        self.assertEqual(t.celery_task_id, 'task-123')
        self.assertFalse(t.notify_on_completion)
        self.assertEqual(t.media_file.source, 'api')
        self.assertEqual(t.api_upload_key, 'noter-01:rec_0001')
        mock_task.delay.assert_called_once_with(str(t.id))
        self.assertTrue(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.API_UPLOAD).exists())

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_missing_audio_400(self, mock_task):
        response = self._post(meta={'device_id': 'noter-01'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.json())
        mock_task.delay.assert_not_called()

    @patch('core.api_v1.jobs.transcribe_audio')
    @override_settings(API_MAX_UPLOAD_MB=0)
    def test_oversized_413(self, mock_task):
        response = self._post(audio_bytes=self.wav)
        self.assertEqual(response.status_code, 413)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_non_media_content_400(self, mock_task):
        response = self._post(audio_bytes=b'#!/bin/sh\necho pwned' * 100)
        self.assertEqual(response.status_code, 400)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_invalid_meta_still_succeeds_with_defaults(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta='{not json', audio_bytes=self.wav)
        self.assertEqual(response.status_code, 201)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertEqual(t.language, 'cs')  # default
        self.assertEqual(t.api_upload_key, '')

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_language_defaulted_when_invalid(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'language': 'xx'}, audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertEqual(t.language, 'cs')

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_language_defaulted_when_unhashable(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'language': ['cs']}, audio_bytes=self.wav)
        self.assertEqual(response.status_code, 201)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertEqual(t.language, 'cs')

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_meta_sanitization(self, mock_task):
        mock_task.delay.return_value.id = 't'
        meta = {'device_id': 'a/../b\x00c' + 'x' * 100,
                'recording_id': 'r:1', 'title': 'T' * 300}
        response = self._post(meta=meta, audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertNotIn('/', t.api_upload_key.split(':')[0])
        self.assertNotIn('\x00', t.api_upload_key)
        # recording_id contains ':' — must be percent-encoded, key still splits into 2 parts on first ':'
        self.assertLessEqual(len(t.media_file.original_filename), 255)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_idempotent_replay_returns_existing_job(self, mock_task):
        mock_task.delay.return_value.id = 't'
        meta = {'device_id': 'noter-01', 'recording_id': 'rec_0002'}
        first = self._post(meta=meta, audio_bytes=self.wav)
        self.assertEqual(first.status_code, 201)
        second = self._post(meta=meta, audio_bytes=self.wav)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()['job_id'], first.json()['job_id'])
        self.assertEqual(Transcription.objects.count(), 1)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_secure_mode_forces_local(self, mock_task):
        mock_task.delay.return_value.id = 't'
        site = SiteSettings.get()
        site.secure_mode_transcription = True
        site.save()
        response = self._post(audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertEqual(t.processing_strategy, 'local_secure')

    def test_wrong_method_405(self):
        response = self.client.get('/api/v1/recordings', **self.auth)
        self.assertEqual(response.status_code, 405)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_notify_and_delete_flags_from_meta(self, mock_task):
        """Explicit meta booleans map onto the transcription fields."""
        mock_task.delay.return_value.id = 't'
        meta = {'notify_on_completion': True, 'delete_after_transcription': True}
        response = self._post(meta=meta, audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertTrue(t.notify_on_completion)
        self.assertTrue(t.delete_file_after_transcription)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_flags_default_from_profile_when_absent(self, mock_task):
        """Missing meta flags fall back to the user's profile preferences."""
        mock_task.delay.return_value.id = 't'
        profile = self.user.profile
        profile.email_notifications = True
        profile.delete_file_after_transcription = True
        profile.save()
        response = self._post(meta={'device_id': 'd'}, audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertTrue(t.notify_on_completion)
        self.assertTrue(t.delete_file_after_transcription)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_flag_string_coercion(self, mock_task):
        """Firmware may send strings — coerce '1'/'false' etc."""
        mock_task.delay.return_value.id = 't'
        meta = {'notify_on_completion': '1', 'delete_after_transcription': 'false'}
        response = self._post(meta=meta, audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertTrue(t.notify_on_completion)
        self.assertFalse(t.delete_file_after_transcription)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_explicit_meta_flag_overrides_profile_default(self, mock_task):
        """meta flag wins even when the profile default differs."""
        mock_task.delay.return_value.id = 't'
        profile = self.user.profile
        profile.email_notifications = True
        profile.save()
        response = self._post(
            meta={'notify_on_completion': False}, audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertFalse(t.notify_on_completion)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_upload_key_digest_fallback_for_wide_chars(self, mock_task):
        """device_id/recording_id with spaces, colons and unicode at the max
        sanitized length (64 chars) percent-encode far past 150 chars —
        the view must fall back to a fixed-length digest so the DB write
        never overflows Transcription.api_upload_key (max_length=150)."""
        mock_task.delay.return_value.id = 't'
        device_id = ('a: \U0001F3A4') * 16  # 64 chars, ':', ' ', 4-byte emoji
        recording_id = ('b: \U0001F3A5') * 16  # 64 chars, distinct emoji
        meta = {'device_id': device_id, 'recording_id': recording_id}

        first = self._post(meta=meta, audio_bytes=self.wav)
        self.assertEqual(first.status_code, 201)
        t = Transcription.objects.get(pk=first.json()['job_id'])
        self.assertTrue(t.api_upload_key.startswith('sha256:'))
        self.assertLessEqual(len(t.api_upload_key), 150)

        second = self._post(meta=meta, audio_bytes=self.wav)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()['job_id'], str(t.id))
        self.assertEqual(Transcription.objects.count(), 1)


class ApiV1JobsUploadTagsTest(TestCase):
    """meta.tags attachment + auto-tag from the API key name."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        SiteSettings.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        self.user = User.objects.create_user('taguser', 'tag@example.com', 'pw')
        self.key, self.plaintext = ApiKey.create_key(self.user, 'AI Noter')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.plaintext}'}
        self.wav = make_wav_bytes()

    def _post(self, meta=None):
        data = {'audio': SimpleUploadedFile('rec.wav', self.wav, content_type='audio/wav')}
        if meta is not None:
            data['meta'] = json.dumps(meta)
        return self.client.post('/api/v1/recordings', data, **self.auth)

    def _tags(self, response):
        t = Transcription.objects.get(pk=response.json()['job_id'])
        return sorted(t.tags.values_list('name', flat=True))

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_auto_tag_from_key_name(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'device_id': 'noter-01'})
        self.assertEqual(self._tags(response), ['ai noter'])

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_meta_tags_list_attached(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'tags': ['Schůzka', 'projekt-x']})
        self.assertEqual(self._tags(response), ['ai noter', 'projekt-x', 'schůzka'])

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_meta_tags_comma_string_attached(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'tags': 'schůzka, Porada '})
        self.assertEqual(self._tags(response), ['ai noter', 'porada', 'schůzka'])

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_meta_tags_invalid_type_ignored(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'tags': 123})
        self.assertEqual(self._tags(response), ['ai noter'])
        response2 = self._post(meta={'tags': ['ok', 42, None]})
        self.assertEqual(self._tags(response2), ['ai noter', 'ok'])

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_meta_tags_capped_at_ten(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'tags': [f'tag{i}' for i in range(15)]})
        tags = self._tags(response)
        self.assertEqual(len(tags), 11)  # 10 meta tags + auto-tag
        self.assertIn('ai noter', tags)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_tags_reused_not_duplicated(self, mock_task):
        mock_task.delay.return_value.id = 't'
        self._post(meta={'tags': ['schůzka'], 'device_id': 'a', 'recording_id': '1'})
        self._post(meta={'tags': ['schůzka'], 'device_id': 'a', 'recording_id': '2'})
        self.assertEqual(Tag.objects.filter(owner=self.user, name='schůzka').count(), 1)

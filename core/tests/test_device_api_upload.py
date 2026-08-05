import io
import json
import struct
import tempfile
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import ApiKey, AuditEvent
from core.models import MediaFile, SiteSettings, Transcription


def make_wav_bytes(num_samples=16000):
    """Valid minimal WAV: 16kHz mono 16-bit PCM."""
    data_size = num_samples * 2
    header = b'RIFF' + struct.pack('<I', 36 + data_size) + b'WAVE'
    header += b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    header += b'data' + struct.pack('<I', data_size)
    return header + b'\x00' * data_size


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class DeviceApiUploadTest(TestCase):
    def setUp(self):
        cache.clear()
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
        return self.client.post('/api/device/recordings', data, **self.auth, **extra)

    @patch('core.api_views.transcribe_audio')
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

    @patch('core.api_views.transcribe_audio')
    def test_missing_audio_400(self, mock_task):
        response = self._post(meta={'device_id': 'noter-01'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.json())
        mock_task.delay.assert_not_called()

    @patch('core.api_views.transcribe_audio')
    @override_settings(API_MAX_UPLOAD_MB=0)
    def test_oversized_413(self, mock_task):
        response = self._post(audio_bytes=self.wav)
        self.assertEqual(response.status_code, 413)

    @patch('core.api_views.transcribe_audio')
    def test_non_media_content_400(self, mock_task):
        response = self._post(audio_bytes=b'#!/bin/sh\necho pwned' * 100)
        self.assertEqual(response.status_code, 400)

    @patch('core.api_views.transcribe_audio')
    def test_invalid_meta_still_succeeds_with_defaults(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta='{not json', audio_bytes=self.wav)
        self.assertEqual(response.status_code, 201)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertEqual(t.language, 'cs')  # default
        self.assertEqual(t.api_upload_key, '')

    @patch('core.api_views.transcribe_audio')
    def test_language_defaulted_when_invalid(self, mock_task):
        mock_task.delay.return_value.id = 't'
        response = self._post(meta={'language': 'xx'}, audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertEqual(t.language, 'cs')

    @patch('core.api_views.transcribe_audio')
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

    @patch('core.api_views.transcribe_audio')
    def test_idempotent_replay_returns_existing_job(self, mock_task):
        mock_task.delay.return_value.id = 't'
        meta = {'device_id': 'noter-01', 'recording_id': 'rec_0002'}
        first = self._post(meta=meta, audio_bytes=self.wav)
        self.assertEqual(first.status_code, 201)
        second = self._post(meta=meta, audio_bytes=self.wav)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()['job_id'], first.json()['job_id'])
        self.assertEqual(Transcription.objects.count(), 1)

    @patch('core.api_views.transcribe_audio')
    def test_secure_mode_forces_local(self, mock_task):
        mock_task.delay.return_value.id = 't'
        site = SiteSettings.get()
        site.secure_mode_transcription = True
        site.save()
        response = self._post(audio_bytes=self.wav)
        t = Transcription.objects.get(pk=response.json()['job_id'])
        self.assertEqual(t.processing_strategy, 'local_secure')

    def test_wrong_method_405(self):
        response = self.client.get('/api/device/recordings', **self.auth)
        self.assertEqual(response.status_code, 405)

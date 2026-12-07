import json, shutil, struct, tempfile
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import ApiKey
from core.models import MediaFile, Transcription


def make_wav_bytes(n=16000):
    ds = n * 2
    h = b'RIFF' + struct.pack('<I', 36 + ds) + b'WAVE'
    h += b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    h += b'data' + struct.pack('<I', ds)
    return h + b'\x00' * ds


class DeviceApiNotesUploadTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('note-u', 'note@example.com', 'pw')
        self.key, self.pt = ApiKey.create_key(self.user, 'AI Noter')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.pt}'}
        self.wav = make_wav_bytes()

    def _post(self, meta=None):
        data = {'audio': SimpleUploadedFile('n.wav', self.wav, content_type='audio/wav')}
        if meta is not None:
            data['meta'] = json.dumps(meta) if isinstance(meta, dict) else meta
        return self.client.post('/api/device/notes', data, **self.auth)

    @patch('core.api_views.transcribe_audio')
    def test_default_is_ephemeral_no_tags(self, m):
        m.delay.return_value.id = 't'
        r = self._post(meta={'device_id': 'd1', 'recording_id': 'r1', 'title': 'Secret'})
        self.assertEqual(r.status_code, 201)
        t = Transcription.objects.get(pk=r.json()['job_id'])
        self.assertTrue(t.is_ephemeral)
        self.assertEqual(t.tags.count(), 0)
        self.assertNotIn('Secret', t.media_file.original_filename)  # title ignored
        self.assertEqual(t.api_upload_key, 'note:d1:r1')

    @patch('core.api_views.transcribe_audio')
    def test_save_true_promotes_to_permanent(self, m):
        m.delay.return_value.id = 't'
        r = self._post(meta={'device_id': 'd1', 'recording_id': 'r2',
                             'title': 'Kickoff', 'save': True})
        t = Transcription.objects.get(pk=r.json()['job_id'])
        self.assertFalse(t.is_ephemeral)
        self.assertIn('ai noter', t.tags.values_list('name', flat=True))
        self.assertEqual(t.media_file.original_filename, 'Kickoff')

    @patch('core.api_views.transcribe_audio')
    def test_save_string_is_not_true(self, m):
        m.delay.return_value.id = 't'
        r = self._post(meta={'save': 'true'})
        t = Transcription.objects.get(pk=r.json()['job_id'])
        self.assertTrue(t.is_ephemeral)

    @patch('core.api_views.transcribe_audio')
    def test_note_key_does_not_collide_with_recording(self, m):
        m.delay.return_value.id = 't'
        note = self._post(meta={'device_id': 'x', 'recording_id': 'y'})
        rec = self.client.post('/api/device/recordings', {
            'audio': SimpleUploadedFile('r.wav', self.wav, content_type='audio/wav'),
            'meta': json.dumps({'device_id': 'x', 'recording_id': 'y'})}, **self.auth)
        self.assertEqual(rec.status_code, 201)  # not treated as replay
        self.assertNotEqual(note.json()['job_id'], rec.json()['job_id'])
        self.assertEqual(Transcription.objects.count(), 2)

    @patch('core.api_views.transcribe_audio')
    def test_idempotent_note_replay(self, m):
        m.delay.return_value.id = 't'
        a = self._post(meta={'device_id': 'x', 'recording_id': 'z'})
        b = self._post(meta={'device_id': 'x', 'recording_id': 'z', 'save': True})
        self.assertEqual(b.status_code, 200)
        self.assertEqual(a.json()['job_id'], b.json()['job_id'])
        self.assertTrue(Transcription.objects.get(pk=a.json()['job_id']).is_ephemeral)  # save on replay ignored

    @patch('core.api_views.transcribe_audio')
    def test_ephemeral_note_ignores_notify_and_delete_flags(self, m):
        """Ephemeral notes are purged wholesale — per-upload notify/delete
        flags must not apply even when the device sends them."""
        m.delay.return_value.id = 't'
        r = self._post(meta={'notify_on_completion': True,
                             'delete_after_transcription': True})
        t = Transcription.objects.get(pk=r.json()['job_id'])
        self.assertTrue(t.is_ephemeral)
        self.assertFalse(t.notify_on_completion)
        self.assertFalse(t.delete_file_after_transcription)

    @patch('core.api_views.transcribe_audio')
    def test_saved_note_honors_notify_flag(self, m):
        """A saved (non-ephemeral) note behaves like a recording."""
        m.delay.return_value.id = 't'
        r = self._post(meta={'save': True, 'notify_on_completion': True})
        t = Transcription.objects.get(pk=r.json()['job_id'])
        self.assertFalse(t.is_ephemeral)
        self.assertTrue(t.notify_on_completion)

    def test_wrong_method_405(self):
        self.assertEqual(self.client.get('/api/device/notes', **self.auth).status_code, 405)


class DeviceApiNotesStatusTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('ns', 'ns@example.com', 'pw')
        self.key, self.pt = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.pt}'}

    def test_note_status_returns_transcript(self):
        t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED,
            text='note text', is_ephemeral=True)
        r = self.client.get(f'/api/device/notes/{t.id}', **self.auth)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['status'], 'done')
        self.assertEqual(r.json()['transcript'], 'note text')

    def test_unknown_note_404(self):
        import uuid
        r = self.client.get(f'/api/device/notes/{uuid.uuid4()}', **self.auth)
        self.assertEqual(r.status_code, 404)

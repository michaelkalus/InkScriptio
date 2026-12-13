import json
import shutil
import tempfile
import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import ApiKey
from core.models import SiteSettings, Transcription
from core.tests.test_api_v1_jobs_upload import make_wav_bytes


class ApiV1JobsBindingTest(TestCase):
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
        self.user = User.objects.create_user('bind', 'bind@example.com', 'pw')
        self.key, pt = ApiKey.create_key(self.user, 'one')
        self.key2, pt2 = ApiKey.create_key(self.user, 'two')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {pt}'}
        self.auth2 = {'HTTP_AUTHORIZATION': f'Bearer {pt2}'}
        self.wav = make_wav_bytes()

    def _post(self, meta, auth=None):
        data = {
            'audio': SimpleUploadedFile('r.wav', self.wav, content_type='audio/wav'),
            'meta': json.dumps(meta),
        }
        return self.client.post('/api/v1/recordings', data, **(auth or self.auth))

    def _get(self, job_id, query='', auth=None):
        return self.client.get(f'/api/v1/jobs/{job_id}{query}', **(auth or self.auth))

    def test_jobs_404_for_web_transcription(self):
        t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='x')
        self.assertEqual(self._get(t.id).status_code, 404)

    def test_jobs_404_for_job_of_other_key_same_user(self):
        t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='x',
            created_by_api_key=self.key2)
        self.assertEqual(self._get(t.id).status_code, 404)
        self.assertEqual(self._get(t.id, auth=self.auth2).status_code, 200)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_replay_from_other_key_returns_status_only(self, mock_task):
        mock_task.delay.return_value.id = 't'
        meta = {'device_id': 'd', 'recording_id': 'r'}
        first = self._post(meta)
        Transcription.objects.filter(pk=first.json()['job_id']).update(
            status=Transcription.Status.COMPLETED, text='secret text')
        other = self._post(meta, auth=self.auth2)
        self.assertEqual(other.status_code, 200)
        self.assertEqual(other.json(), {'job_id': first.json()['job_id'], 'status': 'done'})
        own = self._post(meta)
        self.assertEqual(own.json()['transcript'], 'secret text')

    def test_fields_status_omits_transcript(self):
        t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='x',
            created_by_api_key=self.key)
        self.assertEqual(self._get(t.id, '?fields=status').json(),
                         {'job_id': str(t.id), 'status': 'done'})
        failed = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.FAILED,
            error_message='boom', created_by_api_key=self.key)
        self.assertEqual(self._get(failed.id, '?fields=status').json(),
                         {'job_id': str(failed.id), 'status': 'error', 'error': 'boom'})

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_upload_binds_key(self, mock_task):
        mock_task.delay.return_value.id = 't'
        r = self._post({})
        t = Transcription.objects.get(pk=r.json()['job_id'])
        self.assertEqual(t.created_by_api_key_id, self.key.pk)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_ephemeral_true_only_when_strict_bool(self, mock_task):
        mock_task.delay.return_value.id = 't'
        t = Transcription.objects.get(pk=self._post({'ephemeral': 'true'}).json()['job_id'])
        self.assertFalse(t.is_ephemeral)
        t = Transcription.objects.get(pk=self._post({'ephemeral': True}).json()['job_id'])
        self.assertTrue(t.is_ephemeral)

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_ephemeral_and_persistent_same_ids_do_not_collide(self, mock_task):
        mock_task.delay.return_value.id = 't'
        ids = {'device_id': 'x', 'recording_id': 'y'}
        a = self._post({**ids, 'ephemeral': True})
        b = self._post(ids)
        self.assertEqual(a.status_code, 201)
        self.assertEqual(b.status_code, 201)
        self.assertNotEqual(a.json()['job_id'], b.json()['job_id'])

    @patch('core.api_v1.jobs.transcribe_audio')
    def test_upload_log_has_no_title(self, mock_task):
        mock_task.delay.return_value.id = 't'
        with self.assertLogs('core.api_v1.jobs', level='INFO') as logs:
            r = self._post({'title': 'TOPSECRET-TITLE'})
        self.assertEqual(r.status_code, 201)
        self.assertNotIn('TOPSECRET-TITLE', '\n'.join(logs.output))

    def test_old_device_routes_404(self):
        self.assertEqual(self.client.get('/api/device/ping', **self.auth).status_code, 404)
        self.assertEqual(
            self.client.post('/api/device/recordings', **self.auth).status_code, 404)
        self.assertEqual(
            self.client.get(f'/api/device/recordings/{uuid.uuid4()}', **self.auth).status_code, 404)

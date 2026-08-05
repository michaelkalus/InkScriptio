import uuid

from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import ApiKey
from core.models import AIToolResult, Transcription


class DeviceApiStatusTest(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = User.objects.create_user('statususer', 's@example.com', 'pw')
        self.key, self.plaintext = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.plaintext}'}

    def _make(self, status, **kwargs):
        return Transcription.objects.create(owner=self.user, status=status, **kwargs)

    def _get(self, job_id):
        return self.client.get(f'/api/device/recordings/{job_id}', **self.auth)

    def test_status_mapping_all_six(self):
        cases = [
            (Transcription.Status.PENDING, 'queued'),
            (Transcription.Status.DOWNLOADING, 'queued'),
            (Transcription.Status.PROCESSING, 'processing'),
            (Transcription.Status.COMPLETED, 'done'),
            (Transcription.Status.FAILED, 'error'),
            (Transcription.Status.CANCELLED, 'error'),
        ]
        for model_status, api_status in cases:
            t = self._make(model_status)
            data = self._get(t.id).json()
            self.assertEqual(data['status'], api_status, msg=model_status)

    def test_done_includes_transcript(self):
        t = self._make(Transcription.Status.COMPLETED, text='hello world')
        data = self._get(t.id).json()
        self.assertEqual(data['transcript'], 'hello world')

    def test_done_includes_completed_summary_only(self):
        t = self._make(Transcription.Status.COMPLETED, text='x')
        AIToolResult.objects.create(
            transcription=t, tool_type='summary', llm_provider='ollama',
            result={'status': 'processing', 'text': 'partial'})
        data = self._get(t.id).json()
        self.assertNotIn('summary', data)
        AIToolResult.objects.create(
            transcription=t, tool_type='summary', llm_provider='ollama',
            result={'status': 'completed', 'text': 'the summary'})
        data = self._get(t.id).json()
        self.assertEqual(data['summary'], 'the summary')

    def test_failed_includes_error(self):
        t = self._make(Transcription.Status.FAILED, error_message='boom')
        data = self._get(t.id).json()
        self.assertEqual(data['status'], 'error')
        self.assertEqual(data['error'], 'boom')

    def test_cancelled_has_error_text(self):
        t = self._make(Transcription.Status.CANCELLED)
        data = self._get(t.id).json()
        self.assertEqual(data['status'], 'error')
        self.assertTrue(data['error'])

    def test_foreign_job_404(self):
        other = User.objects.create_user('other', 'o@example.com', 'pw')
        t = Transcription.objects.create(owner=other, status='completed')
        self.assertEqual(self._get(t.id).status_code, 404)

    def test_unknown_job_404(self):
        self.assertEqual(self._get(uuid.uuid4()).status_code, 404)

    def test_malformed_uuid_404_json(self):
        response = self._get('not-a-uuid')
        self.assertEqual(response.status_code, 404)
        self.assertIn('error', response.json())

    def test_wrong_method_405(self):
        t = self._make(Transcription.Status.PENDING)
        response = self.client.post(f'/api/device/recordings/{t.id}', **self.auth)
        self.assertEqual(response.status_code, 405)

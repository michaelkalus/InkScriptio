import json
import uuid

from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import ApiKey
from core.api_v1.jobs import _existing_job_response, job_status_payload
from core.models import AIToolResult, SiteSettings, Transcription


class ApiV1JobsStatusTest(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        SiteSettings.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        self.user = User.objects.create_user('statususer', 's@example.com', 'pw')
        self.key, self.plaintext = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {self.plaintext}'}

    def _request(self):
        from types import SimpleNamespace
        return SimpleNamespace(api_key=self.key)

    def _make(self, status, **kwargs):
        return Transcription.objects.create(
            owner=self.user, status=status, created_by_api_key=self.key, **kwargs)

    def _get(self, job_id):
        return self.client.get(f'/api/v1/jobs/{job_id}', **self.auth)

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
        t = Transcription.objects.create(owner=other, status='completed')  # other user
        self.assertEqual(self._get(t.id).status_code, 404)

    def test_unknown_job_404(self):
        self.assertEqual(self._get(uuid.uuid4()).status_code, 404)

    def test_malformed_uuid_404_json(self):
        response = self._get('not-a-uuid')
        self.assertEqual(response.status_code, 404)
        self.assertIn('error', response.json())

    def test_wrong_method_405(self):
        t = self._make(Transcription.Status.PENDING)
        response = self.client.post(f'/api/v1/jobs/{t.id}', **self.auth)
        self.assertEqual(response.status_code, 405)

    # --- Invariant: status=="done" => 'transcript' present in the SAME response ---
    # The device stops polling and persists 'transcript' the instant it sees
    # 'done'. Any response that reports 'done' without a 'transcript' key makes
    # the device store an empty file for a recording the server actually has.

    def test_existing_job_response_completed_includes_transcript(self):
        """Idempotent re-upload of a finished job must carry the transcript.

        Regression: _existing_job_response previously returned {'status': 'done'}
        with no 'transcript' field, so a device re-uploading a short clip that
        had already finished stored an empty file.
        """
        t = self._make(Transcription.Status.COMPLETED, text='the real transcript')
        body = json.loads(_existing_job_response(t, self._request()).content)
        self.assertEqual(body['status'], 'done')
        self.assertEqual(body['transcript'], 'the real transcript')

    def test_existing_job_response_processing_has_no_transcript(self):
        """A still-processing idempotent re-upload stays 'processing', no leak."""
        t = self._make(Transcription.Status.PROCESSING)
        body = json.loads(_existing_job_response(t, self._request()).content)
        self.assertEqual(body['status'], 'processing')
        self.assertNotIn('transcript', body)

    def test_done_always_includes_transcript_invariant(self):
        """Every payload builder that can emit 'done' must include 'transcript'."""
        t = self._make(Transcription.Status.COMPLETED, text='final text')
        payloads = [
            self._get(t.id).json(),
            json.loads(_existing_job_response(t, self._request()).content),
            job_status_payload(t),
        ]
        for body in payloads:
            if body.get('status') == 'done':
                self.assertIn('transcript', body)
        # And the silent-recording edge: done + empty is a legitimate final state,
        # but the key must still be present so the device can tell "done+empty"
        # (final) apart from "not ready".
        silent = self._make(Transcription.Status.COMPLETED, text='')
        for body in (
            self._get(silent.id).json(),
            json.loads(_existing_job_response(silent, self._request()).content),
        ):
            self.assertEqual(body['status'], 'done')
            self.assertIn('transcript', body)
            self.assertEqual(body['transcript'], '')

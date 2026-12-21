"""Fixes from the API v1 review: SSO refresh and the read gate, the OIDC
refresh middleware, broker failure on upload, summary search, date bounds."""
import json
import time
from datetime import timedelta
from unittest import mock

from django.contrib.auth import BACKEND_SESSION_KEY, get_user_model
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from accounts.models import ApiKey
from accounts.oidc import ConditionalSessionRefresh, InkscriptioOIDCBackend
from core.models import AIToolResult, MediaFile, SiteSettings, Transcription
from core.tests.test_api_v1_jobs_upload import make_wav_bytes
from core.tests.test_api_v1_search import SearchTestBase

User = get_user_model()


class SsoRefreshTest(TestCase):
    def test_successful_oidc_authentication_renews_last_login(self):
        user = User.objects.create_user('sso', password=None)
        user.last_login = timezone.now() - timedelta(days=60)
        user.save(update_fields=['last_login'])
        parent = 'mozilla_django_oidc.auth.OIDCAuthenticationBackend.authenticate'
        with mock.patch(parent, return_value=user):
            InkscriptioOIDCBackend().authenticate(None)
        user.refresh_from_db()
        self.assertGreater(user.last_login, timezone.now() - timedelta(minutes=1))

    @override_settings(OIDC_ISSUER='https://idp.example.com', OIDC_RP_CLIENT_ID='client',
                       OIDC_RP_CLIENT_SECRET='secret')
    def test_session_refresh_never_touches_api_v1(self):
        user = User.objects.create_user('sso-api', password=None)
        middleware = ConditionalSessionRefresh(lambda r: None)
        factory = RequestFactory()

        def oidc_request(path):
            # A signed-in OIDC session whose refresh is overdue.
            request = factory.get(path)
            SessionMiddleware(lambda r: None).process_request(request)
            request.session[BACKEND_SESSION_KEY] = 'accounts.oidc.InkscriptioOIDCBackend'
            request.session['oidc_validated_at'] = time.time() - 1200
            request.session['oidc_id_token_expiration'] = time.time() - 10
            request.user = user
            return request

        parent = 'mozilla_django_oidc.middleware.SessionRefresh.process_request'
        metadata = {'authorization_endpoint': 'https://idp.example.com/auth'}
        with mock.patch(parent, return_value='redirect') as refresh, \
                mock.patch('accounts.oidc.get_provider_metadata', return_value=metadata):
            self.assertIsNone(middleware.process_request(oidc_request('/api/v1/transcriptions')))
            refresh.assert_not_called()
            self.assertEqual(middleware.process_request(oidc_request('/en/')), 'redirect')


class UploadQueueFailureTest(TestCase):
    def setUp(self):
        cache.clear()
        site = SiteSettings.get()
        site.api_enabled = True
        site.save()
        self.user = User.objects.create_user('up', 'up@example.com', 'pw')
        _key, plain = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {plain}'}

    def post(self):
        meta = {'device_id': 'd1', 'recording_id': 'r1', 'language': 'en'}
        return self.client.post('/api/v1/recordings', {
            'meta': json.dumps(meta),
            'audio': SimpleUploadedFile('rec.wav', make_wav_bytes(), content_type='audio/wav'),
        }, **self.auth)

    @mock.patch('core.api_v1.jobs.transcribe_audio')
    def test_broker_failure_drops_job_and_retry_queues_it(self, task):
        task.delay.side_effect = ConnectionError('broker down')
        resp = self.post()
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json(), {'error': 'queue unavailable'})
        self.assertEqual(resp['Retry-After'], '60')
        self.assertFalse(Transcription.objects.exists())
        self.assertFalse(MediaFile.objects.exists())

        task.delay.side_effect = None
        task.delay.return_value.id = 'task-1'
        resp = self.post()
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(Transcription.objects.get().celery_task_id, 'task-1')


class SearchHardeningTest(SearchTestBase):
    def test_superseded_summary_does_not_match(self):
        newer = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'completed', 'text': 'fresh wording'}, llm_provider='ollama')
        AIToolResult.objects.filter(pk=newer.pk).update(
            created_at=self.summary.created_at + timedelta(minutes=1))
        self.assertEqual(self.search(self.owner, q='confidential summary').json()['total'], 0)
        self.assertEqual(self.search(self.owner, q='fresh wording').json()['total'], 1)

    def test_unfinished_newer_summary_keeps_older_hit(self):
        newer = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'processing'}, llm_provider='ollama')
        AIToolResult.objects.filter(pk=newer.pk).update(
            created_at=self.summary.created_at + timedelta(minutes=1))
        data = self.search(self.owner, q='confidential summary').json()
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['items'][0]['matches'][0]['field'], 'summary')

    def test_speaker_with_escaped_quote(self):
        t = self.new(title='x8', text='nothing here', segments=[
            {'start': 0, 'end': 1, 'text': 'nothing here', 'speaker': 'Jane "JJ" Smith'}])
        data = self.search(self.owner, q='smith').json()
        self.assertEqual([i['id'] for i in data['items']], [str(t.pk)])

    def test_dates_out_of_range_are_400(self):
        for body in ({'to': '9999-12-31'}, {'from': '0001-01-01'}):
            resp = self.search(self.owner, q='x', **body)
            self.assertEqual(resp.status_code, 400)
        for params in ({'to': '9999-12-31'}, {'from': '0001-01-01'}):
            self.assertEqual(self.get(self.owner, **params).status_code, 400)

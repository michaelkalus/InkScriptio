"""POST /api/v1/recordings chooses the transcription method through core/transcription_policy.py."""
import json
import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import ApiKey
from core import transcription_policy as policy
from core.models import MediaFile, SiteSettings, Transcription
from core.tests.test_api_v1_jobs_upload import make_wav_bytes

TURBO = 'turbo'
SMALL = 'small'
PARAKEET = 'nvidia-parakeet'
DEEPGRAM = 'deepgram-nova3'
GOOGLE = 'google-stt'
OPENAI = 'openai-whisper'
LOCAL = Transcription.Strategy.LOCAL
CLOUD = Transcription.Strategy.CLOUD


class ApiV1UploadMethodTest(TestCase):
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
        self.missing = set()
        patcher = mock.patch(
            'core.transcription_policy.is_whisper_model_available',
            side_effect=lambda model: model not in self.missing)
        patcher.start()
        self.addCleanup(patcher.stop)
        task_patcher = mock.patch('core.api_v1.jobs.transcribe_audio')
        self.task = task_patcher.start()
        self.task.delay.return_value.id = 'task-1'
        self.addCleanup(task_patcher.stop)

        self.site = SiteSettings.get()
        self.site.api_enabled = True
        self.site.enabled_local_models = [TURBO, PARAKEET]
        self.site.enabled_cloud_models = [DEEPGRAM, GOOGLE]
        self.site.default_model = TURBO
        self.site.default_strategy = LOCAL
        self.site.secure_mode_transcription = False
        self.site.save()

        self.user = User.objects.create_user('methoduser', 'm@example.com', 'pw')
        self.set_profile(model=PARAKEET, strategy=LOCAL)
        self.key, plaintext = ApiKey.create_key(self.user, 'device')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {plaintext}'}

    def set_profile(self, model=None, strategy=None, secure=None):
        profile = self.user.profile
        if model is not None:
            profile.default_model = model
        if strategy is not None:
            profile.default_strategy = strategy
        if secure is not None:
            profile.secure_mode_transcription_user = secure
        profile.save()

    def post(self, meta=None):
        data = {'audio': SimpleUploadedFile('rec.wav', make_wav_bytes(), content_type='audio/wav')}
        if meta is not None:
            data['meta'] = json.dumps(meta)
        return self.client.post('/api/v1/recordings', data, **self.auth)

    def job(self, response):
        return Transcription.objects.get(pk=response.json()['job_id'])

    def assert_refused(self, response, detail):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'error': 'transcription method not allowed', 'detail': detail})
        self.assertFalse(MediaFile.objects.exists())
        self.assertFalse(Transcription.objects.exists())
        self.task.delay.assert_not_called()

    def test_upload_without_method_uses_user_default(self):
        response = self.post({'language': 'cs'})
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy), (PARAKEET, LOCAL))

    def test_upload_with_allowed_model_uses_it(self):
        response = self.post({'model': TURBO})
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))

        response = self.post({'model': DEEPGRAM, 'strategy': 'cloud'})
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy), (DEEPGRAM, CLOUD))

    def test_upload_with_disabled_model_is_400_and_stores_nothing(self):
        self.assert_refused(self.post({'model': SMALL}), 'model_not_allowed')

    def test_upload_unknown_strategy_is_400(self):
        self.assert_refused(self.post({'strategy': 'fast'}), 'unknown_strategy')

    def test_upload_stored_strategy_spellings_are_unknown_strategy(self):
        for strategy in (LOCAL, CLOUD):
            with self.subTest(strategy=strategy):
                self.assert_refused(self.post({'strategy': strategy}), 'unknown_strategy')
                self.assert_refused(
                    self.post({'model': DEEPGRAM if strategy == CLOUD else TURBO,
                               'strategy': strategy}),
                    'unknown_strategy')

    def test_refusal_code_differs_from_the_405_body(self):
        refused = self.post({'model': SMALL}).json()
        wrong_method = self.client.get('/api/v1/recordings', **self.auth).json()
        self.assertEqual(wrong_method, {'error': 'method not allowed'})
        self.assertNotEqual(refused['error'], wrong_method['error'])

    def test_upload_cloud_in_secure_mode_is_400(self):
        self.set_profile(secure=True)
        self.assert_refused(self.post({'model': DEEPGRAM}), 'secure_mode')
        self.assert_refused(self.post({'strategy': 'cloud'}), 'secure_mode')

    def test_upload_strategy_only_picks_default_or_first_model(self):
        response = self.post({'strategy': 'local'})
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy), (PARAKEET, LOCAL))

        response = self.post({'strategy': 'cloud'})
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        first_cloud = policy.allowed_methods(self.user)['cloud'][0]
        self.assertEqual((t.whisper_model, t.processing_strategy), (first_cloud, CLOUD))

    def test_upload_disabled_default_is_replaced_by_local(self):
        self.set_profile(model=SMALL, strategy=LOCAL)
        response = self.post()
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))

        self.set_profile(model=OPENAI, strategy=CLOUD)
        response = self.post()
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))

    def test_stored_cloud_default_in_secure_mode_uploads_with_a_local_model(self):
        self.set_profile(model=DEEPGRAM, strategy=CLOUD, secure=True)
        response = self.post({'language': 'cs'})
        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.json()['model'], response.json()['strategy']), (TURBO, 'local'))
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))

    def test_ephemeral_cloud_model_in_secure_mode_is_400(self):
        self.set_profile(secure=True)
        self.assert_refused(self.post({'ephemeral': True, 'model': DEEPGRAM}), 'secure_mode')

    def test_audit_reports_the_method(self):
        from accounts.models import AuditEvent

        self.post({'model': DEEPGRAM})
        self.set_profile(model=SMALL)
        self.post()
        events = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_UPLOAD)
        details = [{k: e.details[k] for k in ('model', 'strategy', 'replaced_default')}
                   for e in events]
        self.assertCountEqual(details, [
            {'model': DEEPGRAM, 'strategy': 'cloud', 'replaced_default': False},
            {'model': TURBO, 'strategy': 'local', 'replaced_default': True},
        ])

    def test_upload_non_string_method_fields_are_ignored(self):
        for meta in ({'model': 123}, {'strategy': ['cloud']}, {'model': None},
                     {'model': {'name': TURBO}, 'strategy': True}):
            response = self.post(meta)
            self.assertEqual(response.status_code, 201, meta)
            t = self.job(response)
            self.assertEqual((t.whisper_model, t.processing_strategy), (PARAKEET, LOCAL), meta)

    def test_201_reports_model_and_strategy(self):
        response = self.post({'model': DEEPGRAM})
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(set(data), {'job_id', 'status', 'model', 'strategy'})
        self.assertEqual(data['status'], 'queued')
        self.assertEqual((data['model'], data['strategy']), (DEEPGRAM, 'cloud'))

        data = self.post().json()
        self.assertEqual((data['model'], data['strategy']), (PARAKEET, 'local'))

    def test_replay_body_unchanged(self):
        meta = {'device_id': 'noter-01', 'recording_id': 'rec_1', 'model': TURBO}
        first = self.post(meta)
        self.assertEqual(first.status_code, 201)
        replay = self.post(meta)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json(), {'job_id': first.json()['job_id'], 'status': 'queued'})

    def test_replay_wins_over_a_now_disallowed_method(self):
        meta = {'device_id': 'noter-01', 'recording_id': 'rec_2', 'model': TURBO}
        first = self.post(meta)
        self.assertEqual(first.status_code, 201)
        self.site.enabled_local_models = [PARAKEET]
        self.site.save()
        replay = self.post(meta)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()['job_id'], first.json()['job_id'])
        self.assertEqual(Transcription.objects.count(), 1)

    def test_duplicate_body_unchanged(self):
        other_key, other_plain = ApiKey.create_key(self.user, 'other')
        meta = {'device_id': 'noter-01', 'recording_id': 'rec_3'}
        first = self.post(meta)
        response = self.client.post(
            '/api/v1/recordings',
            {'meta': json.dumps(dict(meta, model=SMALL)),
             'audio': SimpleUploadedFile('rec.wav', make_wav_bytes(), content_type='audio/wav')},
            HTTP_AUTHORIZATION=f'Bearer {other_plain}')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {'error': 'duplicate', 'job_id': first.json()['job_id']})

    def test_ephemeral_note_follows_the_same_policy(self):
        self.assert_refused(self.post({'ephemeral': True, 'model': SMALL}), 'model_not_allowed')

        response = self.post({'ephemeral': True, 'model': TURBO})
        self.assertEqual(response.status_code, 201)
        t = self.job(response)
        self.assertTrue(t.is_ephemeral)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))

        self.set_profile(model=SMALL)
        response = self.post({'ephemeral': True})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.job(response).whisper_model, TURBO)

    def test_legacy_request_without_method_fields_still_201(self):
        # The exact multipart request from user_manual/docs/user/api.md (curl -F ... ;type=application/json).
        boundary = 'legacyboundary'
        meta = '{"device_id":"noter-01","recording_id":"rec_0042","language":"cs","tags":["meeting"]}'
        body = (
            f'--{boundary}\r\n'
            'Content-Disposition: form-data; name="meta"\r\n'
            'Content-Type: application/json\r\n\r\n'
            f'{meta}\r\n'
            f'--{boundary}\r\n'
            'Content-Disposition: form-data; name="audio"; filename="recording.wav"\r\n'
            'Content-Type: audio/wav\r\n\r\n'
        ).encode() + make_wav_bytes() + f'\r\n--{boundary}--\r\n'.encode()
        response = self.client.post(
            '/api/v1/recordings', body,
            content_type=f'multipart/form-data; boundary={boundary}', **self.auth)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['status'], 'queued')
        t = self.job(response)
        self.assertEqual((t.whisper_model, t.processing_strategy, t.language), (PARAKEET, LOCAL, 'cs'))
        self.assertEqual(t.api_upload_key, 'noter-01:rec_0042')

    def test_no_allowed_local_model_is_400_none_available(self):
        self.missing = {TURBO, PARAKEET}
        response = self.post()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'error': 'no transcription method available'})
        self.assertFalse(MediaFile.objects.exists())
        self.assertFalse(Transcription.objects.exists())
        self.task.delay.assert_not_called()

    def test_default_model_without_the_language_keeps_the_old_body(self):
        self.site.enabled_transcription_languages = ['cs', 'en', 'ja']
        self.site.save()
        response = self.post({'language': 'ja'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(), {'error': 'The default model does not support the language "ja"'})
        self.assertFalse(MediaFile.objects.exists())
        self.assertFalse(Transcription.objects.exists())

    def test_explicit_model_without_the_language_is_method_not_allowed(self):
        self.site.enabled_transcription_languages = ['cs', 'en', 'ja']
        self.site.save()
        self.assert_refused(self.post({'language': 'ja', 'model': PARAKEET}), 'language_unsupported')

"""The web upload paths decide the transcription method through core/transcription_policy.py."""
import os
import shutil
import struct
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import AuditEvent
from core import languages as transcription_languages
from core.models import LiveSession, MediaFile, SiteSettings, Tag, Transcription
from core.transcription_policy import MethodNotAllowed, allowed_methods, resolve_method
from core.upload_defaults import resolve_quick_upload_defaults

TURBO = 'turbo'
SMALL = 'small'
PARAKEET = 'nvidia-parakeet'
DEEPGRAM = 'deepgram-nova3'
GOOGLE = 'google-stt'
OPENAI = 'openai-whisper'
LOCAL = Transcription.Strategy.LOCAL
CLOUD = Transcription.Strategy.CLOUD
IN_PROGRESS = {'error': 'This file is still being processed. Try again in a moment.'}
NO_LOCAL_MODEL_CS = ('The selected model does not support Czech. '
                     'Choose another model or language.')


def wav_bytes():
    data = b'\x00\x00' * 800
    header = b'RIFF' + struct.pack('<I', 36 + len(data)) + b'WAVEfmt ' + struct.pack(
        '<IHHIIHH', 16, 1, 1, 8000, 16000, 2, 16) + b'data' + struct.pack('<I', len(data))
    return header + data


class PolicyWebBase(TestCase):
    def setUp(self):
        cache.clear()  # the recording upload is rate limited per user
        self.missing = set()
        patcher = mock.patch(
            'core.transcription_policy.is_whisper_model_available',
            side_effect=lambda model: model not in self.missing)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.site = SiteSettings.get()
        self.site.enabled_local_models = [TURBO, PARAKEET]
        self.site.enabled_cloud_models = [DEEPGRAM, GOOGLE]
        self.site.default_model = TURBO
        self.site.default_strategy = LOCAL
        self.site.secure_mode_transcription = False
        self.site.save()

        self.user = User.objects.create_user('pw', 'pw@example.com', 'pw-web-1')
        self.client.login(username='pw', password='pw-web-1')
        self.set_profile(model=PARAKEET, strategy=LOCAL)

    def set_profile(self, model=None, strategy=None, secure=None):
        profile = self.user.profile
        if model is not None:
            profile.default_model = model
        if strategy is not None:
            profile.default_strategy = strategy
        if secure is not None:
            profile.secure_mode_transcription_user = secure
        profile.save()

    def post_upload(self, model, strategy, language='cs'):
        with mock.patch('core.views.magic.from_buffer', return_value='audio/mpeg'), \
                mock.patch('core.tasks.transcribe_audio.delay', return_value=mock.MagicMock(id='t1')):
            return self.client.post(reverse('core:upload'), {
                'file': SimpleUploadedFile('u.wav', wav_bytes(), content_type='audio/wav'),
                'language': language, 'processing_strategy': strategy, 'whisper_model': model,
            }, HTTP_HX_REQUEST='true')

    def post_create(self, model, strategy, language='cs'):
        media = MediaFile.objects.create(
            owner=self.user, file='f.mp3', original_filename='f.mp3', mime_type='audio/mpeg',
            file_size=10, duration_seconds=5)
        with mock.patch('core.tasks.transcribe_audio.delay', return_value=mock.MagicMock(id='t1')):
            return self.client.post(
                reverse('core:file_create_transcription', kwargs={'pk': media.pk}),
                {'strategy': strategy, 'model': model, 'language': language})

    def post_recording(self, dispatch_error=None, **extra):
        data = {'audio': SimpleUploadedFile('r.wav', wav_bytes(), content_type='audio/wav'),
                'language': 'cs', 'mode': 'record'}
        data.update(extra)
        with mock.patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                mock.patch('core.tasks.transcribe_audio.delay', return_value=mock.MagicMock(id='t1'),
                           side_effect=dispatch_error) as self.batch_task, \
                mock.patch('core.tasks.post_process_live_recording.delay',
                           return_value=mock.MagicMock(id='t2'),
                           side_effect=dispatch_error) as self.live_task:
            return self.client.post(reverse('core:record_upload'), data)


class UploadViewTest(PolicyWebBase):
    def test_upload_rejects_disabled_model_as_before(self):
        resp = self.post_upload(SMALL, LOCAL)
        self.assertContains(
            resp, 'Model small is not available for the selected processing strategy.')
        resp = self.post_upload(OPENAI, CLOUD)
        self.assertContains(
            resp, 'Model openai-whisper is not available for the selected processing strategy.')
        self.missing.add(TURBO)
        resp = self.post_upload(TURBO, LOCAL)
        self.assertContains(resp, 'Model &quot;turbo&quot; is not available.')
        self.assertFalse(Transcription.objects.exists())

    def test_upload_accepts_allowed_method(self):
        resp = self.post_upload(DEEPGRAM, CLOUD)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('HX-Redirect', resp)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (DEEPGRAM, CLOUD))


class CreateFromFileTest(PolicyWebBase):
    def test_create_from_file_rejects_cloud_in_secure_mode_as_before(self):
        self.set_profile(secure=True)
        resp = self.post_create(DEEPGRAM, CLOUD)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.content.decode(), 'Cloud processing is disabled in secure mode')
        self.assertFalse(Transcription.objects.exists())

    def test_create_from_file_secure_mode_cloud_is_403_for_any_model(self):
        self.set_profile(secure=True)
        for strategy in (CLOUD, 'cloud'):
            for model in ('no-such-model', TURBO):
                with self.subTest(strategy=strategy, model=model):
                    resp = self.post_create(model, strategy)
                    self.assertEqual(resp.status_code, 403)
                    self.assertEqual(resp.content.decode(),
                                     'Cloud processing is disabled in secure mode')
        self.assertFalse(Transcription.objects.exists())

    def test_create_from_file_rejects_disabled_model_as_before(self):
        resp = self.post_create(SMALL, LOCAL)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.content.decode(), 'Model small is not available')

    def test_create_from_file_refuses_unknown_strategy(self):
        resp = self.post_create(DEEPGRAM, 'bogus')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.content.decode(), 'Model deepgram-nova3 is not available')
        self.assertFalse(Transcription.objects.exists())

    def test_create_from_file_refuses_missing_local_model(self):
        self.missing.add(TURBO)
        resp = self.post_create(TURBO, LOCAL)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.content.decode(), 'Model turbo is not available')
        self.assertFalse(Transcription.objects.exists())

    def test_create_from_file_keeps_language_check(self):
        resp = self.post_create(TURBO, LOCAL, language='xx')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.content.decode(), 'Language xx is not available')

    def test_create_from_file_accepts_allowed_method(self):
        resp = self.post_create(GOOGLE, CLOUD)
        self.assertEqual(resp.status_code, 302)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (GOOGLE, CLOUD))


class RecordUploadTest(PolicyWebBase):
    def test_record_only_upload_replaces_disabled_default_with_local(self):
        self.set_profile(model=SMALL, strategy=LOCAL)
        resp = self.post_recording()
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))
        self.assertEqual(LiveSession.objects.get(owner=self.user).model_name, TURBO)

    def test_record_only_upload_with_default_lacking_the_language_uses_another_local_model(self):
        # Default Parakeet is allowed but has no Japanese; Turbo has.
        self.site.enabled_transcription_languages = ['cs', 'en', 'ja']
        self.site.save()
        resp = self.post_recording(language='ja')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(MediaFile.objects.filter(owner=self.user, source='recording').exists())
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy, t.language), (TURBO, LOCAL, 'ja'))
        self.assertTrue(transcription_languages.model_supports(t.whisper_model, 'ja'))

    def test_record_only_upload_audits_a_replaced_default(self):
        self.set_profile(model=SMALL, strategy=LOCAL)
        self.post_recording()
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertIs(event.details['replaced_default'], True)

    def test_record_only_upload_audits_nothing_extra_for_kept_default(self):
        self.post_recording()
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertNotIn('replaced_default', event.details)

    def test_record_only_upload_keeps_allowed_default(self):
        self.set_profile(model=DEEPGRAM, strategy=CLOUD)
        resp = self.post_recording()
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (DEEPGRAM, CLOUD))

    def test_record_only_upload_refuses_when_nothing_available(self):
        self.set_profile(model=SMALL, strategy=LOCAL)
        self.missing.update({TURBO, PARAKEET})
        resp = self.post_recording()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {'error': NO_LOCAL_MODEL_CS})
        self.assertFalse(Transcription.objects.exists())
        self.assertFalse(LiveSession.objects.exists())

    def test_live_session_upload_keeps_its_stored_method(self):
        # An allowed stored method keeps the live text (diarization only).
        self.set_profile(model=SMALL, strategy=LOCAL)
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=CLOUD, model_name=DEEPGRAM,
            language='en', streaming_segments=[{'text': 'Hi.', 'start': 0.0, 'end': 1.0}])
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy, t.language, t.text),
                         (DEEPGRAM, CLOUD, 'en', 'Hi.'))

    def test_live_session_upload_with_a_refused_method_drops_the_live_text(self):
        # A stored method that is no longer allowed: the live text is dropped and the
        # whole recording goes to an allowed local model (never a 403 that loses it).
        self.set_profile(model=SMALL, strategy=LOCAL)
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=CLOUD, model_name=OPENAI,
            language='en', streaming_segments=[{'text': 'Hi.', 'start': 0.0, 'end': 1.0}])
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.batch_task.assert_called_once()
        self.live_task.assert_not_called()
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))
        self.assertEqual((t.text, t.segments, t.status), ('', [], 'pending'))

    def test_live_session_upload_in_secure_mode_goes_local(self):
        # Secure mode refuses the cloud session's method: batch with a local model.
        self.set_profile(secure=True)
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=CLOUD, model_name=DEEPGRAM, language='cs',
            streaming_segments=[{'text': 'Hi.', 'start': 0.0, 'end': 1.0}])
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.batch_task.assert_called_once()
        self.live_task.assert_not_called()
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (PARAKEET, LOCAL))
        self.assertEqual((t.segments, t.status), ([], 'pending'))

    def test_repeated_live_session_upload_returns_the_stored_recording(self):
        # A browser retry after a lost response gets the first answer again.
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs')
        first = self.post_recording(session_id=str(session.id))
        self.assertEqual(first.status_code, 200, first.content)
        self.batch_task.assert_called_once()
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json(), first.json())
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(resp.json()['transcription_id'], str(t.pk))
        self.assertEqual(MediaFile.objects.filter(owner=self.user).count(), 1)
        self.batch_task.assert_not_called()
        self.live_task.assert_not_called()
        self.assertEqual(
            AuditEvent.objects.filter(event_type=AuditEvent.EventType.UPLOAD_FILE).count(), 1)

    def test_live_session_upload_dispatch_failure_keeps_the_session_for_a_retry(self):
        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        segments = [{'text': 'Hi.', 'start': 0.0, 'end': 1.0}]
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs',
            streaming_segments=segments, audio_duration_seconds=42)
        Tag.objects.create(name='keep', owner=self.user)
        with override_settings(MEDIA_ROOT=media_root), \
                self.assertLogs('core.views', 'ERROR') as logs, \
                self.assertLogs('django.request', 'ERROR'):
            resp = self.post_recording(session_id=str(session.id),
                                       dispatch_error=OSError('broker down'),
                                       pending_flag_timestamps='[0.5]', tags='keep, fresh')
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json(),
                         {'error': 'The transcription could not be queued. Try again in a moment.'})
        self.assertFalse(Transcription.objects.exists())
        self.assertFalse(MediaFile.objects.exists())
        stored = [name for _dir, _dirs, names in os.walk(media_root) for name in names]
        self.assertEqual(stored, [])
        # Tags created by the failed request go; an existing tag stays.
        self.assertEqual(list(Tag.objects.filter(owner=self.user).values_list('name', flat=True)),
                         ['keep'])
        # The log line names ids and the exception class, never its message.
        self.assertIn('OSError', logs.output[0])
        self.assertNotIn('broker down', logs.output[0])
        self.assertIsNone(logs.records[0].exc_info)
        session.refresh_from_db()
        self.assertIsNone(session.transcription_id)
        self.assertEqual(session.status, 'stopped')
        # Exact rollback: no flag from the failed request, the earlier duration.
        self.assertEqual(session.streaming_segments, [{'text': 'Hi.', 'start': 0.0, 'end': 1.0}])
        self.assertEqual(session.audio_duration_seconds, 42)
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.UPLOAD_FILE).exists())

        with override_settings(MEDIA_ROOT=media_root):
            retry = self.post_recording(session_id=str(session.id))
        self.assertEqual(retry.status_code, 200, retry.content)
        self.live_task.assert_called_once()
        session.refresh_from_db()
        self.assertEqual(str(session.transcription_id), retry.json()['transcription_id'])

    def test_live_session_upload_while_another_holds_the_claim_is_409(self):
        session = LiveSession.objects.create(
            owner=self.user, status='uploading', strategy=LOCAL, model_name=TURBO, language='cs')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json(), IN_PROGRESS)
        self.assertFalse(MediaFile.objects.exists())
        self.batch_task.assert_not_called()
        session.refresh_from_db()
        self.assertEqual(session.status, 'uploading')

    def test_live_session_upload_linked_but_not_dispatched_is_409(self):
        # The first request linked its transcription but has not queued it yet:
        # no 200 for a row its rollback may still delete.
        media = MediaFile.objects.create(
            owner=self.user, file='r.webm', original_filename='r.webm', mime_type='audio/webm',
            file_size=10)
        first = Transcription.objects.create(
            owner=self.user, media_file=media, whisper_model=TURBO, processing_strategy=LOCAL)
        session = LiveSession.objects.create(
            owner=self.user, status='uploading', strategy=LOCAL, model_name=TURBO, language='cs',
            transcription=first)
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json(), IN_PROGRESS)
        self.assertEqual(MediaFile.objects.count(), 1)
        self.batch_task.assert_not_called()

    def test_live_session_upload_overlapping_the_first_dispatch_is_409(self):
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs')
        inner = {}

        def second_request(*_args, **_kwargs):
            inner['resp'] = self.client.post(reverse('core:record_upload'), {
                'audio': SimpleUploadedFile('r.wav', wav_bytes(), content_type='audio/wav'),
                'language': 'cs', 'mode': 'record', 'session_id': str(session.id)})
            return mock.MagicMock(id='t1')

        with mock.patch('core.views.magic.from_buffer', return_value='audio/webm'), \
                mock.patch('core.tasks.transcribe_audio.delay', side_effect=second_request) as task:
            first = self.client.post(reverse('core:record_upload'), {
                'audio': SimpleUploadedFile('r.wav', wav_bytes(), content_type='audio/wav'),
                'language': 'cs', 'mode': 'record', 'session_id': str(session.id)})
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(inner['resp'].status_code, 409)
        self.assertEqual(inner['resp'].json(), IN_PROGRESS)
        task.assert_called_once()
        self.assertEqual(Transcription.objects.count(), 1)
        self.assertEqual(MediaFile.objects.count(), 1)
        # Once the first request finished, a replay gets its answer.
        replay = self.post_recording(session_id=str(session.id))
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json(), first.json())

    def test_live_session_claimed_by_another_request_after_the_precheck_is_409(self):
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs')

        def other_request_claims(*_args, **_kwargs):
            LiveSession.objects.filter(pk=session.pk).update(status='uploading')

        with mock.patch('core.views.check_method', side_effect=other_request_claims):
            resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json(), IN_PROGRESS)
        self.assertFalse(MediaFile.objects.exists())
        self.batch_task.assert_not_called()

    def test_failed_dispatch_does_not_unlink_a_foreign_transcription(self):
        segments = [{'text': 'Hi.', 'start': 0.0, 'end': 1.0}]
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs',
            streaming_segments=segments)
        foreign_media = MediaFile.objects.create(
            owner=self.user, file='other.webm', original_filename='other.webm',
            mime_type='audio/webm', file_size=10)
        foreign = Transcription.objects.create(
            owner=self.user, media_file=foreign_media, whisper_model=TURBO,
            processing_strategy=LOCAL, celery_task_id='other-task')

        def taken_over_then_broker_down(*_args, **_kwargs):
            LiveSession.objects.filter(pk=session.pk).update(
                transcription=foreign, streaming_segments=[{'text': 'Other.'}])
            raise OSError('broker down')

        with self.assertLogs('core.views', 'ERROR'), \
                self.assertLogs('django.request', 'ERROR'):
            resp = self.post_recording(session_id=str(session.id),
                                       dispatch_error=taken_over_then_broker_down)
        self.assertEqual(resp.status_code, 503)
        session.refresh_from_db()
        self.assertEqual(session.transcription_id, foreign.pk)
        self.assertEqual(session.streaming_segments, [{'text': 'Other.'}])
        self.assertEqual(list(Transcription.objects.values_list('pk', flat=True)), [foreign.pk])
        self.assertEqual(list(MediaFile.objects.values_list('pk', flat=True)), [foreign_media.pk])

    def change_at_claim(self, change):
        """Patch the claim read so the state changes between pre-check and claim."""
        original = LiveSession.objects.select_for_update
        self.claim_reached = False

        def change_then_lock(*args, **kwargs):
            self.claim_reached = True
            change()
            return original(*args, **kwargs)

        return mock.patch.object(LiveSession.objects, 'select_for_update',
                                 side_effect=change_then_lock)

    def live_session(self, model=TURBO):
        return LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=model, language='cs',
            streaming_segments=[{'text': 'Hi.', 'start': 0.0, 'end': 1.0}])

    def test_method_is_decided_from_the_claimed_row(self):
        # The pre-check allows the stored model (live path); between pre-check and
        # claim the administrator disables it, so the decision after the claim takes
        # the batch path with an allowed local model.
        session = self.live_session()

        def disable_turbo():
            site = SiteSettings.get()
            site.enabled_local_models = [PARAKEET]
            site.save()

        with self.change_at_claim(disable_turbo):
            resp = self.post_recording(session_id=str(session.id))
        self.assertTrue(self.claim_reached)
        self.assertEqual(resp.status_code, 200, resp.content)
        self.batch_task.assert_called_once()
        self.live_task.assert_not_called()
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy, t.segments), (PARAKEET, LOCAL, []))
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertIs(event.details['replaced_default'], True)

    def test_refusal_decided_from_the_claimed_row_releases_the_claim(self):
        session = self.live_session()
        with self.change_at_claim(lambda: self.missing.update({TURBO, PARAKEET})):
            resp = self.post_recording(session_id=str(session.id))
        self.assertTrue(self.claim_reached)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {'error': NO_LOCAL_MODEL_CS})
        self.assertFalse(MediaFile.objects.exists())
        self.batch_task.assert_not_called()
        self.live_task.assert_not_called()
        session.refresh_from_db()
        self.assertEqual(session.status, 'stopped')

    def test_error_in_the_decision_after_the_claim_releases_it(self):
        # C5: an exception in the second decision must not leave the row 'uploading'.
        from django.db import DatabaseError
        from core import views
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs')
        real = views.check_method
        calls = []

        def second_call_fails(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise DatabaseError('down')
            return real(*args, **kwargs)

        with mock.patch('core.views.check_method', side_effect=second_call_fails), \
                self.assertRaises(DatabaseError):
            self.post_recording(session_id=str(session.id))
        self.assertEqual(len(calls), 2)
        session.refresh_from_db()
        self.assertEqual(session.status, 'stopped')
        self.assertFalse(MediaFile.objects.exists())
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.batch_task.assert_called_once()

    def test_live_text_of_a_local_session_needs_the_loaded_model(self):
        # C9a: whisperx-large-v3 live text was made by large-v3; with large-v3 not
        # allowed the live text is dropped and the stored key runs in batch.
        self.site.enabled_local_models = [TURBO, PARAKEET, 'whisperx-large-v3']
        self.site.save()
        session = self.live_session(model='whisperx-large-v3')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.batch_task.assert_called_once()
        self.live_task.assert_not_called()
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy, t.segments),
                         ('whisperx-large-v3', LOCAL, []))

    def test_live_text_kept_when_both_models_allowed(self):
        self.site.enabled_local_models = [TURBO, 'whisperx-large-v3', 'large-v3']
        self.site.save()
        session = self.live_session(model='whisperx-large-v3')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.live_task.assert_called_once()
        self.batch_task.assert_not_called()

    def test_decision_reads_the_profile_fresh(self):
        # C9b: secure mode switched on while the request runs (after the middleware
        # loaded the profile) still decides.
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=CLOUD, model_name=DEEPGRAM, language='cs',
            streaming_segments=[{'text': 'Hi.', 'start': 0.0, 'end': 1.0}])
        from core.models import UserProfile

        def secure_now(*_args, **_kwargs):
            UserProfile.objects.filter(user=self.user).update(secure_mode_transcription_user=True)
            return 'audio/webm'

        data = {'audio': SimpleUploadedFile('r.wav', wav_bytes(), content_type='audio/wav'),
                'language': 'cs', 'mode': 'live', 'session_id': str(session.id)}
        with mock.patch('core.views.magic.from_buffer', side_effect=secure_now), \
                mock.patch('core.tasks.transcribe_audio.delay',
                           return_value=mock.MagicMock(id='t1')) as batch, \
                mock.patch('core.tasks.post_process_live_recording.delay',
                           return_value=mock.MagicMock(id='t2')) as live:
            resp = self.client.post(reverse('core:record_upload'), data)
        self.assertEqual(resp.status_code, 200, resp.content)
        batch.assert_called_once()
        live.assert_not_called()
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(t.processing_strategy, LOCAL)

    def test_record_upload_without_session_honours_a_local_selection(self):
        # C2: the page selected local; the upload has no session id (the socket never
        # connected). The user's cloud default must not be used.
        self.set_profile(model=DEEPGRAM, strategy=CLOUD)
        resp = self.post_recording(strategy='local_secure')
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (TURBO, LOCAL))

    def test_record_upload_without_selection_keeps_the_defaults(self):
        self.set_profile(model=DEEPGRAM, strategy=CLOUD)
        resp = self.post_recording(strategy='cloud_fast')
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (DEEPGRAM, CLOUD))

    def test_record_upload_audit_normalises_mode(self):
        # C13
        self.post_recording(mode='<made up>')
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertEqual(event.details['mode'], 'unknown')
        cache.clear()
        AuditEvent.objects.all().delete()
        self.post_recording(mode='record_only')
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertEqual(event.details['mode'], 'record_only')

    def test_dispatch_rollback_never_restores_an_active_session(self):
        # The browser uploaded before the consumer stored 'stopped'. The consumer's
        # conditional write cannot touch the claimed row, so the rollback itself
        # must end it 'stopped', never back to 'active'.
        session = LiveSession.objects.create(
            owner=self.user, status='active', strategy=LOCAL, model_name=TURBO, language='cs',
            streaming_segments=[{'text': 'Hi.', 'start': 0.0, 'end': 1.0}])

        with self.assertLogs('core.views', 'ERROR'), \
                self.assertLogs('django.request', 'ERROR'):
            resp = self.post_recording(session_id=str(session.id),
                                       dispatch_error=OSError('broker down'))
        self.assertEqual(resp.status_code, 503)
        session.refresh_from_db()
        self.assertIsNone(session.transcription_id)
        self.assertEqual(session.status, 'stopped')
        retry = self.post_recording(session_id=str(session.id))
        self.assertEqual(retry.status_code, 200, retry.content)

    def test_released_claim_never_restores_an_active_session(self):
        # R3-1: an upload claims an 'active' row and fails after the claim. Releasing
        # it as 'active' would leave a row no consumer stops again (4005, a live slot).
        session = LiveSession.objects.create(
            owner=self.user, status='active', strategy=LOCAL, model_name=TURBO, language='cs')
        with mock.patch('core.views.MediaFile.objects.create', side_effect=RuntimeError('disk')), \
                self.assertRaises(RuntimeError):
            self.post_recording(session_id=str(session.id))
        session.refresh_from_db()
        self.assertEqual(session.status, 'stopped')
        self.assertFalse(LiveSession.objects.filter(owner=self.user, status='active').exists())
        retry = self.post_recording(session_id=str(session.id))
        self.assertEqual(retry.status_code, 200, retry.content)
        self.batch_task.assert_called_once()

    def test_refusal_after_the_claim_never_restores_an_active_session(self):
        session = LiveSession.objects.create(
            owner=self.user, status='active', strategy=LOCAL, model_name=TURBO, language='cs')
        with self.change_at_claim(lambda: self.missing.update({TURBO, PARAKEET})):
            resp = self.post_recording(session_id=str(session.id))
        self.assertTrue(self.claim_reached)
        self.assertEqual(resp.status_code, 400)
        session.refresh_from_db()
        self.assertEqual(session.status, 'stopped')

    def test_error_after_the_claim_releases_it(self):
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs')
        with mock.patch('core.views.MediaFile.objects.create', side_effect=RuntimeError('disk')), \
                self.assertLogs('django.request', 'ERROR'), \
                self.assertRaises(RuntimeError):
            self.post_recording(session_id=str(session.id))
        session.refresh_from_db()
        self.assertEqual(session.status, 'stopped')
        self.assertIsNone(session.transcription_id)
        retry = self.post_recording(session_id=str(session.id))
        self.assertEqual(retry.status_code, 200, retry.content)

    def test_record_only_upload_dispatch_failure_leaves_nothing_behind(self):
        with self.assertLogs('core.views', 'ERROR'), \
                self.assertLogs('django.request', 'ERROR'):
            resp = self.post_recording(dispatch_error=OSError('broker down'))
        self.assertEqual(resp.status_code, 503)
        self.assertFalse(Transcription.objects.exists())
        self.assertFalse(MediaFile.objects.exists())
        self.assertFalse(LiveSession.objects.exists())

    def test_live_session_without_segments_and_disallowed_model_falls_back_to_local(self):
        # Deepgram is enabled for live transcription only, not for batch jobs.
        self.site.enabled_cloud_models = [GOOGLE]
        self.site.enabled_live_cloud_models = [DEEPGRAM]
        self.site.save()
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=CLOUD, model_name=DEEPGRAM, language='cs')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(t.processing_strategy, LOCAL)
        self.assertIn(t.whisper_model, allowed_methods(self.user)['local'])
        self.assertEqual((t.whisper_model, t.language), (PARAKEET, 'cs'))
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertIs(event.details['replaced_default'], True)

    def test_live_session_without_segments_in_secure_mode_falls_back_to_local(self):
        self.set_profile(secure=True)
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=CLOUD, model_name=DEEPGRAM, language='cs')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy), (PARAKEET, LOCAL))

    def test_live_session_local_method_never_falls_back_to_cloud(self):
        # The user's default is an allowed cloud model; the session stored a local
        # model that has been disabled since.
        self.set_profile(model=DEEPGRAM, strategy=CLOUD)
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=SMALL, language='cs')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual(t.processing_strategy, LOCAL)
        self.assertIn(t.whisper_model, allowed_methods(self.user)['local'])
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertIs(event.details['replaced_default'], True)

    def test_live_session_without_segments_and_allowed_method_keeps_it(self):
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=CLOUD, model_name=DEEPGRAM, language='en')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 200, resp.content)
        t = Transcription.objects.get(owner=self.user)
        self.assertEqual((t.whisper_model, t.processing_strategy, t.language),
                         (DEEPGRAM, CLOUD, 'en'))
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.UPLOAD_FILE)
        self.assertNotIn('replaced_default', event.details)

    def test_live_session_without_segments_and_nothing_available_is_refused(self):
        self.set_profile(model=SMALL, strategy=LOCAL)
        self.missing.update({TURBO, PARAKEET})
        session = LiveSession.objects.create(
            owner=self.user, status='stopped', strategy=LOCAL, model_name=TURBO, language='cs')
        resp = self.post_recording(session_id=str(session.id))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {'error': NO_LOCAL_MODEL_CS})
        self.assertFalse(Transcription.objects.exists())
        self.assertFalse(MediaFile.objects.exists())


class QuickUploadDefaultsTest(PolicyWebBase):
    def reason(self):
        return resolve_quick_upload_defaults(self.user)['reason']

    def test_quick_upload_defaults_reasons_unchanged(self):
        self.assertTrue(resolve_quick_upload_defaults(self.user)['ok'])

        self.set_profile(model=DEEPGRAM, strategy=CLOUD)
        self.assertEqual(self.reason(), 'cloud')

        self.set_profile(model=SMALL, strategy=LOCAL)
        self.assertEqual(self.reason(), 'model_not_allowed')

        self.set_profile(model=TURBO)
        self.missing.add(TURBO)
        self.assertEqual(self.reason(), 'model_missing')
        self.missing.clear()

        with mock.patch('core.upload_defaults.transcription_languages.is_enabled',
                        return_value=False):
            self.assertEqual(self.reason(), 'language_disabled')
        with mock.patch('core.upload_defaults.transcription_languages.model_supports',
                        return_value=False):
            self.assertEqual(self.reason(), 'language_unsupported')

    def test_quick_upload_never_replaces_a_cloud_default(self):
        self.set_profile(model=DEEPGRAM, strategy=CLOUD)
        result = resolve_quick_upload_defaults(self.user)
        self.assertFalse(result['ok'])
        self.assertEqual((result['model'], result['strategy']), (DEEPGRAM, CLOUD))


class WebUploadFormAndPolicyAgreeTest(PolicyWebBase):
    """The web upload form and resolve_method accept or refuse the same model and strategy.

    The API view is driven end to end in test_api_v1_jobs_method.py.

    This proves agreement on model and strategy only. Whether a language is
    enabled in Site Settings is checked by the web form itself, not by the policy;
    every language in the table is enabled.
    """
    # The text the web shows for each policy reason. In secure mode the form offers
    # no cloud strategy, so the form refuses the choice itself.
    WEB_TEXT = {
        'secure_mode': 'Select a valid choice. cloud_fast is not one of the available choices.',
        'model_missing': 'is not available. Available models:',
        'language_unsupported': 'does not support',
    }
    DEFAULT_WEB_TEXT = 'is not available for the selected processing strategy.'

    # (secure, model, strategy, language)
    ROWS = [
        (False, TURBO, LOCAL, 'cs'),
        (False, PARAKEET, LOCAL, 'en'),
        (False, SMALL, LOCAL, 'cs'),
        (False, 'missing', LOCAL, 'cs'),
        (False, DEEPGRAM, CLOUD, 'cs'),
        (False, GOOGLE, CLOUD, 'en'),
        (False, OPENAI, CLOUD, 'cs'),
        (False, DEEPGRAM, LOCAL, 'cs'),
        (False, TURBO, CLOUD, 'cs'),
        (True, TURBO, LOCAL, 'cs'),
        (True, DEEPGRAM, CLOUD, 'cs'),
    ]

    def test_web_upload_form_and_policy_agree(self):
        for secure, model, strategy, language in self.ROWS:
            with self.subTest(secure=secure, model=model, strategy=strategy):
                Transcription.objects.all().delete()
                self.set_profile(secure=secure)
                self.missing = {PARAKEET} if model == 'missing' else set()
                real_model = PARAKEET if model == 'missing' else model
                reason = None
                try:
                    resolve_method(self.user, real_model, strategy, language)
                except MethodNotAllowed as exc:
                    reason = exc.reason
                policy_ok = reason is None
                resp = self.post_upload(real_model, strategy, language)
                web_ok = Transcription.objects.filter(owner=self.user).exists()
                self.assertEqual(web_ok, policy_ok)
                if not web_ok:
                    self.assertContains(resp, self.WEB_TEXT.get(reason, self.DEFAULT_WEB_TEXT))

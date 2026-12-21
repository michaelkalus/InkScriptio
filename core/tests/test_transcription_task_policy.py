"""The worker re-checks the method policy before a queued job runs."""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from core import tasks
from core.models import MediaFile, SiteSettings, Transcription, TranscriptionLog

DEEPGRAM = 'deepgram-nova3'
GOOGLE = 'google-stt'
CLOUD = Transcription.Strategy.CLOUD
LOCAL = Transcription.Strategy.LOCAL
TURBO = 'turbo'
SMALL = 'small'


class CloudJobPolicyTest(TestCase):
    def setUp(self):
        patcher = mock.patch(
            'core.transcription_policy.is_whisper_model_available', return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.site = SiteSettings.get()
        self.site.enabled_local_models = ['turbo']
        self.site.enabled_cloud_models = [DEEPGRAM, GOOGLE]
        self.site.secure_mode_transcription = False
        self.site.save()

        self.user = User.objects.create_user('worker', 'worker@example.com', 'pw')

    def make_job(self, owner=True):
        media = MediaFile.objects.create(
            owner=self.user, file='job.mp3', original_filename='job.mp3',
            mime_type='audio/mpeg', file_size=10, duration_seconds=5)
        return Transcription.objects.create(
            owner=self.user if owner else None, media_file=media, whisper_model=DEEPGRAM,
            processing_strategy=CLOUD, notify_on_completion=True)

    def run_cloud_task(self, transcription):
        task_self = mock.MagicMock()
        task_self.request.id = 'task-1'
        with mock.patch('core.cloud_utils.transcribe_deepgram',
                        return_value=('hello', [{'start': 0.0, 'end': 1.0, 'text': 'hello'}])
                        ) as provider, \
                mock.patch('core.notifications.send_notification_email.delay') as email:
            tasks.transcribe_audio_logic(task_self, str(transcription.id), force_cloud=True)
        transcription.refresh_from_db()
        return provider, email

    def assert_failed(self, transcription, provider, email, message):
        provider.assert_not_called()
        self.assertEqual(transcription.status, Transcription.Status.FAILED)
        self.assertEqual(transcription.error_message, message)
        self.assertEqual(
            TranscriptionLog.objects.get(user=self.user).status, 'failed')
        email.assert_called_once()
        self.assertEqual(email.call_args.args[0], 'transcription_failed')
        self.assertEqual(email.call_args.args[2]['error_message'], message)

    def test_cloud_job_fails_when_secure_mode_was_enabled_after_queueing(self):
        t = self.make_job()
        profile = self.user.profile
        profile.secure_mode_transcription_user = True
        profile.save()
        provider, email = self.run_cloud_task(t)
        self.assert_failed(t, provider, email,
                           'Cloud processing is no longer allowed for this account.')

    def test_cloud_job_fails_when_model_was_disabled_after_queueing(self):
        t = self.make_job()
        self.site.enabled_cloud_models = [GOOGLE]
        self.site.save()
        provider, email = self.run_cloud_task(t)
        self.assert_failed(t, provider, email, 'This cloud model is no longer enabled.')

    def test_allowed_cloud_job_still_reaches_the_provider(self):
        t = self.make_job()
        provider, email = self.run_cloud_task(t)
        provider.assert_called_once()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, 'hello')
        self.assertEqual(email.call_args.args[0], 'transcription_completed')

    def test_ownerless_cloud_job_uses_the_media_owner(self):
        # Transcription.owner is nullable; the media file's owner is checked instead.
        t = self.make_job(owner=False)
        self.site.enabled_cloud_models = [GOOGLE]
        self.site.save()
        provider, _email = self.run_cloud_task(t)
        provider.assert_not_called()
        self.assertEqual(t.status, Transcription.Status.FAILED)
        self.assertEqual(t.error_message, 'This cloud model is no longer enabled.')

        t = self.make_job(owner=False)
        self.site.enabled_cloud_models = [DEEPGRAM]
        self.site.save()
        profile = self.user.profile
        profile.secure_mode_transcription_user = True
        profile.save()
        provider, _email = self.run_cloud_task(t)
        provider.assert_not_called()
        self.assertEqual(t.error_message,
                         'Cloud processing is no longer allowed for this account.')

    def test_ownerless_allowed_cloud_job_still_reaches_the_provider(self):
        t = self.make_job(owner=False)
        provider, _email = self.run_cloud_task(t)
        provider.assert_called_once()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)

    def test_cloud_job_without_any_owner_fails_closed(self):
        # The media file's owner is required, so a job without any owner has lost
        # its media file as well; the owner lookup is faked to reach the check.
        t = self.make_job(owner=False)
        with mock.patch('core.tasks._job_owner', return_value=None):
            provider, _email = self.run_cloud_task(t)
        provider.assert_not_called()
        self.assertEqual(t.status, Transcription.Status.FAILED)
        self.assertEqual(t.error_message,
                         'Cloud processing is no longer allowed for this account.')

    def test_job_owner_falls_back_to_the_media_owner(self):
        t = self.make_job(owner=False)
        self.assertEqual(tasks._job_owner(t), self.user)
        t.media_file = None
        self.assertIsNone(tasks._job_owner(t))
        t.owner = self.user
        self.assertEqual(tasks._job_owner(t), self.user)

    def test_cloud_job_of_owner_without_profile_fails_closed(self):
        t = self.make_job()
        self.user.profile.delete()
        provider, _email = self.run_cloud_task(t)
        provider.assert_not_called()
        self.assertEqual(t.status, Transcription.Status.FAILED)
        self.assertEqual(t.error_message,
                         'Cloud processing is no longer allowed for this account.')


class LocalJobPolicyTest(TestCase):
    """A local model disabled by the administrator after queueing does not run."""

    def setUp(self):
        self.site = SiteSettings.get()
        self.site.enabled_local_models = [TURBO, SMALL]
        self.site.save()
        self.user = User.objects.create_user('local-worker', 'lw@example.com', 'pw')

    def make_job(self, model=TURBO, owner=True):
        media = MediaFile.objects.create(
            owner=self.user, file='job.mp3', original_filename='job.mp3',
            mime_type='audio/mpeg', file_size=10, duration_seconds=5)
        return Transcription.objects.create(
            owner=self.user if owner else None, media_file=media, whisper_model=model,
            processing_strategy=LOCAL)

    def run_local_task(self, transcription):
        task_self = mock.MagicMock()
        task_self.request.id = 'task-1'
        segment = mock.MagicMock(start=0.0, end=1.0, text='hello')
        model = mock.MagicMock()
        model.transcribe.return_value = ([segment], mock.MagicMock())
        with mock.patch('core.utils.is_whisper_model_available', return_value=True), \
                mock.patch('core.apple_silicon.is_mps_worker', return_value=False), \
                mock.patch('core.tasks.get_whisper_model', return_value=model) as loader, \
                mock.patch('core.notifications.send_notification_email.delay'):
            tasks.transcribe_audio_logic(task_self, str(transcription.id), force_local=True)
        transcription.refresh_from_db()
        return loader, model

    def test_local_job_fails_when_model_was_disabled_after_queueing(self):
        t = self.make_job()
        self.site.enabled_local_models = [SMALL]
        self.site.save()
        loader, model = self.run_local_task(t)
        loader.assert_not_called()
        model.transcribe.assert_not_called()
        self.assertEqual(t.status, Transcription.Status.FAILED)
        self.assertEqual(t.error_message, 'This model is no longer enabled.')

    def test_ownerless_local_job_uses_the_media_owner(self):
        t = self.make_job(owner=False)
        self.site.enabled_local_models = [SMALL]
        self.site.save()
        loader, _model = self.run_local_task(t)
        loader.assert_not_called()
        self.assertEqual(t.error_message, 'This model is no longer enabled.')

    def test_enabled_local_model_still_runs(self):
        t = self.make_job()
        loader, model = self.run_local_task(t)
        model.transcribe.assert_called_once()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, 'hello')

    def test_empty_enabled_list_still_runs_every_local_model(self):
        self.site.enabled_local_models = []
        self.site.save()
        t = self.make_job(model=SMALL)
        _loader, model = self.run_local_task(t)
        model.transcribe.assert_called_once()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)

    def test_unknown_model_key_keeps_todays_behaviour(self):
        t = self.make_job(model='legacy-model')
        _loader, model = self.run_local_task(t)
        model.transcribe.assert_called_once()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)

    def test_local_job_without_any_owner_keeps_todays_behaviour(self):
        t = self.make_job()
        self.site.enabled_local_models = [SMALL]
        self.site.save()
        with mock.patch('core.tasks._job_owner', return_value=None):
            _loader, model = self.run_local_task(t)
        model.transcribe.assert_called_once()
        self.assertEqual(t.status, Transcription.Status.COMPLETED)

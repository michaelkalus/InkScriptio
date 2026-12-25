from unittest.mock import patch

from django.test import TestCase
from django.utils import translation
from django.contrib.auth.models import User
from core.models import MediaFile, Transcription, LiveSession, SiteSettings
import uuid
from core.streaming.live_models import offered_cloud, offered_local


class MediaFileSourceTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('testuser', 'test@example.com', 'pw')

    def test_source_default_is_upload(self):
        mf = MediaFile.objects.create(
            owner=self.user, file='test.mp3', original_filename='test.mp3',
            mime_type='audio/mpeg', file_size=1024,
        )
        self.assertEqual(mf.source, 'upload')

    def test_source_recording(self):
        mf = MediaFile.objects.create(
            owner=self.user, file='rec.webm', original_filename='rec.webm',
            mime_type='audio/webm', file_size=2048, source='recording',
        )
        self.assertEqual(mf.source, 'recording')


class TranscriptionLiveFieldsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('testuser2', 'test2@example.com', 'pw')

    def test_is_live_default_false(self):
        t = Transcription.objects.create(owner=self.user)
        self.assertFalse(t.is_live)

    def test_live_session_id(self):
        sid = uuid.uuid4()
        t = Transcription.objects.create(owner=self.user, is_live=True, live_session_id=sid)
        self.assertTrue(t.is_live)
        self.assertEqual(t.live_session_id, sid)

    def test_live_segments_default_empty(self):
        t = Transcription.objects.create(owner=self.user, is_live=True)
        self.assertEqual(t.live_segments, [])


class LiveSessionModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('testuser3', 'test3@example.com', 'pw')

    def test_create_live_session(self):
        session = LiveSession.objects.create(
            owner=self.user, status='active',
            strategy='cloud_fast', model_name='deepgram-nova3', language='cs',
        )
        self.assertEqual(session.status, 'active')
        self.assertIsNotNone(session.id)
        self.assertEqual(session.streaming_segments, [])
        self.assertEqual(session.total_chunks_received, 0)

    def test_live_session_to_transcription(self):
        session = LiveSession.objects.create(
            owner=self.user, status='active',
            strategy='cloud_fast', model_name='deepgram-nova3', language='cs',
        )
        t = Transcription.objects.create(owner=self.user, is_live=True, live_session_id=session.id)
        session.transcription = t
        session.status = 'completed'
        session.save()
        self.assertEqual(session.transcription, t)
        self.assertEqual(t.live_session, session)


class SiteSettingsLiveFieldsTest(TestCase):
    def test_live_streaming_enabled_default(self):
        settings = SiteSettings.get()
        self.assertTrue(settings.live_streaming_enabled)

    def test_max_concurrent_sessions_default(self):
        settings = SiteSettings.get()
        self.assertEqual(settings.max_concurrent_live_sessions, 3)


class SiteSettingsLiveModelChoicesTest(TestCase):
    def test_live_cloud_defaults_to_deepgram_only(self):
        """With no explicit config, only deepgram-nova3 should appear for live."""
        settings = SiteSettings.get()
        choices = settings.get_live_cloud_model_choices()
        model_keys = [k for k, v in choices]
        self.assertIn('deepgram-nova3', model_keys)
        self.assertNotIn('openai-whisper', model_keys)
        self.assertNotIn('google-stt', model_keys)
        self.assertNotIn('elevenlabs-stt', model_keys)

    def test_live_cloud_rejects_non_streaming_models(self):
        """Even if admin adds batch-only models, they should be filtered out."""
        settings = SiteSettings.get()
        settings.enabled_live_cloud_models = ['deepgram-nova3', 'openai-whisper', 'google-stt']
        settings.save()
        choices = settings.get_live_cloud_model_choices()
        model_keys = [k for k, v in choices]
        self.assertEqual(model_keys, ['deepgram-nova3'])

    def test_live_local_defaults_to_live_capable_models(self):
        """With no explicit config, live local offers every live-capable local model."""
        settings = SiteSettings.get()
        live_keys = {k for k, v in settings.get_live_local_model_choices()}
        self.assertEqual(live_keys, set(SiteSettings.LIVE_CAPABLE_LOCAL_MODELS))

    def test_live_local_custom_subset(self):
        """Admin can restrict live local to a subset."""
        settings = SiteSettings.get()
        settings.enabled_live_local_models = ['turbo', 'large-v3']
        settings.save()
        choices = settings.get_live_local_model_choices()
        model_keys = [k for k, v in choices]
        self.assertEqual(set(model_keys), {'turbo', 'large-v3'})


class OfferedLiveModelsTest(TestCase):
    """The record page offers only what can start, and each loaded model once."""

    def setUp(self):
        self.site = SiteSettings.get()
        self.missing = set()
        patcher = patch('core.transcription_policy.is_whisper_model_available',
                        side_effect=lambda key: key not in self.missing)
        patcher.start()
        self.addCleanup(patcher.stop)

    def local(self, **fields):
        for name, value in fields.items():
            setattr(self.site, name, value)
        return [(key, str(label)) for key, label in offered_local(self.site)]

    def test_large_v3_is_offered_once(self):
        with translation.override('en'):
            offered = self.local()
        self.assertEqual(sorted(offered), [
            ('turbo', 'Whisper Large v3 Turbo (Local - Recommended)'),
            ('whisperx-large-v3', 'Whisper Large v3 (Local)'),
        ])

    def test_plain_large_v3_when_whisperx_is_not_enabled(self):
        self.assertEqual([k for k, _ in self.local(enabled_local_models=['large-v3', 'turbo'])],
                         ['large-v3', 'turbo'])

    def test_order_follows_the_administrator(self):
        self.assertEqual(
            [k for k, _ in self.local(enabled_live_local_models=['large-v3', 'turbo', 'whisperx-large-v3'])],
            ['whisperx-large-v3', 'turbo'])

    def test_missing_files_are_not_offered(self):
        self.missing = {'large-v3'}
        self.assertEqual([k for k, _ in self.local()], ['turbo'])

    def test_cloud_model_must_be_enabled_in_general(self):
        self.site.enabled_live_cloud_models = ['deepgram-nova3']
        self.assertEqual([k for k, _ in offered_cloud(self.site)], ['deepgram-nova3'])
        self.site.enabled_cloud_models = ['openai-whisper']
        self.assertEqual(offered_cloud(self.site), [])

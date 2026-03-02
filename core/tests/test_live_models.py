from django.test import TestCase
from django.contrib.auth.models import User
from core.models import MediaFile, Transcription, LiveSession, SiteSettings
import uuid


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

    def test_live_local_defaults_to_all_enabled(self):
        """With no explicit config, live local should match all enabled local models."""
        settings = SiteSettings.get()
        live_choices = settings.get_live_local_model_choices()
        all_choices = settings.get_local_model_choices()
        self.assertEqual(live_choices, all_choices)

    def test_live_local_custom_subset(self):
        """Admin can restrict live local to a subset."""
        settings = SiteSettings.get()
        settings.enabled_live_local_models = ['turbo', 'large-v3']
        settings.save()
        choices = settings.get_live_local_model_choices()
        model_keys = [k for k, v in choices]
        self.assertEqual(set(model_keys), {'turbo', 'large-v3'})

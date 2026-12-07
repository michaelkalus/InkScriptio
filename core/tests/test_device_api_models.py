from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase

from core.models import MediaFile, Transcription


class DeviceApiModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('devuser', 'dev@example.com', 'pw')

    def test_mediafile_source_api(self):
        mf = MediaFile.objects.create(
            owner=self.user, file='a.wav', original_filename='a.wav',
            mime_type='audio/x-wav', file_size=100, source=MediaFile.Source.API,
        )
        self.assertEqual(mf.source, 'api')

    def test_api_upload_key_unique_per_owner(self):
        Transcription.objects.create(owner=self.user, api_upload_key='noter-01:rec_0001')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Transcription.objects.create(owner=self.user, api_upload_key='noter-01:rec_0001')

    def test_empty_api_upload_key_not_unique(self):
        Transcription.objects.create(owner=self.user)
        Transcription.objects.create(owner=self.user)  # both '' — must not raise

    def test_same_key_different_owner_allowed(self):
        other = User.objects.create_user('devuser2', 'dev2@example.com', 'pw')
        Transcription.objects.create(owner=self.user, api_upload_key='noter-01:rec_0001')
        Transcription.objects.create(owner=other, api_upload_key='noter-01:rec_0001')

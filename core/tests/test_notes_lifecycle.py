from django.contrib.auth.models import User
from django.test import TestCase

from auditlog.models import LogEntry
from core.models import SiteSettings, Transcription


class NotesModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('nuser', 'n@example.com', 'pw')

    def test_is_ephemeral_defaults_false(self):
        t = Transcription.objects.create(owner=self.user)
        self.assertFalse(t.is_ephemeral)

    def test_note_retention_hours_default(self):
        self.assertEqual(SiteSettings.get().note_retention_hours, 24)

    def test_auditlog_excludes_transcript_content(self):
        t = Transcription.objects.create(owner=self.user)
        t.complete(text='secret transcript', segments=[{'text': 'secret transcript'}])
        entries = LogEntry.objects.get_for_object(t)
        for e in entries:
            self.assertNotIn('text', e.changes_dict)
            self.assertNotIn('segments', e.changes_dict)


import shutil, tempfile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from core.models import MediaFile, TranscriptionLog


class NotesTerminalPurgeTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        self.user = User.objects.create_user('puser', 'p@example.com', 'pw')

    def _note(self, ephemeral):
        mf = MediaFile.objects.create(
            owner=self.user, file=SimpleUploadedFile('a.wav', b'RIFFxxxxWAVE'),
            original_filename='note_x.wav', mime_type='audio/wav', file_size=12,
            source=MediaFile.Source.API)
        return Transcription.objects.create(
            owner=self.user, media_file=mf, is_ephemeral=ephemeral)

    def test_complete_purges_ephemeral_audio(self):
        t = self._note(ephemeral=True)
        t.complete(text='hi', segments=[])
        t.refresh_from_db()
        self.assertIsNone(t.media_file)
        self.assertEqual(t.text, 'hi')
        self.assertEqual(t.original_filename_snapshot, 'note_x.wav')
        self.assertEqual(MediaFile.objects.count(), 0)

    def test_fail_purges_ephemeral_audio(self):
        t = self._note(ephemeral=True)
        t.fail(error_message='boom')
        t.refresh_from_db()
        self.assertIsNone(t.media_file)
        self.assertEqual(MediaFile.objects.count(), 0)

    def test_non_ephemeral_keeps_audio(self):
        t = self._note(ephemeral=False)
        t.complete(text='hi', segments=[])
        t.refresh_from_db()
        self.assertIsNotNone(t.media_file)

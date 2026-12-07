import shutil
import tempfile
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from auditlog.models import LogEntry
from core.models import MediaFile, SiteSettings, Transcription, TranscriptionLog
from core.tasks import _create_transcription_log, cleanup_orphaned_transcriptions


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


class TranscriptionLogAnonymizationTest(TestCase):
    """Covers Step 4: _create_transcription_log must blank original_filename
    for ephemeral notes and leave it intact for regular transcriptions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        self.user = User.objects.create_user('lguser', 'lg@example.com', 'pw')

    def _note(self, ephemeral):
        mf = MediaFile.objects.create(
            owner=self.user, file=SimpleUploadedFile('log.wav', b'RIFFxxxxWAVE'),
            original_filename='log_note.wav', mime_type='audio/wav', file_size=12,
            source=MediaFile.Source.API)
        return Transcription.objects.create(
            owner=self.user, media_file=mf, is_ephemeral=ephemeral)

    def test_log_anonymizes_ephemeral_filename(self):
        t = self._note(ephemeral=True)
        t.complete(text='hi', segments=[])
        t.refresh_from_db()

        _create_transcription_log(t, 'completed')

        log = TranscriptionLog.objects.get(username='lguser', status='completed')
        self.assertEqual(log.original_filename, '')

    def test_log_keeps_filename_for_non_ephemeral(self):
        t = self._note(ephemeral=False)
        t.complete(text='hi', segments=[])
        t.refresh_from_db()

        _create_transcription_log(t, 'completed')

        log = TranscriptionLog.objects.get(username='lguser', status='completed')
        self.assertEqual(log.original_filename, t.display_filename)
        self.assertNotEqual(log.original_filename, '')


class CleanupOrphanedTranscriptionsPurgeTest(TestCase):
    """Covers Finding 2: the bulk-update orphan-cleanup path must also purge
    ephemeral audio, since it bypasses fail() and its call to
    _purge_ephemeral_media()."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        self.user = User.objects.create_user('ouser', 'o@example.com', 'pw')

    def _stuck_note(self, ephemeral, celery_task_id):
        mf = MediaFile.objects.create(
            owner=self.user, file=SimpleUploadedFile('a.wav', b'RIFFxxxxWAVE'),
            original_filename='stuck.wav', mime_type='audio/wav', file_size=12,
            source=MediaFile.Source.API)
        t = Transcription.objects.create(
            owner=self.user, media_file=mf, is_ephemeral=ephemeral,
            status=Transcription.Status.PROCESSING, celery_task_id=celery_task_id)
        return t

    @patch('inkscriptio.celery.app.control.inspect')
    def test_orphan_cleanup_purges_ephemeral_but_not_regular(self, mock_inspect):
        inspector = MagicMock()
        inspector.active.return_value = {}
        inspector.reserved.return_value = {}
        mock_inspect.return_value = inspector

        eph = self._stuck_note(ephemeral=True, celery_task_id='task-eph')
        reg = self._stuck_note(ephemeral=False, celery_task_id='task-reg')
        eph_mf_id = eph.media_file_id
        reg_mf_id = reg.media_file_id

        # on_startup=True: avoids an unrelated pre-existing bug in
        # cleanup_orphaned_summaries's periodic (on_startup=False) branch
        # (missing local timezone/timedelta imports), out of scope for this
        # fix. on_startup does not affect the orphaned-transcription purge
        # logic under test here.
        cleanup_orphaned_transcriptions(on_startup=True)

        eph.refresh_from_db()
        reg.refresh_from_db()

        self.assertEqual(eph.status, Transcription.Status.FAILED)
        self.assertIsNone(eph.media_file)
        self.assertFalse(MediaFile.objects.filter(pk=eph_mf_id).exists())

        self.assertEqual(reg.status, Transcription.Status.FAILED)
        self.assertIsNotNone(reg.media_file)
        self.assertTrue(MediaFile.objects.filter(pk=reg_mf_id).exists())


class NotesHiddenFromUiTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('huser', 'h@example.com', 'pw', is_staff=False)
        self.client.force_login(self.user)
        self.visible = Transcription.objects.create(owner=self.user, is_ephemeral=False)
        self.hidden = Transcription.objects.create(owner=self.user, is_ephemeral=True)

    def test_visible_queryset_excludes_ephemeral(self):
        ids = set(Transcription.objects.visible().values_list('id', flat=True))
        self.assertIn(self.visible.id, ids)
        self.assertNotIn(self.hidden.id, ids)

    def test_transcription_list_hides_ephemeral(self):
        resp = self.client.get('/en/transcriptions/')
        self.assertContains(resp, str(self.visible.id))
        self.assertNotContains(resp, str(self.hidden.id))

    def test_detail_of_ephemeral_returns_404(self):
        resp = self.client.get(f'/en/transcriptions/{self.hidden.id}/')
        self.assertEqual(resp.status_code, 404)

    def test_save_of_ephemeral_returns_404(self):
        resp = self.client.post(f'/en/transcriptions/{self.hidden.id}/save/', {'title': 'x'})
        self.assertEqual(resp.status_code, 404)


class FileStreamHidesEphemeralAudioTest(TestCase):
    """Covers Finding 2 (fix round 1): file_stream must not stream audio
    still attached to an ephemeral note, even if the MediaFile UUID is known
    directly (bypassing the transcription detail/list pages)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        self.user = User.objects.create_user('fsuser', 'fs@example.com', 'pw')
        self.client.force_login(self.user)

    def _media_file(self):
        return MediaFile.objects.create(
            owner=self.user, file=SimpleUploadedFile('a.wav', b'RIFFxxxxWAVE'),
            original_filename='a.wav', mime_type='audio/wav', file_size=12,
            source=MediaFile.Source.API)

    def test_file_stream_of_ephemeral_note_404(self):
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=True)

        resp = self.client.get(f'/en/files/{mf.id}/stream/')
        self.assertEqual(resp.status_code, 404)

    def test_file_stream_of_regular_file_still_works(self):
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=False)

        resp = self.client.get(f'/en/files/{mf.id}/stream/')
        self.assertIn(resp.status_code, (200, 206))


class FileCreateTranscriptionHidesEphemeralTest(TestCase):
    """Covers the Task 4 carry-over guard: file_create_transcription must not
    resolve a MediaFile that only has an ephemeral note attached, even if its
    UUID is known directly (bypassing the files/transcription list pages)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        self.user = User.objects.create_user('fcuser', 'fc@example.com', 'pw')
        self.client.force_login(self.user)

    def _media_file(self):
        return MediaFile.objects.create(
            owner=self.user, file=SimpleUploadedFile('a.wav', b'RIFFxxxxWAVE'),
            original_filename='a.wav', mime_type='audio/wav', file_size=12,
            source=MediaFile.Source.API)

    def test_ephemeral_note_media_file_returns_404(self):
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=True)

        resp = self.client.post(f'/en/files/{mf.id}/create-transcription/')
        self.assertEqual(resp.status_code, 404)

    @patch('core.tasks.transcribe_audio')
    def test_regular_file_still_works(self, mock_task):
        mock_task.delay.return_value.id = 't'
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=False)

        resp = self.client.post(f'/en/files/{mf.id}/create-transcription/')
        self.assertNotEqual(resp.status_code, 404)


from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone
from core.tasks import cleanup_expired_notes


class NotesCleanupTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('cu', 'c@example.com', 'pw')
        s = SiteSettings.get()
        s.note_retention_hours = 24
        s.save()

    def _aged(self, hours, **kw):
        t = Transcription.objects.create(owner=self.user, is_ephemeral=True, **kw)
        Transcription.objects.filter(pk=t.pk).update(
            created_at=timezone.now() - timedelta(hours=hours))
        return t

    def test_terminal_expired_note_deleted(self):
        self._aged(30, status=Transcription.Status.COMPLETED, text='old')
        cleanup_expired_notes()
        self.assertEqual(Transcription.objects.count(), 0)

    def test_fresh_note_kept(self):
        self._aged(1, status=Transcription.Status.COMPLETED, text='new')
        cleanup_expired_notes()
        self.assertEqual(Transcription.objects.count(), 1)

    def test_non_ephemeral_never_deleted(self):
        t = Transcription.objects.create(
            owner=self.user, is_ephemeral=False, status=Transcription.Status.COMPLETED)
        Transcription.objects.filter(pk=t.pk).update(
            created_at=timezone.now() - timedelta(hours=99))
        cleanup_expired_notes()
        self.assertEqual(Transcription.objects.count(), 1)

    def test_stuck_nonterminal_note_revoked_and_deleted(self):
        self._aged(30, status=Transcription.Status.PROCESSING, celery_task_id='abc')
        # celery_app is imported locally inside the task, so patch it at its source module.
        with patch('inkscriptio.celery.app.control.revoke') as revoke:
            cleanup_expired_notes()
            revoke.assert_called_once()
        self.assertEqual(Transcription.objects.count(), 0)


class FileDownloadHidesEphemeralAudioTest(TestCase):
    """Covers final-review Fix 1: file_download, file_extract_audio, and
    file_download_extraction must not resolve a MediaFile that only has an
    ephemeral note attached, even if the MediaFile UUID is known directly
    (bypassing the files/transcription list pages). Mirrors
    FileStreamHidesEphemeralAudioTest."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        self.user = User.objects.create_user('fduser', 'fd@example.com', 'pw')
        self.client.force_login(self.user)

    def _media_file(self):
        return MediaFile.objects.create(
            owner=self.user, file=SimpleUploadedFile('a.wav', b'RIFFxxxxWAVE'),
            original_filename='a.wav', mime_type='audio/wav', file_size=12,
            source=MediaFile.Source.API)

    def test_file_download_of_ephemeral_note_404(self):
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=True)

        resp = self.client.get(f'/en/files/{mf.id}/download/')
        self.assertEqual(resp.status_code, 404)

    def test_file_download_of_regular_file_still_works(self):
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=False)

        resp = self.client.get(f'/en/files/{mf.id}/download/')
        self.assertEqual(resp.status_code, 200)

    def test_file_extract_audio_of_ephemeral_note_404(self):
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=True)

        resp = self.client.post(f'/en/files/{mf.id}/extract-audio/')
        self.assertEqual(resp.status_code, 404)

    def test_file_download_extraction_of_ephemeral_note_404(self):
        mf = self._media_file()
        Transcription.objects.create(owner=self.user, media_file=mf, is_ephemeral=True)

        resp = self.client.get(f'/en/files/{mf.id}/download-extraction/')
        self.assertEqual(resp.status_code, 404)


class DashboardStorageStatsExcludesEphemeralTest(TestCase):
    """Covers final-review Fix 2: dashboard storage_stats must not count an
    ephemeral note's MediaFile toward the user's storage usage."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._root = tempfile.mkdtemp()
        o = override_settings(MEDIA_ROOT=cls._root)
        o.enable()
        cls.addClassCleanup(shutil.rmtree, cls._root, ignore_errors=True)
        cls.addClassCleanup(o.disable)

    def setUp(self):
        self.user = User.objects.create_user('dsuser', 'ds@example.com', 'pw')
        self.client.force_login(self.user)

    def _media_file(self, size):
        return MediaFile.objects.create(
            owner=self.user, file=SimpleUploadedFile('a.wav', b'RIFFxxxxWAVE'),
            original_filename='a.wav', mime_type='audio/wav', file_size=size,
            source=MediaFile.Source.API)

    def test_ephemeral_media_file_excluded_from_storage_stats(self):
        visible_mf = self._media_file(1000)
        Transcription.objects.create(owner=self.user, media_file=visible_mf, is_ephemeral=False)

        eph_mf = self._media_file(9000)
        Transcription.objects.create(owner=self.user, media_file=eph_mf, is_ephemeral=True)

        resp = self.client.get('/en/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['storage_stats']['file_count'], 1)
        self.assertEqual(resp.context['storage_stats']['total_size'], 1000)

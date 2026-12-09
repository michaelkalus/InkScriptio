"""cleanup_expired --dry-run reports what the cleanup would delete and changes nothing."""
import os
import shutil
import tempfile
import time
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AuditEvent
from core.models import AIToolResult, LiveSession, MediaFile, SiteSettings, Transcription
from core.tasks import cleanup_expired_files, cleanup_expired_notes


class CleanupDryRunTest(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media_root)
        override.enable()
        self.addCleanup(override.disable)

        site = SiteSettings.get()
        site.default_retention_files_days = 60
        site.default_retention_transcriptions_days = 730
        site.default_retention_summaries_days = 365
        site.note_retention_hours = 24
        site.save()
        self.user = User.objects.create_user('dryuser', 'dry@example.com', 'password')

        # Expired file on disk with a transcription that is not expired yet
        self.media = MediaFile.objects.create(
            owner=self.user, original_filename='old.mp3',
            mime_type='audio/mpeg', file_size=3, duration_seconds=60,
        )
        self.media.file.save('old.mp3', ContentFile(b'abc'))
        self._age(MediaFile, self.media, days=61)
        self.kept = Transcription.objects.create(owner=self.user, media_file=self.media, text='kept')
        self._age(Transcription, self.kept, days=61)

        # Expired transcription with a summary that would go with it
        self.expired = Transcription.objects.create(owner=self.user, text='expired')
        self._age(Transcription, self.expired, days=731)
        cascaded = self._summary(self.expired)
        self._age(AIToolResult, cascaded, days=731)

        # Expired summary of a transcription that stays
        self.summary = self._summary(self.kept)
        self._age(AIToolResult, self.summary, days=366)

        # Orphaned live session
        self.session = LiveSession.objects.create(owner=self.user, strategy='local', model_name='turbo')
        LiveSession.objects.filter(pk=self.session.pk).update(started_at=timezone.now() - timedelta(days=3))

        # Stuck device note with a running task, and an old temporary extraction
        self.note = Transcription.objects.create(
            owner=self.user, is_ephemeral=True, status=Transcription.Status.PROCESSING, celery_task_id='task-1',
        )
        self._age(Transcription, self.note, hours=30)
        extractions = os.path.join(self.media_root, 'temp', 'extractions')
        os.makedirs(extractions)
        self.extraction = os.path.join(extractions, 'old.mp3')
        with open(self.extraction, 'wb') as handle:
            handle.write(b'x')
        two_hours_ago = time.time() - 7200
        os.utime(self.extraction, (two_hours_ago, two_hours_ago))

    def _age(self, model, instance, **delta):
        model.objects.filter(pk=instance.pk).update(created_at=timezone.now() - timedelta(**delta))

    def _summary(self, transcription):
        return AIToolResult.objects.create(
            transcription=transcription, tool_type='summary', result={'text': 's'}, llm_provider='ollama',
        )

    def _state(self):
        return {
            'media': set(MediaFile.objects.values_list('pk', flat=True)),
            'transcriptions': set(Transcription.objects.values_list('pk', flat=True)),
            'summaries': set(AIToolResult.objects.values_list('pk', flat=True)),
            'sessions': set(LiveSession.objects.values_list('pk', flat=True)),
            'audit_events': AuditEvent.objects.count(),
            'file_on_disk': os.path.isfile(self.media.file.path),
            'extraction_on_disk': os.path.isfile(self.extraction),
        }

    def _assert_nothing_changed(self, before):
        self.assertEqual(self._state(), before)
        self.kept.refresh_from_db()
        self.assertEqual(self.kept.media_file_id, self.media.pk)
        self.assertEqual(self.kept.original_filename_snapshot, '')
        self.assertIsNone(self.kept.media_deleted_at)

    def test_dry_run_command_deletes_nothing(self):
        before = self._state()
        self.assertTrue(before['file_on_disk'])
        out = StringIO()
        with mock.patch('inkscriptio.celery.app.control.revoke') as revoke:
            call_command('cleanup_expired', '--dry-run', stdout=out)
        revoke.assert_not_called()
        self._assert_nothing_changed(before)

        output = out.getvalue()
        self.assertIn('nothing is deleted', output)
        self.assertNotIn('not yet implemented', output)
        self.assertIn('dryuser: 1 files (retention 60 days), 1 transcriptions (retention 730 days)', output)
        self.assertIn(
            'Would delete 1 files, 1 transcriptions, 1 summaries, 1 live sessions, 1 extractions', output)
        self.assertIn('Would delete 1 expired notes', output)

    def test_dry_run_counts_match_the_real_run(self):
        dry = cleanup_expired_files(dry_run=True)
        dry_notes = cleanup_expired_notes(dry_run=True)
        with mock.patch('inkscriptio.celery.app.control.revoke'):
            real = cleanup_expired_files()
            real_notes = cleanup_expired_notes()
        self.assertEqual(dry.replace('Would delete', 'Deleted'), real)
        self.assertEqual(dry_notes.replace('Would delete', 'Deleted'), real_notes)
        self.assertEqual(real, 'Deleted 1 files, 1 transcriptions, 1 summaries, 1 live sessions, 1 extractions')

    def test_real_run_still_deletes(self):
        out = StringIO()
        with mock.patch('inkscriptio.celery.app.control.revoke') as revoke:
            call_command('cleanup_expired', stdout=out)
        revoke.assert_called_once()
        self.assertFalse(MediaFile.objects.filter(pk=self.media.pk).exists())
        self.assertFalse(Transcription.objects.filter(pk=self.expired.pk).exists())
        self.assertFalse(Transcription.objects.filter(pk=self.note.pk).exists())
        self.assertFalse(AIToolResult.objects.exists())
        self.assertFalse(LiveSession.objects.exists())
        self.assertFalse(os.path.isfile(self.extraction))
        self.kept.refresh_from_db()
        self.assertEqual(self.kept.original_filename_snapshot, 'old.mp3')
        self.assertEqual(AuditEvent.objects.filter(event_type=AuditEvent.EventType.RETENTION_CLEANUP).count(), 1)
        self.assertIn('Deleted 1 files, 1 transcriptions', out.getvalue())
        self.assertNotIn('Dry run', out.getvalue())

    def test_note_selected_by_retention_is_not_counted_twice(self):
        self._age(Transcription, self.note, days=731)
        out = StringIO()
        call_command('cleanup_expired', '--dry-run', stdout=out)
        self.assertIn('2 transcriptions', out.getvalue())
        self.assertIn('Would delete 0 expired notes', out.getvalue())

    def test_dry_run_with_nothing_expired(self):
        MediaFile.objects.all().delete()
        Transcription.objects.all().delete()
        LiveSession.objects.all().delete()
        os.unlink(self.extraction)
        out = StringIO()
        call_command('cleanup_expired', '--dry-run', stdout=out)
        self.assertIn('Would delete 0 files, 0 transcriptions, 0 summaries, 0 live sessions, 0 extractions', out.getvalue())
        self.assertNotIn('dryuser', out.getvalue())

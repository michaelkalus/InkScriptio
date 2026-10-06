import importlib
from datetime import timedelta

from auditlog.models import LogEntry
from django.apps import apps
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditEvent
from core.models import (
    AIToolResult, LiveSession, SiteSettings, SummaryLog, Transcription, TranscriptionLog,
)
from core.tasks import cleanup_audit_logs, cleanup_expired_files


class GdprTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('gdpruser', 'gdpr@example.com', 'password')
        self.t = Transcription.objects.create(owner=self.user, status=Transcription.Status.COMPLETED)

    def _summary(self, text='Secret summary text'):
        return AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'completed', 'summary': text}, llm_provider='ollama',
        )


class AuditlogExcludesContentTest(GdprTestBase):
    def test_summary_content_not_in_auditlog(self):
        summary = self._summary()
        summary.result = {'status': 'completed', 'summary': 'Edited secret'}
        summary.save()
        entries = LogEntry.objects.get_for_object(summary)
        self.assertTrue(entries.exists())
        for entry in entries:
            self.assertNotIn('result', entry.changes or {})
            self.assertNotIn('secret', str(entry.changes).lower())

    def test_live_transcript_not_in_auditlog(self):
        session = LiveSession.objects.create(
            owner=self.user, strategy='local_secure', model_name='large-v3',
            streaming_segments=[{'text': 'Secret live words'}],
        )
        for entry in LogEntry.objects.get_for_object(session):
            self.assertNotIn('streaming_segments', entry.changes or {})


class StripAuditlogMigrationTest(GdprTestBase):
    def test_strips_existing_content_and_keeps_entry(self):
        summary = self._summary()
        ct = ContentType.objects.get_for_model(AIToolResult)
        entry = LogEntry.objects.create(
            content_type=ct, object_pk=str(summary.pk), object_repr='x', action=1,
            changes={'result': ['old secret', 'new secret'], 'model_name': ['', 'qwen']},
            changes_text='secret', serialized_data={'fields': {'result': 'secret'}},
        )
        migration = importlib.import_module('core.migrations.0054_strip_content_from_auditlog')
        migration.strip_content(apps, None)
        entry.refresh_from_db()
        self.assertEqual(entry.changes, {'model_name': ['', 'qwen']})
        self.assertEqual(entry.changes_text, '')
        self.assertIsNone(entry.serialized_data)


class LiveSessionLifecycleTest(GdprTestBase):
    def _session(self, transcription=None, age_days=0):
        s = LiveSession.objects.create(
            owner=self.user, strategy='local_secure', model_name='large-v3',
            transcription=transcription, streaming_segments=[{'text': 'live'}],
        )
        LiveSession.objects.filter(pk=s.pk).update(started_at=timezone.now() - timedelta(days=age_days))
        return s

    def test_deleted_with_transcription(self):
        s = self._session(transcription=self.t)
        self.t.delete()
        self.assertFalse(LiveSession.objects.filter(pk=s.pk).exists())

    def test_old_orphan_deleted_recent_kept(self):
        old = self._session(age_days=3)
        recent = self._session(age_days=0)
        linked = self._session(transcription=self.t, age_days=30)
        cleanup_expired_files()
        self.assertFalse(LiveSession.objects.filter(pk=old.pk).exists())
        self.assertTrue(LiveSession.objects.filter(pk=recent.pk).exists())
        self.assertTrue(LiveSession.objects.filter(pk=linked.pk).exists())


class AuditLogRetentionTest(GdprTestBase):
    def setUp(self):
        super().setUp()
        self.site = SiteSettings.get()
        self.site.audit_retention_days = 730
        self.site.save()
        old = timezone.now() - timedelta(days=731)
        self.old_event = AuditEvent.log(AuditEvent.EventType.LOGIN_SUCCESS, user=self.user)
        AuditEvent.objects.filter(pk=self.old_event.pk).update(timestamp=old)
        self.new_event = AuditEvent.log(AuditEvent.EventType.LOGIN_SUCCESS, user=self.user)
        LogEntry.objects.update(timestamp=old)  # everything created so far is "old"
        self.recent_entry = LogEntry.objects.log_create(self.t, action=1, changes={'title': ['', 'x']})
        self.old_tlog = TranscriptionLog.objects.create(
            username='gdpruser', created_at=old, processing_strategy='local_secure',
            whisper_model='large-v3', status='completed', original_filename='Novak_interview.mp3',
        )
        self.new_tlog = TranscriptionLog.objects.create(
            username='gdpruser', created_at=timezone.now(), processing_strategy='local_secure',
            whisper_model='large-v3', status='completed', original_filename='recent.mp3',
        )
        self.old_slog = SummaryLog.objects.create(
            username='gdpruser', created_at=old, llm_provider='ollama', status='completed',
            transcription_filename='Novak_interview.mp3',
        )

    def test_old_logs_removed_recent_kept(self):
        cleanup_audit_logs()
        self.assertFalse(AuditEvent.objects.filter(pk=self.old_event.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(pk=self.new_event.pk).exists())
        self.assertTrue(LogEntry.objects.filter(pk=self.recent_entry.pk).exists())
        self.assertFalse(LogEntry.objects.filter(timestamp__lt=timezone.now() - timedelta(days=730)).exists())

    def test_statistics_anonymized_not_deleted(self):
        cleanup_audit_logs()
        self.old_tlog.refresh_from_db()
        self.new_tlog.refresh_from_db()
        self.old_slog.refresh_from_db()
        self.assertEqual(self.old_tlog.original_filename, '')
        self.assertEqual(self.old_tlog.status, 'completed')
        self.assertEqual(self.new_tlog.original_filename, 'recent.mp3')
        self.assertEqual(self.old_slog.transcription_filename, '')

    def test_cleanup_is_itself_audited(self):
        cleanup_audit_logs()
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.AUDIT_LOG_CLEANUP)
        self.assertEqual(event.details['audit_events_deleted'], 1)
        self.assertEqual(event.details['transcription_logs_anonymized'], 1)
        self.assertEqual(event.details['summary_logs_anonymized'], 1)

    def test_disabled_keeps_everything(self):
        self.site.audit_retention_days = None
        self.site.save()
        cleanup_audit_logs()
        self.assertTrue(AuditEvent.objects.filter(pk=self.old_event.pk).exists())
        self.old_tlog.refresh_from_db()
        self.assertEqual(self.old_tlog.original_filename, 'Novak_interview.mp3')


class SummaryExpiryHintTest(GdprTestBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='gdpruser', password='password')
        self.site = SiteSettings.get()

    def _set(self, summaries, transcriptions):
        self.site.default_retention_summaries_days = summaries
        self.site.default_retention_transcriptions_days = transcriptions
        self.site.save()

    def _expected(self, created, days):
        return timezone.localtime(created + timedelta(days=days)).strftime('%d.%m.%Y')

    def test_summary_expires_with_transcription(self):
        self._set(None, 730)
        summary = self._summary()
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertContains(response, 'Summary will be deleted on %s' % self._expected(self.t.created_at, 730))
        self.assertTrue(summary)

    def test_own_summary_retention_wins_when_earlier(self):
        self._set(30, 730)
        summary = self._summary()
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertContains(response, 'Summary will be deleted on %s' % self._expected(summary.created_at, 30))

    def test_no_hint_without_any_retention(self):
        self._set(None, None)
        self._summary()
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertNotContains(response, 'Summary will be deleted')

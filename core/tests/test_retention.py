from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.forms import UserSettingsForm
from core.models import MediaFile, SiteSettings, Transcription
from core.tasks import cleanup_expired_files


class RetentionTestBase(TestCase):
    def setUp(self):
        self.site = SiteSettings.get()
        self.site.default_retention_files_days = 60
        self.site.default_retention_transcriptions_days = 730
        self.site.max_retention_files_days = 60
        self.site.max_retention_transcriptions_days = 730
        self.site.save()
        self.user = User.objects.create_user('retuser', 'ret@example.com', 'password')
        self.profile = self.user.profile

    def _form(self, **data):
        return UserSettingsForm(data=data, instance=self.profile, site_settings=self.site)


class RetentionCapTest(RetentionTestBase):
    def test_cap_is_site_max(self):
        self.assertEqual(self.profile.retention_files_cap, 60)
        self.assertEqual(self.profile.retention_transcriptions_cap, 730)

    def test_cap_is_lower_of_site_and_user_max(self):
        self.profile.max_retention_files_days = 30
        self.profile.max_retention_transcriptions_days = 1000
        self.assertEqual(self.profile.retention_files_cap, 30)
        self.assertEqual(self.profile.retention_transcriptions_cap, 730)

    def test_no_cap(self):
        self.site.max_retention_files_days = None
        self.site.save()
        self.assertIsNone(self.profile.retention_files_cap)

    def test_effective_uses_site_default_when_empty(self):
        self.assertEqual(self.profile.effective_retention_files_days, 60)
        self.assertEqual(self.profile.effective_retention_transcriptions_days, 730)


class RetentionFormTest(RetentionTestBase):
    def test_value_above_cap_rejected(self):
        form = self._form(retention_files_days=90, retention_transcriptions_days=1000)
        self.assertFalse(form.is_valid())
        self.assertIn('retention_files_days', form.errors)
        self.assertIn('retention_transcriptions_days', form.errors)

    def test_value_at_or_below_cap_accepted(self):
        form = self._form(retention_files_days=60, retention_transcriptions_days=30)
        form.is_valid()
        self.assertNotIn('retention_files_days', form.errors)
        self.assertNotIn('retention_transcriptions_days', form.errors)

    def test_empty_accepted(self):
        form = self._form()
        form.is_valid()
        self.assertNotIn('retention_files_days', form.errors)

    def test_widget_shows_default_and_max(self):
        form = self._form()
        attrs = form.fields['retention_files_days'].widget.attrs
        self.assertEqual(attrs['max'], 60)
        self.assertIn('60', str(attrs['placeholder']))

    def test_widget_without_retention_says_never(self):
        self.site.default_retention_files_days = None
        self.site.max_retention_files_days = None
        self.site.save()
        form = self._form()
        attrs = form.fields['retention_files_days'].widget.attrs
        self.assertNotIn('max', attrs)
        self.assertNotIn('60', str(attrs['placeholder']))


class RetentionCleanupTest(RetentionTestBase):
    def _media(self, age_days):
        mf = MediaFile.objects.create(
            owner=self.user, file='r.mp3', original_filename='r.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60,
        )
        MediaFile.objects.filter(pk=mf.pk).update(created_at=timezone.now() - timedelta(days=age_days))
        return mf

    def _transcription(self, media_file, age_days):
        t = Transcription.objects.create(media_file=media_file, owner=self.user)
        Transcription.objects.filter(pk=t.pk).update(created_at=timezone.now() - timedelta(days=age_days))
        return t

    def test_expired_file_deleted_transcription_kept_with_snapshot(self):
        mf = self._media(age_days=61)
        t = self._transcription(mf, age_days=61)
        cleanup_expired_files()
        self.assertFalse(MediaFile.objects.filter(pk=mf.pk).exists())
        t.refresh_from_db()
        self.assertIsNone(t.media_file)
        self.assertEqual(t.original_filename_snapshot, 'r.mp3')

    def test_expired_transcription_without_media_file_deleted(self):
        t = self._transcription(None, age_days=731)
        cleanup_expired_files()
        self.assertFalse(Transcription.objects.filter(pk=t.pk).exists())

    def test_fresh_transcription_kept(self):
        t = self._transcription(None, age_days=100)
        cleanup_expired_files()
        self.assertTrue(Transcription.objects.filter(pk=t.pk).exists())


class RetentionSettingsPageTest(RetentionTestBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='retuser', password='password')

    def test_page_shows_applied_default_and_max(self):
        response = self.client.get(reverse('core:user_settings'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('max="60"', content)
        self.assertIn('max="730"', content)

    def test_post_above_cap_shows_error_and_does_not_save(self):
        response = self.client.post(reverse('core:user_settings'), {
            'language': '', 'retention_files_days': 90, 'retention_transcriptions_days': 30,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('retention_files_days', response.context['form'].errors)
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.retention_files_days)


class MediaDeletedReasonTest(RetentionTestBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='retuser', password='password')
        self.media = MediaFile.objects.create(
            owner=self.user, file='d.mp3', original_filename='d.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60,
        )
        self.t = Transcription.objects.create(
            media_file=self.media, owner=self.user, status=Transcription.Status.COMPLETED,
        )

    def test_retention_cleanup_records_reason(self):
        MediaFile.objects.filter(pk=self.media.pk).update(created_at=timezone.now() - timedelta(days=61))
        cleanup_expired_files()
        self.t.refresh_from_db()
        self.assertEqual(self.t.media_deleted_reason, Transcription.MediaDeletedReason.RETENTION)
        self.assertIsNotNone(self.t.media_deleted_at)

    def test_manual_file_delete_records_reason(self):
        self.client.post(reverse('core:file_delete', args=[self.media.pk]))
        self.t.refresh_from_db()
        self.assertEqual(self.t.media_deleted_reason, Transcription.MediaDeletedReason.MANUAL)

    def test_detail_shows_retention_reason(self):
        self.t.snapshot_media_metadata(Transcription.MediaDeletedReason.RETENTION)
        self.media.delete()
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertContains(response, 'under the data retention policy')

    def test_detail_without_reason_keeps_generic_message(self):
        self.media.delete()
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertContains(response, 'Media file was deleted')
        self.assertNotContains(response, 'under the data retention policy.')


class RetentionExpiryHintTest(RetentionTestBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='retuser', password='password')
        self.media = MediaFile.objects.create(
            owner=self.user, file='e.mp3', original_filename='e.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60,
        )
        self.t = Transcription.objects.create(
            media_file=self.media, owner=self.user, status=Transcription.Status.COMPLETED,
        )

    def _expected(self, obj, days):
        return timezone.localtime(obj.created_at + timedelta(days=days)).strftime('%d.%m.%Y')

    def test_detail_shows_file_and_transcription_expiry(self):
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertContains(response, 'Media file will be deleted')
        self.assertContains(response, 'Transcription will be deleted')
        self.assertContains(response, self._expected(self.media, 60))
        self.assertContains(response, self._expected(self.t, 730))

    def test_files_list_shows_expiry(self):
        response = self.client.get(reverse('core:files_list'))
        self.assertContains(response, 'Will be deleted on %s' % self._expected(self.media, 60))

    def test_no_expiry_without_retention(self):
        self.site.default_retention_files_days = None
        self.site.max_retention_files_days = None
        self.site.default_retention_transcriptions_days = None
        self.site.max_retention_transcriptions_days = None
        self.site.save()
        response = self.client.get(reverse('core:transcription_detail', args=[self.t.pk]))
        self.assertNotContains(response, 'will be deleted')

    def test_transcription_list_hint_only_when_soon(self):
        response = self.client.get(reverse('core:transcription_list'))
        self.assertNotContains(response, 'Will be deleted on')
        Transcription.objects.filter(pk=self.t.pk).update(created_at=timezone.now() - timedelta(days=725))
        response = self.client.get(reverse('core:transcription_list'))
        self.assertContains(response, 'Will be deleted on')


class RetentionAuditTest(RetentionTestBase):
    def test_cleanup_logs_audit_event(self):
        from accounts.models import AuditEvent
        mf = MediaFile.objects.create(
            owner=self.user, file='a.mp3', original_filename='a.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60,
        )
        MediaFile.objects.filter(pk=mf.pk).update(created_at=timezone.now() - timedelta(days=61))
        old = Transcription.objects.create(owner=self.user, original_filename_snapshot='old.mp3')
        Transcription.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=731))
        cleanup_expired_files()
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.RETENTION_CLEANUP)
        self.assertEqual(event.user, self.user)
        self.assertEqual(event.details['files_deleted'], 1)
        self.assertEqual(event.details['transcriptions_deleted'], 1)
        self.assertEqual(event.details['files'][0]['filename'], 'a.mp3')
        self.assertEqual(event.details['transcriptions'][0]['id'], str(old.pk))
        self.assertEqual(event.details['retention_files_days'], 60)

    def test_no_audit_event_when_nothing_deleted(self):
        from accounts.models import AuditEvent
        cleanup_expired_files()
        self.assertFalse(AuditEvent.objects.filter(event_type=AuditEvent.EventType.RETENTION_CLEANUP).exists())

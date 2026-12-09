"""Transcription-completed email: deletion dates instead of processing time."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone, translation

from core.models import MediaFile, SiteSettings, Transcription
from core.notifications import _send_transcription_completed_email
from core.tasks import _retention_notice, _send_transcription_notification


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class CompletedEmailTest(TestCase):
    def setUp(self):
        self.site = SiteSettings.get()
        self.site.default_retention_files_days = 180
        self.site.default_retention_transcriptions_days = 730
        self.site.save()
        self.user = User.objects.create_user('mailuser', 'mail@example.com', 'password')
        self.media = MediaFile.objects.create(
            owner=self.user, file='m.mp3', original_filename='m.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60,
        )
        self.transcription = Transcription.objects.create(
            media_file=self.media, owner=self.user, notify_on_completion=True,
            processing_duration_seconds=9,
        )

    def _send(self, notice):
        ctx = {'transcription_id': str(self.transcription.id), 'filename': 'm.mp3',
               'model': 'WhisperX Large v3 (Local)', 'username': 'mailuser', **notice}
        with translation.override('en'):
            _send_transcription_completed_email(self.user, ctx)
        message = mail.outbox[-1]
        return message.body, message.alternatives[0][0]

    def test_notice_has_both_dates(self):
        notice = _retention_notice(self.transcription)
        media_expires = timezone.datetime.fromisoformat(notice['media_expires'])
        self.assertEqual(media_expires, self.media.created_at + timedelta(days=180))
        transcription_expires = timezone.datetime.fromisoformat(notice['transcription_expires'])
        self.assertEqual(transcription_expires, self.transcription.created_at + timedelta(days=730))

    def test_notice_is_empty_without_retention(self):
        self.site.default_retention_files_days = None
        self.site.default_retention_transcriptions_days = None
        self.site.save()
        self.transcription.owner.profile.refresh_from_db()
        self.assertEqual(_retention_notice(self.transcription), {})

    def test_notice_for_file_deleted_after_transcription(self):
        self.transcription.delete_file_after_transcription = True
        notice = _retention_notice(self.transcription)
        self.assertTrue(notice['media_deleted_after_transcription'])
        self.assertNotIn('media_expires', notice)

    def test_email_shows_deletion_dates_and_no_processing_time(self):
        text, html = self._send(_retention_notice(self.transcription))
        media_date = timezone.localtime(self.media.created_at + timedelta(days=180)).strftime('%d.%m.%Y')
        for body in (text, html):
            self.assertIn('Media file will be deleted', body)
            self.assertIn(media_date, body)
            self.assertIn('Transcription will be deleted', body)
            self.assertIn('in 729 days', body)
            self.assertNotIn('Processing time', body)

    def test_email_without_retention_has_no_deletion_rows(self):
        text, html = self._send({})
        for body in (text, html):
            self.assertNotIn('will be deleted', body)
            self.assertIn('m.mp3', body)

    def test_email_for_file_deleted_after_transcription(self):
        self.transcription.delete_file_after_transcription = True
        text, html = self._send(_retention_notice(self.transcription))
        for body in (text, html):
            self.assertIn('Deleted after transcription', body)
            self.assertNotIn('Media file will be deleted', body)

    def test_queued_context_is_json_serializable_and_has_no_duration(self):
        import json

        with patch('core.notifications.send_notification_email.delay') as delay:
            _send_transcription_notification(self.transcription, 'transcription_completed')
        ctx = delay.call_args[0][2]
        json.dumps(ctx)
        self.assertNotIn('duration', ctx)
        self.assertIn('transcription_expires', ctx)

    def test_failed_notification_has_no_retention_dates(self):
        with patch('core.notifications.send_notification_email.delay') as delay:
            _send_transcription_notification(self.transcription, 'transcription_failed', error_message='x')
        self.assertNotIn('transcription_expires', delay.call_args[0][2])


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   SITE_URL='https://ink.example.com')
class EmailLayoutTest(TestCase):
    """Shared email layout: logo above the card, link to the transcription list."""

    def setUp(self):
        self.user = User.objects.create_user('layoutuser', 'layout@example.com', 'password')

    def _html(self):
        ctx = {'transcription_id': 'abc', 'filename': 'm.mp3', 'username': 'layoutuser'}
        with translation.override('en'):
            _send_transcription_completed_email(self.user, ctx)
        return mail.outbox[-1].alternatives[0][0]

    def test_logo_is_absolute_url(self):
        html = self._html()
        self.assertIn('src="https://ink.example.com/static/inkscriptio_logo_navbar.', html)
        self.assertIn('alt="InkScriptio"', html)

    def test_wordmark_when_logo_cannot_be_resolved(self):
        with patch('core.notifications.static', side_effect=ValueError):
            html = self._html()
        self.assertNotIn('<img', html)
        self.assertIn('InkScriptio</span>', html)

    def test_completed_links_to_transcription_list(self):
        html = self._html()
        self.assertIn('href="https://ink.example.com/transcriptions/abc/"', html)
        self.assertIn('href="https://ink.example.com/transcriptions/"', html)
        self.assertIn('All transcriptions', html)

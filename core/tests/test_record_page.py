"""Record page: an upload that ends at the login page must not hang."""
import re

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from core.models import SiteSettings

SIGNED_OUT_EN = (
    'You were signed out, so the recording was NOT uploaded. '
    'Download it now and upload it after signing in again.'
)


class RecordPageSignedOutUploadTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.live_streaming_enabled = True
        site.save()
        User.objects.create_user('rec', 'rec@example.com', 'pw-rec-1')
        self.client.login(username='rec', password='pw-rec-1')

    def _page(self, lang):
        with translation.override(lang):
            url = reverse('core:record')
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=lang)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_signed_out_message_is_in_the_page_data(self):
        html = self._page('en')
        self.assertIn('signedOutDuringUpload: "%s"' % SIGNED_OUT_EN, html)

    def test_signed_out_message_is_translated(self):
        html = self._page('cs')
        match = re.search(r'signedOutDuringUpload: "([^"]*)"', html)
        self.assertIsNotNone(match)
        self.assertNotEqual(match.group(1), SIGNED_OUT_EN)
        self.assertIn('odhl', match.group(1).lower())

    def test_upload_rejects_a_response_that_is_not_the_upload_json(self):
        html = self._page('en')
        # The handler compares the final URL and guards the JSON parse.
        self.assertIn('xhr.responseURL', html)
        self.assertIn('reject(new Error(i18n.signedOutDuringUpload))', html)
        self.assertNotIn('resolve(JSON.parse(xhr.responseText))', html)

    def test_every_flag_is_sent_as_a_recording_time(self):
        html = self._page('en')
        body = html[html.index('flagCurrentMoment() {'):html.index('pauseRecording() {')]
        self.assertIn('this.pendingFlagTimestamps.push(', body)
        self.assertNotIn('else', body)

"""Negative tests: user B must never read or change user A's data by guessing IDs.

Every object route is requested as another logged-in user (and anonymously).
The owner's data must stay untouched and the response must not be a success.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from accounts.models import ApiKey
from core.models import AIToolResult, MediaFile, SummaryTemplate, Tag, Transcription

SECRET_TEXT = 'Strictly confidential owner transcript.'


class UserIsolationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner', 'owner@example.com', 'pw-owner-1')
        cls.intruder = User.objects.create_user('intruder', 'intruder@example.com', 'pw-intruder-1')
        cls.media = MediaFile.objects.create(
            owner=cls.owner, file='uploads/owner.mp3', original_filename='owner.mp3',
            mime_type='audio/mpeg', file_size=1024, duration_seconds=60,
        )
        cls.transcription = Transcription.objects.create(
            owner=cls.owner, media_file=cls.media, status=Transcription.Status.COMPLETED,
            text=SECRET_TEXT,
            segments=[{'start': 0.0, 'end': 1.0, 'text': SECRET_TEXT, 'speaker': 'SPEAKER_00'}],
        )
        cls.private_template = SummaryTemplate.objects.create(
            name='Owner private template', prompt='Owner secret prompt', owner=cls.owner, is_global=False,
        )
        cls.summary = AIToolResult.objects.create(
            transcription=cls.transcription, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'completed', 'text': SECRET_TEXT}, llm_provider='ollama',
        )
        cls.tag = Tag.objects.create(name='owner-tag', owner=cls.owner)
        cls.transcription.tags.add(cls.tag)
        plaintext = ApiKey.generate_plaintext()
        cls.api_key = ApiKey.objects.create(
            owner=cls.owner, name='owner key',
            key_prefix=plaintext[:12], key_hash=ApiKey.hash_key(plaintext),
        )

    def _routes(self):
        t = {'pk': self.transcription.pk}
        f = {'pk': self.media.pk}
        s = {'pk': self.transcription.pk, 'summary_id': self.summary.pk}
        seg = {'segment_index': '0', 'text': 'hacked', 'speaker': 'X'}
        return [
            # (method, url, data)
            ('get', reverse('core:transcription_detail', kwargs=t), None),
            ('get', reverse('core:transcription_status', kwargs=t), None),
            ('get', reverse('core:transcription_edit', kwargs=t), None),
            ('get', reverse('core:transcription_delete', kwargs=t), None),
            ('post', reverse('core:transcription_delete', kwargs=t), {}),
            ('post', reverse('core:delete_media_file', kwargs=t), {}),
            ('post', reverse('core:transcription_save', kwargs=t), seg),
            ('post', reverse('core:transcription_rename_speaker', kwargs=t),
             {'old_name': 'SPEAKER_00', 'new_name': 'hacked'}),
            ('post', reverse('core:transcription_toggle_flag', kwargs=t), {'segment_index': '0'}),
            ('post', reverse('core:transcription_cancel', kwargs=t), {}),
            ('post', reverse('core:retry_failed_chunk', kwargs={**t, 'chunk_index': 0}), {}),
            ('post', reverse('core:generate_summary', kwargs=t),
             {'template_id': str(self.private_template.pk), 'provider': 'ollama'}),
            ('get', reverse('core:get_summaries', kwargs=t), None),
            ('delete', reverse('core:delete_summary', kwargs=s), None),
            ('get', reverse('core:export_transcription', kwargs={**t, 'format': 'txt'}), None),
            ('get', reverse('core:export_transcription', kwargs={**t, 'format': 'srt'}), None),
            ('get', reverse('core:export_summary', kwargs={**s, 'format': 'txt'}), None),
            ('post', reverse('core:transcription_add_tag', kwargs=t), {'tag_name': 'x'}),
            ('post', reverse('core:transcription_remove_tag', kwargs=t), {'tag_id': str(self.tag.pk)}),
            ('get', reverse('core:file_row_partial', kwargs=f), None),
            ('post', reverse('core:file_rename', kwargs=f), {'filename': 'hacked.mp3'}),
            ('get', reverse('core:file_stream', kwargs=f), None),
            ('get', reverse('core:file_download', kwargs=f), None),
            ('post', reverse('core:file_extract_audio', kwargs=f), {}),
            ('get', reverse('core:file_download_extraction', kwargs=f), None),
            ('post', reverse('core:file_delete', kwargs=f), {}),
            ('post', reverse('core:file_create_transcription', kwargs=f),
             {'strategy': 'local_secure', 'model': 'base', 'language': 'cs'}),
            ('post', reverse('core:template_edit', kwargs={'pk': self.private_template.pk}),
             {'name': 'hacked', 'prompt': 'hacked'}),
            ('post', reverse('core:template_delete', kwargs={'pk': self.private_template.pk}), {}),
            ('post', reverse('core:template_duplicate', kwargs={'pk': self.private_template.pk}), {}),
            ('post', reverse('core:api_key_revoke', kwargs={'pk': self.api_key.pk}), {}),
        ]

    def _assert_owner_data_untouched(self):
        self.transcription.refresh_from_db()
        self.media.refresh_from_db()
        self.private_template.refresh_from_db()
        self.api_key.refresh_from_db()
        self.assertEqual(self.transcription.text, SECRET_TEXT)
        self.assertEqual(self.transcription.segments[0]['text'], SECRET_TEXT)
        self.assertEqual(self.transcription.segments[0]['speaker'], 'SPEAKER_00')
        self.assertFalse(self.transcription.segments[0].get('flagged', False))
        self.assertEqual(self.transcription.media_file_id, self.media.pk)
        self.assertEqual(self.media.original_filename, 'owner.mp3')
        self.assertEqual(self.private_template.name, 'Owner private template')
        self.assertTrue(self.api_key.is_active)
        self.assertTrue(AIToolResult.objects.filter(pk=self.summary.pk).exists())
        self.assertEqual(list(self.transcription.tags.values_list('name', flat=True)), ['owner-tag'])
        self.assertEqual(Transcription.objects.filter(owner=self.owner).count(), 1)
        self.assertEqual(AIToolResult.objects.filter(transcription=self.transcription).count(), 1)

    def test_other_user_cannot_access_or_modify(self):
        self.client.login(username='intruder', password='pw-intruder-1')
        for method, url, data in self._routes():
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, data) if data is not None \
                    else getattr(self.client, method)(url)
                self.assertIn(
                    response.status_code, (302, 403, 404, 405),
                    f'{method.upper()} {url} returned {response.status_code} for another user',
                )
                if response.status_code == 302:
                    # A redirect must not lead to the owner's object
                    self.assertNotIn(str(self.transcription.pk), response['Location'])
                body = b''.join(response.streaming_content) if response.streaming else response.content
                self.assertNotIn(SECRET_TEXT.encode(), body)
                self.assertNotIn(b'Owner secret prompt', body)
                self._assert_owner_data_untouched()
        # Nothing was created for the intruder from the owner's objects
        self.assertFalse(Transcription.objects.filter(owner=self.intruder).exists())
        self.assertFalse(SummaryTemplate.objects.filter(owner=self.intruder).exists())

    def test_anonymous_is_redirected_to_login(self):
        for method, url, data in self._routes():
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, data) if data is not None \
                    else getattr(self.client, method)(url)
                self.assertIn(response.status_code, (302, 401, 403, 405))
                if response.status_code == 302:
                    self.assertIn('/accounts/login/', response['Location'])
                self._assert_owner_data_untouched()

    def test_lists_show_only_own_data(self):
        self.client.login(username='intruder', password='pw-intruder-1')
        for name in ('core:dashboard', 'core:transcription_list', 'core:files_list',
                     'core:template_list', 'core:user_settings', 'core:settings_transcription',
                     'core:settings_privacy', 'core:settings_api_keys'):
            with self.subTest(view=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'owner.mp3')
                self.assertNotContains(response, 'Owner private template')
                self.assertNotContains(response, str(self.transcription.pk))
        response = self.client.get(reverse('core:tag_autocomplete'), {'q': 'owner'})
        self.assertNotContains(response, 'owner-tag')

    def test_owner_still_has_access(self):
        """Sanity check: the same routes work for the owner (the test is not vacuous)."""
        self.client.login(username='owner', password='pw-owner-1')
        response = self.client.get(reverse('core:transcription_detail', kwargs={'pk': self.transcription.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, SECRET_TEXT)
        response = self.client.get(
            reverse('core:export_transcription', kwargs={'pk': self.transcription.pk, 'format': 'txt'}))
        self.assertEqual(response.status_code, 200)

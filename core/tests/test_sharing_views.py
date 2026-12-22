"""Sharing through the web: role x action matrix, IDOR cases, pages, audit."""
import os
import tempfile

from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import reverse

from accounts.models import AuditEvent
from core import revisions, sharing
from core.models import AIToolResult, MediaFile, Share, SummaryTemplate, Transcription
from core.tests.sharing_base import SECRET, SUMMARY_SECRET, SharingTestCase

MEDIA = tempfile.mkdtemp(prefix='ink-share-test-')


@override_settings(MEDIA_ROOT=MEDIA)
class SharingViewsBase(SharingTestCase):
    def setUp(self):
        super().setUp()
        self.media.file.save('owner.mp3', ContentFile(b'ID3' + b'\0' * 2000), save=True)
        self.revision_made = False

    def url(self, name, **kwargs):
        kwargs.setdefault('pk', self.t.pk)
        return reverse(f'core:{name}', kwargs=kwargs)

    def make_revision(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Second, corrected.')

    def requests(self):
        """Every endpoint that takes a transcription: (action, method, url, data)."""
        self.make_revision()
        return [
            ('view', 'get', self.url('transcription_detail'), {}),
            ('view', 'get', self.url('transcription_status'), {}),
            ('view_summary', 'get', self.url('get_summaries'), {}),
            ('play_audio', 'get', self.url('transcription_audio'), {}),
            ('export', 'get', self.url('export_transcription', format='txt'), {}),
            ('export', 'get', self.url('export_summary', summary_id=self.summary.pk, format='txt'), {}),
            ('edit', 'get', self.url('transcription_edit'), {}),
            ('edit', 'post', self.url('transcription_save'), {'segment_index': '0', 'text': 'Changed.'}),
            ('edit', 'post', self.url('transcription_rename_speaker'),
             {'old_name': 'SPEAKER_00', 'new_name': 'Anna'}),
            ('flag', 'post', self.url('transcription_toggle_flag'), {'segment_index': '0'}),
            ('view_history', 'get', self.url('transcription_history'), {}),
            ('restore', 'post', self.url('transcription_restore', number=1), {}),
            ('share', 'get', self.url('transcription_shares'), {}),
            ('share', 'post', self.url('transcription_shares'),
             {'email': 'stranger@example.com', 'role': 'viewer'}),
            ('share', 'post', self.url('share_update', share_id=self.viewer_share.pk), {'role': 'viewer'}),
            ('share', 'post', self.url('share_revoke', share_id=self.editor_share.pk), {}),
            ('org_link', 'post', self.url('share_group_add'), {'role': 'viewer'}),
            ('org_link', 'post', self.url('org_link_create'), {'role': 'viewer'}),
            ('org_link', 'post', self.url('org_link_update'), {'role': 'viewer'}),
            ('org_link', 'post', self.url('org_link_revoke'), {}),
            ('manage_tags', 'post', self.url('transcription_add_tag'), {'name': 'x'}),
            ('manage_tags', 'post', self.url('transcription_remove_tag'), {'tag_id': str(self.tag.pk)}),
            ('generate_summary', 'post', self.url('generate_summary'), {}),
            ('delete_summary', 'delete', self.url('delete_summary', summary_id=self.summary.pk), {}),
            ('cancel', 'post', self.url('transcription_cancel'), {}),
            ('retry', 'post', self.url('retry_failed_chunk', chunk_index=0), {}),
            ('delete_media', 'post', self.url('delete_media_file'), {}),
            ('delete', 'post', self.url('transcription_delete'), {}),
        ]


class RoleMatrixTest(SharingViewsBase):
    """What the server answers to each role, whatever the page shows."""

    VIEWER = {'view', 'view_summary', 'play_audio'}
    EDITOR = VIEWER | {'edit', 'flag', 'view_history', 'restore'}

    def check(self, user, allowed, denied_status):
        self.login(user)
        requests = self.requests()
        before = Transcription.objects.get(pk=self.t.pk)
        for action, method, url, data in requests:
            if action in allowed:
                continue
            response = getattr(self.client, method)(url, data)
            self.assertEqual(response.status_code, denied_status, f'{user.username} {method} {url}')
            self.assertNotContains(response, SECRET, status_code=denied_status)
        after = Transcription.objects.get(pk=self.t.pk)
        self.assertEqual(after.segments, before.segments)
        self.assertEqual(after.text, before.text)
        self.assertTrue(MediaFile.objects.filter(pk=self.media.pk).exists())
        self.assertTrue(AIToolResult.objects.filter(pk=self.summary.pk).exists())
        self.assertEqual(list(after.tags.all()), [self.tag])
        self.assertEqual(Share.objects.active().count(), 2)

    def test_stranger_gets_404_everywhere(self):
        self.check(self.stranger, set(), 404)

    def test_viewer_gets_403_above_viewing(self):
        self.check(self.viewer, self.VIEWER, 403)

    def test_editor_gets_403_above_editing(self):
        self.check(self.editor, self.EDITOR, 403)

    def test_anonymous_is_sent_to_login(self):
        self.client.logout()
        for action, method, url, data in self.requests():
            response = getattr(self.client, method)(url, data)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn('/login', response['Location'])

    def allowed(self, user, wanted):
        self.login(user)
        for action, method, url, data in self.requests():
            if action not in wanted:
                continue
            response = getattr(self.client, method)(url, data)
            self.assertIn(response.status_code, (200, 206, 302), f'{user.username} {method} {url}')

    def test_viewer_can_view(self):
        self.allowed(self.viewer, self.VIEWER)

    def test_editor_can_edit(self):
        self.allowed(self.editor, self.EDITOR)
        t = Transcription.objects.get(pk=self.t.pk)
        self.assertEqual(t.last_edited_by, self.editor)
        self.assertEqual(t.revisions.first().author_name, 'Eva Editor')

    def test_every_transcription_url_is_in_the_matrix(self):
        """A new /transcriptions/<pk>/... endpoint must be added to requests()."""
        from core import urls
        names = set()
        for pattern in urls.urlpatterns:
            route = str(pattern.pattern)
            if route.startswith('transcriptions/<uuid:pk>/'):
                names.add(pattern.name)
        from django.urls import resolve
        tested = {resolve(url).url_name for _, _, url, _ in self.requests()}
        tested.add('share_leave')  # the recipient's own action, see RecipientPageTest.test_leave
        self.assertEqual(names - tested, set())


class IdorTest(SharingViewsBase):
    def test_file_endpoints_stay_closed_to_recipients(self):
        """A share opens the transcription, never the file itself."""
        self.login(self.editor)
        for name in ('file_stream', 'file_download', 'file_row_partial', 'file_download_extraction'):
            response = self.client.get(reverse(f'core:{name}', kwargs={'pk': self.media.pk}))
            self.assertEqual(response.status_code, 404, name)
        for name in ('file_delete', 'file_rename', 'file_extract_audio', 'file_create_transcription'):
            response = self.client.post(reverse(f'core:{name}', kwargs={'pk': self.media.pk}), {'name': 'x'})
            self.assertEqual(response.status_code, 404, name)
        self.assertTrue(MediaFile.objects.filter(pk=self.media.pk).exists())

    def test_audio_follows_the_share(self):
        self.login(self.viewer)
        audio = self.url('transcription_audio')
        response = self.client.get(audio)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Disposition'], 'inline')
        self.assertEqual(self.client.get(audio, HTTP_RANGE='bytes=0-9').status_code, 206)
        self.viewer_share.include_audio = False
        self.viewer_share.save()
        self.assertEqual(self.client.get(audio).status_code, 403)
        sharing.revoke(self.viewer_share, self.owner)
        self.assertEqual(self.client.get(audio).status_code, 404)

    def test_sibling_transcription_of_the_same_file_is_not_shared(self):
        sibling = Transcription.objects.create(
            owner=self.owner, media_file=self.media, status='completed', text='Sibling secret.',
            segments=[{'start': 0, 'end': 1, 'text': 'Sibling secret.'}])
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.url('transcription_detail', pk=sibling.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.url('transcription_audio', pk=sibling.pk)).status_code, 404)
        detail = self.client.get(self.url('transcription_detail'))
        self.assertNotContains(detail, str(sibling.pk))

    def test_summary_of_another_transcription_cannot_be_read_through_a_shared_one(self):
        other = Transcription.objects.create(owner=self.owner, status='completed', text='x', segments=[])
        foreign = AIToolResult.objects.create(
            transcription=other, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'completed', 'text': 'Foreign summary.'})
        self.login(self.owner)
        url = self.url('export_summary', summary_id=foreign.pk, format='txt')
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_summary_hidden_when_not_included(self):
        self.viewer_share.include_summary = False
        self.viewer_share.save()
        self.login(self.viewer)
        self.assertNotContains(self.client.get(self.url('transcription_detail')), SUMMARY_SECRET)
        self.assertEqual(self.client.get(self.url('get_summaries')).status_code, 403)

    def test_share_of_another_transcription_cannot_be_changed_through_ones_own(self):
        mine = Transcription.objects.create(owner=self.stranger, status='completed', text='x', segments=[])
        self.login(self.stranger)
        for name in ('share_update', 'share_revoke'):
            response = self.client.post(
                self.url(name, pk=mine.pk, share_id=self.viewer_share.pk), {'role': 'editor'})
            self.assertEqual(response.status_code, 404)
        self.viewer_share.refresh_from_db()
        self.assertEqual(self.viewer_share.role, 'viewer')
        self.assertIsNone(self.viewer_share.revoked_at)

    def test_recipient_cannot_use_their_own_template_or_tags_on_it(self):
        SummaryTemplate.objects.create(owner=self.editor, name='Mine', prompt='x {text}')
        self.login(self.editor)
        self.assertEqual(self.client.post(self.url('generate_summary')).status_code, 403)
        self.assertEqual(self.client.post(self.url('transcription_add_tag'), {'name': 'mine'}).status_code, 403)

    def test_lists_of_the_recipient(self):
        self.login(self.viewer)
        self.assertNotContains(self.client.get(reverse('core:transcription_list')), 'Board meeting')
        self.assertNotContains(self.client.get(reverse('core:dashboard')), 'Board meeting')
        self.assertNotContains(self.client.get(reverse('core:files_list')), 'owner.mp3')
        shared = self.client.get(reverse('core:shared_with_me'))
        self.assertContains(shared, 'Board meeting')
        self.assertContains(shared, 'Olga Owner')
        self.assertNotContains(shared, 'owner-tag')

    def test_search_in_shared_list_cannot_reach_unshared_text(self):
        Transcription.objects.create(
            owner=self.owner, status='completed', title='Private one', text='needle', segments=[])
        self.login(self.viewer)
        response = self.client.get(reverse('core:shared_with_me'), {'search': 'needle'})
        self.assertNotContains(response, 'Private one')

    def test_device_api_and_tag_autocomplete_stay_per_owner(self):
        self.login(self.viewer)
        response = self.client.get(reverse('core:tag_autocomplete'), {'q': 'own'})
        self.assertNotContains(response, 'owner-tag')


class RecipientPageTest(SharingViewsBase):
    def test_viewer_page_has_no_owner_or_editor_controls(self):
        self.login(self.viewer)
        response = self.client.get(self.url('transcription_detail'))
        self.assertContains(response, SECRET)
        self.assertContains(response, 'Olga Owner')
        self.assertContains(response, SUMMARY_SECRET)
        self.assertContains(response, self.url('transcription_audio'))
        html = response.content.decode()
        for gone in ('title-edit-btn"', 'id="tag-form"', 'owner-tag', 'delete-media-btn',
                     self.url('transcription_delete'), self.url('transcription_edit'),
                     self.url('export_transcription', format='txt'), 'data-delete-summary',
                     'generate-summary-form', 'hx-post', self.url('transcription_shares'),
                     reverse('core:file_stream', kwargs={'pk': self.media.pk})):
            self.assertNotIn(gone, html, gone)
        self.assertIn(self.url('share_leave'), html)

    def test_editor_page_can_edit_but_not_own(self):
        self.login(self.editor)
        html = self.client.get(self.url('transcription_detail')).content.decode()
        for present in ('title-edit-btn"', self.url('transcription_edit'), 'hx-post'):
            self.assertIn(present, html, present)
        for gone in ('id="tag-form"', 'delete-media-btn', self.url('transcription_delete'),
                     'generate-summary-form', self.url('export_transcription', format='txt')):
            self.assertNotIn(gone, html, gone)
        edit = self.client.get(self.url('transcription_edit'))
        self.assertContains(edit, self.url('transcription_audio'))
        self.assertNotContains(edit, reverse('core:file_stream', kwargs={'pk': self.media.pk}))

    def test_owner_page_is_as_before_plus_share(self):
        self.login(self.owner)
        html = self.client.get(self.url('transcription_detail')).content.decode()
        for present in ('title-edit-btn"', 'id="tag-form"', 'owner-tag', 'delete-media-btn',
                        self.url('transcription_delete'), self.url('transcription_shares'),
                        reverse('core:file_stream', kwargs={'pk': self.media.pk})):
            self.assertIn(present, html, present)
        self.assertNotIn('id="shared-by"', html)

    def test_recording_withheld(self):
        self.viewer_share.include_audio = False
        self.viewer_share.save()
        self.login(self.viewer)
        response = self.client.get(self.url('transcription_detail'))
        self.assertContains(response, 'The recording is not part of this share.')
        self.assertNotContains(response, 'Media file was deleted')
        self.assertNotContains(response, self.url('transcription_audio'))

    def test_ai_notice_reaches_the_recipient(self):
        self.site.ai_disclosure_transcription_enabled = True
        self.site.ai_disclosure_transcription_text = 'Created by AI - check it.'
        self.site.save()
        self.login(self.viewer)
        self.assertContains(self.client.get(self.url('transcription_detail')), 'Created by AI - check it.')

    def test_retention_shown_is_the_owners(self):
        self.owner.profile.retention_transcriptions_days = 3
        self.owner.profile.save()
        self.viewer.profile.retention_transcriptions_days = None
        self.viewer.profile.save()
        self.login(self.viewer)
        if self.owner.profile.effective_retention_transcriptions_days is None:
            self.skipTest('no retention in this configuration')
        self.assertContains(self.client.get(self.url('transcription_detail')), 'Transcription will be deleted')
        self.assertContains(self.client.get(reverse('core:shared_with_me')), 'Will be deleted on')

    def test_leave(self):
        self.login(self.viewer)
        response = self.client.post(self.url('share_leave'))
        self.assertRedirects(response, reverse('core:shared_with_me'))
        self.assertEqual(self.client.get(self.url('transcription_detail')).status_code, 404)
        self.assertEqual(AuditEvent.objects.filter(event_type=AuditEvent.EventType.SHARE_LEFT).count(), 1)
        self.login(self.owner)
        self.assertEqual(self.client.post(self.url('share_leave')).status_code, 404)

    def test_access_ends_with_deletion(self):
        self.login(self.viewer)
        Transcription.objects.get(pk=self.t.pk).delete()
        self.assertEqual(self.client.get(self.url('transcription_detail')).status_code, 404)
        self.assertNotContains(self.client.get(reverse('core:shared_with_me')), 'Board meeting')

    def test_deleted_media_leaves_the_text_shared(self):
        t = Transcription.objects.get(pk=self.t.pk)
        t.snapshot_media_metadata('retention')
        t.save()
        self.media.delete()
        self.login(self.viewer)
        self.assertContains(self.client.get(self.url('transcription_detail')), SECRET)
        self.assertEqual(self.client.get(self.url('transcription_audio')).status_code, 404)


class OwnerSharingPageTest(SharingViewsBase):
    def test_share_by_exact_email(self):
        self.login(self.owner)
        response = self.client.post(self.url('transcription_shares'), {
            'email': 'Stranger@example.com', 'role': 'editor', 'include_summary': '1'})
        self.assertRedirects(response, self.url('transcription_shares'))
        share = Share.objects.active().get(recipient=self.stranger)
        self.assertEqual((share.role, share.include_summary, share.include_audio), ('editor', True, False))
        page = self.client.get(self.url('transcription_shares'))
        self.assertContains(page, 'Standa Stranger')

    def test_unknown_and_outside_addresses_get_the_same_answer(self):
        self.make_user('outsider', organization=None)
        self.login(self.owner)
        answers = []
        for email in ('nobody@example.com', 'outsider@example.com', 'owner@example.com'):
            response = self.client.post(self.url('transcription_shares'), {'email': email, 'role': 'viewer'},
                                        follow=True)
            answers.append([str(m) for m in response.context['messages']])
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0], answers[2])
        self.assertEqual(Share.objects.count(), 2)

    def test_update_and_revoke(self):
        self.login(self.owner)
        self.client.post(self.url('share_update', share_id=self.viewer_share.pk),
                         {'role': 'editor', 'include_audio': '1'})
        self.viewer_share.refresh_from_db()
        self.assertEqual((self.viewer_share.role, self.viewer_share.include_summary), ('editor', False))
        self.client.post(self.url('share_revoke', share_id=self.viewer_share.pk))
        self.viewer_share.refresh_from_db()
        self.assertIsNotNone(self.viewer_share.revoked_at)
        self.assertEqual(self.client.post(
            self.url('share_revoke', share_id=self.viewer_share.pk)).status_code, 404)

    def test_recipient_lookup_endpoint(self):
        self.login(self.owner)
        url = reverse('core:share_recipients')
        self.assertEqual(self.client.get(url, {'q': 'stan'}).json(), {'results': []})
        self.site.sharing_recipient_lookup = 'directory'
        self.site.save()
        self.assertEqual(self.client.get(url, {'q': 'stan'}).json()['results'][0]['email'],
                         'stranger@example.com')

    def test_suspended_recipient_is_marked(self):
        self.viewer.profile.organization = None
        self.viewer.profile.save()
        self.login(self.owner)
        self.assertContains(self.client.get(self.url('transcription_shares')), 'cannot open the transcription')


class SharingOffTest(SharingViewsBase):
    """With the switch off (the default) nothing of sharing exists."""

    def setUp(self):
        super().setUp()
        self.site.sharing_enabled = False
        self.site.save()

    def test_default_is_off(self):
        from core.models import SiteSettings
        self.assertFalse(SiteSettings._meta.get_field('sharing_enabled').default)

    def test_owner_sees_no_trace_of_sharing(self):
        self.login(self.owner)
        html = self.client.get(self.url('transcription_detail')).content.decode()
        self.assertNotIn(self.url('transcription_shares'), html)
        self.assertNotContains(self.client.get(reverse('core:transcription_list')), 'Shared with me')
        for name in ('transcription_shares',):
            self.assertEqual(self.client.get(self.url(name)).status_code, 404)
        self.assertEqual(self.client.get(reverse('core:shared_with_me')).status_code, 404)
        self.assertEqual(self.client.post(self.url('transcription_shares'),
                                          {'email': 'stranger@example.com', 'role': 'viewer'}).status_code, 404)
        self.assertEqual(self.client.get(reverse('core:share_recipients'), {'q': 'stan'}).json(),
                         {'results': []})

    def test_existing_shares_give_nothing(self):
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.url('transcription_detail')).status_code, 404)
        self.assertEqual(self.client.get(self.url('transcription_audio')).status_code, 404)

    def test_account_without_organization_has_no_sharing(self):
        self.site.sharing_enabled = True
        self.site.save()
        local = self.make_user('local', organization=None)
        mine = Transcription.objects.create(owner=local, status='completed', text='x', segments=[])
        self.login(local)
        self.assertNotIn(self.url('transcription_shares', pk=mine.pk),
                         self.client.get(self.url('transcription_detail', pk=mine.pk)).content.decode())
        self.assertEqual(self.client.get(self.url('transcription_shares', pk=mine.pk)).status_code, 404)
        self.assertEqual(self.client.get(reverse('core:shared_with_me')).status_code, 404)


class SharedAuditTest(SharingViewsBase):
    def count(self, event_type):
        return AuditEvent.objects.filter(event_type=event_type).count()

    def test_open_play_and_edit_by_a_recipient_are_logged_once_per_interval(self):
        self.login(self.editor)
        for _ in range(3):
            self.client.get(self.url('transcription_detail'))
            self.client.get(self.url('transcription_audio'))
            self.client.post(self.url('transcription_save'), {'segment_index': '1', 'text': f'Edit {_}.'})
        self.assertEqual(self.count(AuditEvent.EventType.SHARED_OPEN), 1)
        self.assertEqual(self.count(AuditEvent.EventType.SHARED_PLAY), 1)
        self.assertEqual(self.count(AuditEvent.EventType.SHARED_EDIT), 1)
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.SHARED_OPEN)
        self.assertEqual(event.user, self.editor)
        self.assertEqual(event.details['owner_id'], self.owner.pk)
        self.assertNotIn('Board', str(event.details))

    def test_owner_is_not_logged(self):
        self.login(self.owner)
        self.client.get(self.url('transcription_detail'))
        self.client.post(self.url('transcription_save'), {'segment_index': '1', 'text': 'Edit.'})
        self.assertEqual(AuditEvent.objects.filter(event_type__startswith='shared_').count(), 0)

    def test_refused_edit_is_not_logged(self):
        self.login(self.viewer)
        self.client.post(self.url('transcription_save'), {'segment_index': '1', 'text': 'Edit.'})
        self.assertEqual(self.count(AuditEvent.EventType.SHARED_EDIT), 0)


class ReviewFindingsTest(SharingViewsBase):
    """Cases found in review of the first version."""

    def test_edit_waiting_for_the_lock_is_refused_once_the_share_ended(self):
        from django.core.exceptions import PermissionDenied
        from django.http import Http404
        from core.access import still_allowed
        authorize = still_allowed(self.editor, 'edit')
        revisions.edit_segment(self.t.pk, self.editor, 0, text='While shared.', authorize=authorize)
        self.editor_share.role = 'viewer'
        self.editor_share.save()
        with self.assertRaises(PermissionDenied):
            revisions.edit_segment(self.t.pk, self.editor, 0, text='Too late.', authorize=authorize)
        sharing.revoke(self.editor_share, self.owner)
        with self.assertRaises(Http404):
            revisions.toggle_flag(self.t.pk, 0, authorize=still_allowed(self.editor, 'flag'))
        t = Transcription.objects.get(pk=self.t.pk)
        self.assertEqual(t.segments[0]['text'], 'While shared.')
        self.assertFalse(t.segments[0].get('flagged'))

    def test_owner_and_editor_changing_one_sentence_conflict(self):
        self.login(self.editor)
        revisions.edit_segment(self.t.pk, self.owner, 1, text='By the owner.')
        response = self.client.post(
            self.url('transcription_save'), {'segment_index': '1', 'text': 'By the editor.', 'revision': '0'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['author'], 'Olga Owner')
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).segments[1]['text'], 'By the owner.')

    def test_recording_of_another_owner_is_never_played_through_a_transcription(self):
        foreign = MediaFile.objects.create(
            owner=self.stranger, file='uploads/foreign.mp3', original_filename='foreign.mp3',
            mime_type='audio/mpeg', file_size=10)
        Transcription.objects.filter(pk=self.t.pk).update(media_file=foreign)
        for user in (self.owner, self.viewer):
            self.login(user)
            self.assertEqual(self.client.get(self.url('transcription_audio')).status_code, 404)
            self.assertNotContains(self.client.get(self.url('transcription_detail')),
                                   self.url('transcription_audio'))

    def test_recipient_gets_finished_summaries_without_the_owners_names(self):
        template = SummaryTemplate.objects.create(owner=self.owner, name='Client Novak', prompt='x {text}')
        self.summary.template = template
        self.summary.save()
        AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY, template=template,
            result={'status': 'failed', 'error': 'Model crashed on Client Novak'})
        self.login(self.viewer)
        detail = self.client.get(self.url('transcription_detail'))
        self.assertContains(detail, SUMMARY_SECRET)
        self.assertNotContains(detail, 'Client Novak')
        data = self.client.get(self.url('get_summaries')).json()
        self.assertEqual(len(data['summaries']), 1)
        self.assertNotIn('Client Novak', str(data))
        self.login(self.owner)
        self.assertContains(self.client.get(self.url('transcription_detail')), 'Client Novak')
        self.assertEqual(len(self.client.get(self.url('get_summaries')).json()['summaries']), 2)

    def test_lookup_is_get_only(self):
        self.site.sharing_recipient_lookup = 'directory'
        self.site.save()
        self.login(self.owner)
        self.assertEqual(self.client.post(reverse('core:share_recipients') + '?q=stan').status_code, 405)

    def test_bad_role_answers_the_same_for_a_colleague_and_a_stranger_address(self):
        self.login(self.owner)
        answers = []
        for email in ('stranger@example.com', 'nobody@example.com'):
            response = self.client.post(self.url('transcription_shares'),
                                        {'email': email, 'role': 'owner'}, follow=True)
            answers.append([str(m) for m in response.context['messages']])
        self.assertEqual(answers[0], answers[1])

    def test_owner_can_narrow_a_share_after_the_editor_role_was_switched_off(self):
        self.site.sharing_max_role = 'viewer'
        self.site.save()
        self.login(self.owner)
        self.client.post(self.url('share_update', share_id=self.editor_share.pk),
                         {'role': 'editor', 'include_summary': '1'})
        self.editor_share.refresh_from_db()
        self.assertFalse(self.editor_share.include_audio)
        self.client.post(self.url('share_update', share_id=self.viewer_share.pk), {'role': 'editor'})
        self.viewer_share.refresh_from_db()
        self.assertEqual(self.viewer_share.role, 'viewer')

    def test_suspended_recipient_address_is_not_shown(self):
        self.viewer.profile.organization = None
        self.viewer.profile.save()
        self.login(self.owner)
        page = self.client.get(self.url('transcription_shares'))
        self.assertNotContains(page, 'viewer@example.com')
        self.assertContains(page, 'editor@example.com')

    def test_account_without_a_profile_row_has_no_access(self):
        from core.models import UserProfile
        UserProfile.objects.filter(user=self.viewer).delete()
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.url('transcription_detail')).status_code, 404)

    def test_flag_by_an_editor_is_audited(self):
        self.login(self.editor)
        self.client.post(self.url('transcription_toggle_flag'), {'segment_index': '0'})
        self.assertEqual(AuditEvent.objects.filter(event_type=AuditEvent.EventType.SHARED_EDIT).count(), 1)

    def test_admin_action_needs_a_superuser(self):
        from django.contrib import admin
        from django.test import RequestFactory
        model_admin = admin.site._registry[Share]
        request = RequestFactory().get('/')
        request.user = self.make_user('staff', is_staff=True)
        self.assertNotIn('revoke_selected', model_admin.get_actions(request))
        request.user = self.make_user('root', is_staff=True, is_superuser=True)
        self.assertIn('revoke_selected', model_admin.get_actions(request))

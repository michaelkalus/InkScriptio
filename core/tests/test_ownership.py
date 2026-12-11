"""Transfer of transcriptions to another owner (administrator's action)."""
from django.urls import reverse

from accounts.models import AuditEvent, Organization
from core import ownership, revisions, sharing
from core.access import Role, get_access
from core.models import (
    AIToolResult, Automation, AutomationRun, MediaFile, Share, ShareMember, Tag, Transcription,
)
from core.ownership import TransferError
from core.tests.sharing_base import SECRET, SharingTestCase


class TransferTest(SharingTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.make_user('root', is_staff=True, is_superuser=True)

    def move(self, new_owner, ids=None):
        return ownership.transfer(ids or [self.t.pk], new_owner, self.admin)

    def test_transcription_moves_with_everything_that_belongs_to_it(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Second, corrected.')
        result = self.move(self.stranger)
        self.assertEqual((result['moved'], result['files'], result['skipped']), (1, 1, {}))
        t = Transcription.objects.get(pk=self.t.pk)
        self.assertEqual(t.owner, self.stranger)
        self.assertEqual(MediaFile.objects.get(pk=self.media.pk).owner, self.stranger)
        self.assertTrue(AIToolResult.objects.filter(pk=self.summary.pk, transcription=t).exists())
        self.assertEqual(t.revisions.count(), 1)
        self.assertTrue(get_access(self.stranger, t).is_owner)
        self.assertEqual(get_access(self.owner, t).role, Role.NONE)
        self.assertFalse(Transcription.objects.accessible_to(self.owner).exists())

    def test_only_a_superuser_moves_anything_even_called_directly(self):
        for actor in (self.owner, self.make_user('staff', is_staff=True), None):
            with self.assertRaises(TransferError) as caught:
                ownership.transfer([self.t.pk], self.stranger, actor)
            self.assertEqual(caught.exception.code, 'not_allowed')
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)

    def test_recording_with_a_transcription_of_a_third_owner_stays(self):
        """Nothing of another owner is left pointing at a recording that moved."""
        foreign = Transcription.objects.create(
            owner=self.editor, media_file=self.media, status='completed', text='x', segments=[])
        result = self.move(self.stranger)
        self.assertEqual((result['moved'], result['files']), (0, 0))
        self.assertEqual(result['skipped'], {'recording_in_use': 1})
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)
        self.assertEqual(MediaFile.objects.get(pk=self.media.pk).owner, self.owner)
        self.assertEqual(Transcription.objects.get(pk=foreign.pk).owner, self.editor)
        # The new owner's own transcription of that recording is no obstacle
        foreign.owner = self.stranger
        foreign.save()
        result = self.move(self.stranger)
        self.assertEqual((result['moved'], result['files']), (1, 1))

    def test_transfer_all_leaves_what_was_moved_elsewhere_meanwhile(self):
        """Another transfer won the race: the transcription is no longer the source's."""
        ids = [self.t.pk]
        Transcription.objects.filter(pk=self.t.pk).update(owner=self.editor)
        result = ownership.transfer(ids, self.stranger, self.admin, expected_owner=self.owner)
        self.assertEqual(result['moved'], 0)
        self.assertEqual(result['skipped'], {'changed': 1})
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.editor)

    def test_downloading_and_chunk_retry_keep_a_transcription_in_place(self):
        from django.utils import timezone
        Transcription.objects.filter(pk=self.t.pk).update(status=Transcription.Status.DOWNLOADING)
        self.assertEqual(self.move(self.stranger)['skipped'], {'in_progress': 1})
        Transcription.objects.filter(pk=self.t.pk).update(
            status='completed',
            failed_chunks=[{'index': 1, 'retry_requested_at': timezone.now().isoformat()}])
        self.assertEqual(self.move(self.stranger)['skipped'], {'in_progress': 1})
        Transcription.objects.filter(pk=self.t.pk).update(failed_chunks=[{'index': 1}])
        self.assertEqual(self.move(self.stranger)['moved'], 1)

    def test_ownerless_row_is_skipped_and_the_rest_moves(self):
        lost = Transcription.objects.create(owner=None, status='completed', text='x', segments=[])
        result = self.move(self.stranger, ids=[self.t.pk, lost.pk])
        self.assertEqual((result['moved'], result['skipped']), (1, {'no_owner': 1}))

    def test_device_upload_key_the_new_owner_already_uses_is_dropped(self):
        Transcription.objects.create(owner=self.stranger, status='completed', text='x', segments=[],
                                     api_upload_key='dev-1:rec-1')
        Transcription.objects.filter(pk=self.t.pk).update(api_upload_key='dev-1:rec-1')
        self.assertEqual(self.move(self.stranger)['moved'], 1)
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).api_upload_key, '')

    def test_transfer_writes_no_model_change_entry_with_the_title(self):
        from auditlog.models import LogEntry
        before = LogEntry.objects.count()
        self.move(self.stranger)
        fresh = LogEntry.objects.order_by('-pk')[:LogEntry.objects.count() - before]
        self.assertFalse([entry for entry in fresh
                          if entry.content_type.model in ('transcription', 'mediafile')])

    def test_new_owner_deactivated_meanwhile_is_refused(self):
        """The check runs on the row read under the lock, not on the object passed in."""
        from django.contrib.auth.models import User
        stale = User.objects.get(pk=self.stranger.pk)
        User.objects.filter(pk=self.stranger.pk).update(is_active=False)
        with self.assertRaises(TransferError) as caught:
            ownership.transfer([self.t.pk], stale, self.admin)
        self.assertEqual(caught.exception.code, 'inactive')

    def test_former_owner_cannot_delete_or_tag_after_the_transfer(self):
        self.move(self.stranger)
        self.client.force_login(self.owner)
        url = reverse('core:transcription_delete', kwargs={'pk': self.t.pk})
        self.assertEqual(self.client.post(url).status_code, 404)
        from django.http import Http404
        from core.views import _locked_for
        with self.assertRaises(Http404):  # what a request let in before the transfer meets
            _locked_for(self.owner, self.t.pk, 'delete')
        with self.assertRaises(Http404):
            _locked_for(self.owner, self.t.pk, 'manage_tags')
        self.assertTrue(Transcription.objects.filter(pk=self.t.pk).exists())

    def test_retention_cleanup_leaves_what_no_longer_belongs_to_the_account(self):
        """The cleanup decides each row again: a moved transcription follows its new owner."""
        import datetime
        from django.utils import timezone
        from core.tasks import cleanup_expired_files
        old = timezone.now() - datetime.timedelta(days=400)
        Transcription.objects.filter(pk=self.t.pk).update(created_at=old)
        MediaFile.objects.filter(pk=self.media.pk).update(created_at=old)
        self.owner.profile.retention_files_days = 30
        self.owner.profile.retention_transcriptions_days = 30
        self.owner.profile.save()
        self.move(self.stranger)  # the new owner keeps things for the default period
        self.site.default_retention_files_days = None
        self.site.default_retention_transcriptions_days = None
        self.site.save()
        cleanup_expired_files()
        self.assertTrue(Transcription.objects.filter(pk=self.t.pk).exists())
        self.assertTrue(MediaFile.objects.filter(pk=self.media.pk).exists())
        ownership.transfer([self.t.pk], self.owner, self.admin)
        cleanup_expired_files()
        self.assertFalse(Transcription.objects.filter(pk=self.t.pk).exists())
        self.assertFalse(MediaFile.objects.filter(pk=self.media.pk).exists())

    def test_tags_follow_by_name(self):
        existing = Tag.objects.create(name='owner-tag', owner=self.stranger)
        other = Transcription.objects.create(
            owner=self.owner, status='completed', text='x', segments=[])
        shared_tag = Tag.objects.create(name='kept', owner=self.owner)
        self.t.tags.add(shared_tag)
        other.tags.add(shared_tag)
        self.move(self.stranger)
        t = Transcription.objects.get(pk=self.t.pk)
        self.assertEqual({(tag.name, tag.owner) for tag in t.tags.all()},
                         {('owner-tag', self.stranger), ('kept', self.stranger)})
        self.assertIn(existing, t.tags.all())  # the new owner's tag of that name is reused
        self.assertFalse(Tag.objects.filter(pk=self.tag.pk).exists())  # orphan of the former owner
        self.assertTrue(Tag.objects.filter(pk=shared_tag.pk).exists())  # still used by the former owner

    def test_shares_stay_inside_one_organization(self):
        result = self.move(self.stranger)
        self.assertEqual(result['shares_ended'], 0)
        t = Transcription.objects.get(pk=self.t.pk)
        self.assertEqual(get_access(self.viewer, t).role, Role.VIEWER)
        self.assertEqual(get_access(self.editor, t).role, Role.EDITOR)

    def test_share_of_the_new_owner_ends(self):
        result = self.move(self.viewer)
        self.assertEqual(result['shares_ended'], 1)
        self.viewer_share.refresh_from_db()
        self.assertIsNotNone(self.viewer_share.revoked_at)
        t = Transcription.objects.get(pk=self.t.pk)
        self.assertTrue(get_access(self.viewer, t).is_owner)
        self.assertEqual(get_access(self.editor, t).role, Role.EDITOR)
        self.assertFalse(Transcription.objects.shared_with(self.viewer).exists())

    def test_shares_end_when_the_new_owner_is_in_another_organization_or_none(self):
        for organization in (Organization.objects.create(name='Other'), None):
            self.t.owner = self.owner
            self.t.save()
            Share.objects.all().delete()
            Share.objects.create(transcription=self.t, recipient=self.viewer, role='viewer')
            target = self.make_user(f'target-{organization}', organization=organization)
            result = self.move(target)
            self.assertEqual(result['shares_ended'], 1)
            self.assertFalse(Share.objects.active().exists())
            self.assertEqual(get_access(self.viewer, Transcription.objects.get(pk=self.t.pk)).role, Role.NONE)

    def test_link_for_the_organization_survives_in_the_same_organization(self):
        self.site.sharing_org_links_enabled = True
        self.site.save()
        _share, token = sharing.create_org_link(self.t, self.owner, 'viewer')
        sharing.join_org_link(self.stranger, token)
        third = self.make_user('third')
        sharing.join_org_link(third, token)
        self.move(self.stranger)
        t = Transcription.objects.get(pk=self.t.pk)
        self.assertFalse(ShareMember.objects.filter(user=self.stranger).exists())
        self.assertEqual(get_access(third, t).role, Role.VIEWER)
        self.assertTrue(get_access(self.stranger, t).is_owner)

    def test_suspended_shares_of_a_deactivated_owner_work_again(self):
        self.owner.is_active = False
        self.owner.save()
        self.assertEqual(get_access(self.viewer, self.t).role, Role.NONE)
        self.move(self.stranger)
        self.assertEqual(get_access(self.viewer, Transcription.objects.get(pk=self.t.pk)).role, Role.VIEWER)

    def test_other_transcriptions_of_the_recording_move_too(self):
        sibling = Transcription.objects.create(
            owner=self.owner, media_file=self.media, status='completed', text='Sibling.', segments=[])
        result = self.move(self.stranger)
        self.assertEqual((result['moved'], result['files']), (2, 1))
        self.assertEqual(Transcription.objects.get(pk=sibling.pk).owner, self.stranger)

    def test_recording_in_use_keeps_everything_in_place(self):
        Transcription.objects.create(
            owner=self.owner, media_file=self.media, status='processing', text='', segments=[])
        result = self.move(self.stranger)
        self.assertEqual(result['moved'], 0)
        self.assertEqual(result['skipped'], {'in_progress': 1, 'recording_in_use': 1})
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)
        self.assertEqual(MediaFile.objects.get(pk=self.media.pk).owner, self.owner)
        self.assertEqual(Share.objects.active().count(), 2)
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.OWNERSHIP_TRANSFERRED).exists())

    def test_transcription_of_somebody_else_on_the_same_file_is_left_alone(self):
        foreign = Transcription.objects.create(
            owner=self.editor, media_file=self.media, status='completed', text='Foreign.', segments=[])
        self.move(self.stranger)
        self.assertEqual(Transcription.objects.get(pk=foreign.pk).owner, self.editor)

    def test_device_notes_and_own_transcriptions_are_skipped(self):
        note = Transcription.objects.create(
            owner=self.owner, status='completed', text='Note.', segments=[], is_ephemeral=True)
        mine = Transcription.objects.create(
            owner=self.stranger, status='completed', text='Mine.', segments=[])
        result = self.move(self.stranger, [note.pk, mine.pk])
        self.assertEqual((result['moved'], result['skipped']), (0, {'device_note': 1}))
        self.assertEqual(Transcription.objects.get(pk=note.pk).owner, self.owner)

    def test_new_owner_must_be_an_active_regular_account(self):
        gone = self.make_user('gone', is_active=False)
        demo = self.make_user('demo')
        self.site.demo_user = demo
        self.site.save()
        for target, code in ((gone, 'inactive'), (None, 'inactive'), (demo, 'demo')):
            with self.assertRaises(TransferError) as caught:
                self.move(target)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)

    def test_automation_runs(self):
        automation = Automation.objects.create(
            owner=self.owner, name='Mine', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        run = AutomationRun.objects.create(
            automation=automation, transcription=self.t, status=AutomationRun.Status.RUNNING)
        result = self.move(self.stranger)
        self.assertEqual(result['skipped'], {'automation_running': 1})
        run.status = AutomationRun.Status.COMPLETED
        run.save()
        self.assertEqual(self.move(self.stranger)['moved'], 1)
        self.assertFalse(AutomationRun.objects.filter(pk=run.pk).exists())

    def test_extracted_from_does_not_point_across_owners(self):
        video = MediaFile.objects.create(
            owner=self.owner, file='uploads/v.mp4', original_filename='v.mp4',
            mime_type='video/mp4', file_size=10)
        self.media.extracted_from = video
        self.media.save()
        derived = MediaFile.objects.create(
            owner=self.owner, file='uploads/d.mp3', original_filename='d.mp3',
            mime_type='audio/mpeg', file_size=10, extracted_from=self.media)
        self.move(self.stranger)
        self.assertIsNone(MediaFile.objects.get(pk=self.media.pk).extracted_from)
        self.assertIsNone(MediaFile.objects.get(pk=derived.pk).extracted_from)
        self.assertEqual(MediaFile.objects.get(pk=video.pk).owner, self.owner)

    def test_transfer_all(self):
        second = Transcription.objects.create(owner=self.owner, status='completed', text='B', segments=[])
        note = Transcription.objects.create(
            owner=self.owner, status='completed', text='N', segments=[], is_ephemeral=True)
        result = ownership.transfer_all(self.owner, self.stranger, self.admin)
        self.assertEqual(result['moved'], 2)
        self.assertEqual(set(Transcription.objects.filter(owner=self.stranger)), {self.t, second})
        self.assertEqual(Transcription.objects.get(pk=note.pk).owner, self.owner)
        with self.assertRaises(TransferError):
            ownership.transfer_all(self.owner, self.owner, self.admin)

    def test_audit_holds_ids_only(self):
        self.move(self.stranger)
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.OWNERSHIP_TRANSFERRED)
        self.assertEqual(event.user, self.admin)
        self.assertEqual(event.details, {
            'transcription_id': str(self.t.pk), 'from_user_id': self.owner.pk,
            'to_user_id': self.stranger.pk, 'media_file_id': str(self.media.pk)})
        everything = str(list(AuditEvent.objects.values_list('details', flat=True)))
        self.assertNotIn(SECRET, everything)
        self.assertNotIn('Board meeting', everything)
        self.assertNotIn('owner.mp3', everything)


class TransferAdminTest(SharingTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.make_user('root', is_staff=True, is_superuser=True)

    def test_actions_need_a_superuser(self):
        from django.contrib import admin
        from django.contrib.auth.models import User
        from django.test import RequestFactory
        request = RequestFactory().get('/')
        for model, action in ((Transcription, 'transfer_ownership'), (User, 'transfer_transcriptions')):
            model_admin = admin.site._registry[model]
            request.user = self.make_user(f'staff-{action}', is_staff=True)
            self.assertNotIn(action, model_admin.get_actions(request))
            request.user = self.admin
            self.assertIn(action, model_admin.get_actions(request))

    def test_transcription_action_asks_for_the_new_owner_then_moves(self):
        self.login(self.admin)
        url = reverse('admin:core_transcription_changelist')
        data = {'action': 'transfer_ownership', '_selected_action': [str(self.t.pk)]}
        page = self.client.post(url, data)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'name="new_owner"')
        self.assertContains(page, 'stranger@example.com')
        self.assertNotContains(page, SECRET)
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)
        response = self.client.post(url, {**data, 'apply': '1', 'new_owner': str(self.stranger.pk)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.stranger)

    def test_missing_or_inactive_new_owner_moves_nothing(self):
        self.login(self.admin)
        url = reverse('admin:core_transcription_changelist')
        gone = self.make_user('gone', is_active=False)
        for value in ('', str(gone.pk), '999999'):
            self.client.post(url, {'action': 'transfer_ownership', '_selected_action': [str(self.t.pk)],
                                   'apply': '1', 'new_owner': value})
            self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)

    def test_user_action_moves_everything_of_one_user(self):
        self.login(self.admin)
        url = reverse('admin:auth_user_changelist')
        data = {'action': 'transfer_transcriptions', '_selected_action': [str(self.owner.pk)]}
        page = self.client.post(url, data)
        self.assertContains(page, 'name="new_owner"')
        self.assertNotContains(page, f'<option value="{self.owner.pk}">')
        self.client.post(url, {**data, 'apply': '1', 'new_owner': str(self.stranger.pk)})
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.stranger)

    def test_user_action_takes_one_user(self):
        self.login(self.admin)
        self.client.post(reverse('admin:auth_user_changelist'), {
            'action': 'transfer_transcriptions',
            '_selected_action': [str(self.owner.pk), str(self.viewer.pk)],
            'apply': '1', 'new_owner': str(self.stranger.pk)})
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)

    def test_staff_without_superuser_cannot_post_the_action(self):
        staff = self.make_user('staff', is_staff=True)
        from django.contrib.auth.models import Permission
        staff.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='core', content_type__model='transcription'))
        self.login(staff)
        self.client.post(reverse('admin:core_transcription_changelist'), {
            'action': 'transfer_ownership', '_selected_action': [str(self.t.pk)],
            'apply': '1', 'new_owner': str(self.stranger.pk)})
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).owner, self.owner)

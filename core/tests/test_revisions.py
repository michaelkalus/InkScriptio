"""Edit history of a transcription and protection against silent overwrites."""

from unittest import mock

from auditlog.registry import auditlog
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core import revisions
from core.models import Transcription, TranscriptionRevision


def make_transcription(owner):
    return Transcription.objects.create(
        owner=owner, status=Transcription.Status.COMPLETED, text='First. Second. Third.',
        title='Meeting',
        segments=[
            {'start': 0.0, 'end': 1.0, 'text': 'First.', 'speaker': 'SPEAKER_00'},
            {'start': 1.0, 'end': 2.0, 'text': 'Second.', 'speaker': 'SPEAKER_01'},
            {'start': 2.0, 'end': 3.0, 'text': 'Third.', 'speaker': 'SPEAKER_00'},
        ],
    )


class RevisionBase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            'owner', 'owner@example.com', 'pw-owner-1', first_name='Olga', last_name='Owner')
        self.other = User.objects.create_user('other', 'other@example.com', 'pw-other-1')
        self.t = make_transcription(self.owner)
        self.client.login(username='owner', password='pw-owner-1')
        self.save_url = reverse('core:transcription_save', kwargs={'pk': self.t.pk})

    def reload(self):
        self.t.refresh_from_db()
        return self.t


class SegmentEditTest(RevisionBase):
    def test_edit_records_old_and_new_value_and_the_editor(self):
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Second, fixed.', 'revision': '0'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['X-Transcription-Revision'], '1')
        t = self.reload()
        self.assertEqual(t.segments[1]['text'], 'Second, fixed.')
        self.assertEqual(t.text, 'First. Second, fixed. Third.')
        self.assertEqual(t.revision, 1)
        self.assertEqual(t.last_edited_by, self.owner)
        self.assertIsNotNone(t.last_edited_at)
        revision = t.revisions.get()
        self.assertEqual(revision.number, 1)
        self.assertEqual(revision.author, self.owner)
        self.assertEqual(revision.author_name, 'Olga Owner')
        self.assertEqual(revision.kind, TranscriptionRevision.Kind.SEGMENT)
        self.assertEqual(revision.changes['items'], [
            {'index': 1, 'field': 'text', 'old': 'Second.', 'new': 'Second, fixed.'}])

    def test_saving_the_same_text_records_nothing(self):
        self.client.post(self.save_url, {'segment_index': '1', 'text': 'Second.', 'revision': '0'})
        self.assertEqual(self.reload().revision, 0)
        self.assertFalse(self.t.revisions.exists())

    def test_request_without_revision_works_as_before(self):
        revisions.edit_segment(self.t.pk, self.other, 1, text='Changed by someone else.')
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.reload().segments[1]['text'], 'Mine.')
        self.assertEqual(self.t.revisions.count(), 2)

    def test_speaker_of_one_segment(self):
        self.client.post(self.save_url, {'segment_index': '0', 'speaker': 'Anna', 'revision': '0'})
        self.assertEqual(self.reload().segments[0]['speaker'], 'Anna')
        self.assertEqual(self.t.revisions.get().changes['items'][0]['field'], 'speaker')
        self.client.post(self.save_url, {'segment_index': '0', 'speaker': '', 'revision': '1'})
        self.assertIsNone(self.reload().segments[0]['speaker'])

    def test_invalid_index(self):
        response = self.client.post(self.save_url, {'segment_index': '9', 'text': 'x'})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.t.revisions.exists())


class ConflictTest(RevisionBase):
    def test_same_segment_changed_meanwhile_is_a_conflict(self):
        revisions.edit_segment(self.t.pk, self.other, 1, text='Changed by someone else.')
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.', 'revision': '0'})
        self.assertEqual(response.status_code, 409)
        data = response.json()
        self.assertEqual(data['text'], 'Changed by someone else.')
        self.assertEqual(data['author'], 'other')
        self.assertEqual(data['revision'], 1)
        self.assertEqual(self.reload().segments[1]['text'], 'Changed by someone else.')
        self.assertEqual(self.t.revisions.count(), 1)

    def test_overwriting_on_purpose_with_the_current_revision(self):
        revisions.edit_segment(self.t.pk, self.other, 1, text='Changed by someone else.')
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.', 'revision': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.reload().segments[1]['text'], 'Mine.')

    def test_another_segment_changed_meanwhile_is_no_conflict(self):
        revisions.edit_segment(self.t.pk, self.other, 0, text='Other sentence.')
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.', 'revision': '0'})
        self.assertEqual(response.status_code, 200)
        t = self.reload()
        self.assertEqual(t.segments[0]['text'], 'Other sentence.')
        self.assertEqual(t.segments[1]['text'], 'Mine.')
        self.assertEqual(t.text, 'Other sentence. Mine. Third.')

    def test_full_text_and_rename_conflict_with_any_newer_edit(self):
        revisions.edit_segment(self.t.pk, self.other, 0, text='Other sentence.')
        response = self.client.post(self.save_url, {'text': 'All new.', 'revision': '0'})
        self.assertEqual(response.status_code, 409)
        self.assertIn('other', response.content.decode())
        response = self.client.post(
            reverse('core:transcription_rename_speaker', kwargs={'pk': self.t.pk}),
            {'old_name': 'SPEAKER_00', 'new_name': 'Anna', 'revision': '0'})
        self.assertEqual(response.status_code, 409)
        t = self.reload()
        self.assertEqual(len(t.segments), 3)
        self.assertEqual(t.segments[2]['speaker'], 'SPEAKER_00')

    def test_segment_edit_conflicts_with_a_newer_rename(self):
        revisions.rename_speaker(self.t.pk, self.other, 'SPEAKER_00', 'Anna')
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.', 'revision': '0'})
        self.assertEqual(response.status_code, 409)

    def test_title_only_conflicts_with_a_newer_title(self):
        revisions.edit_segment(self.t.pk, self.other, 0, text='Other sentence.')
        self.assertEqual(self.client.post(self.save_url, {'title': 'Mine', 'revision': '0'}).status_code, 200)
        revisions.set_title(self.t.pk, self.other, 'Theirs')
        self.assertEqual(self.client.post(self.save_url, {'title': 'Mine again', 'revision': '2'}).status_code, 409)
        self.assertEqual(self.reload().title, 'Theirs')

    def test_flag_is_not_versioned_and_never_conflicts(self):
        flag_url = reverse('core:transcription_toggle_flag', kwargs={'pk': self.t.pk})
        self.assertEqual(self.client.post(flag_url, {'segment_index': '1'}).status_code, 200)
        t = self.reload()
        self.assertTrue(t.segments[1]['flagged'])
        self.assertEqual(t.revision, 0)
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.', 'revision': '0'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.reload().segments[1]['flagged'])


class WholeTextAndRenameTest(RevisionBase):
    def test_rename_records_the_segments_it_changed(self):
        response = self.client.post(
            reverse('core:transcription_rename_speaker', kwargs={'pk': self.t.pk}),
            {'old_name': 'SPEAKER_00', 'new_name': 'Anna', 'revision': '0'})
        self.assertEqual(response.status_code, 200)
        revision = self.reload().revisions.get()
        self.assertEqual(revision.kind, TranscriptionRevision.Kind.RENAME_SPEAKER)
        self.assertEqual([i['index'] for i in revision.changes['items']], [0, 2])

    def test_unknown_speaker_is_404_and_records_nothing(self):
        response = self.client.post(
            reverse('core:transcription_rename_speaker', kwargs={'pk': self.t.pk}),
            {'old_name': 'Nobody', 'new_name': 'Anna'})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(self.t.revisions.exists())

    def test_full_text_keeps_the_previous_segments(self):
        response = self.client.post(self.save_url, {'text': 'All new.', 'revision': '0'})
        self.assertEqual(response.status_code, 200)
        t = self.reload()
        self.assertEqual(len(t.segments), 1)
        revision = t.revisions.get()
        self.assertEqual(revision.kind, TranscriptionRevision.Kind.FULL_TEXT)
        self.assertEqual(len(revision.changes['before']['segments']), 3)
        self.assertEqual(revision.changes['before']['text'], 'First. Second. Third.')


class RestoreTest(RevisionBase):
    def restore(self, number, user=None):
        return self.client.post(
            reverse('core:transcription_restore', kwargs={'pk': self.t.pk, 'number': number}))

    def test_restore_segment_writes_a_new_revision(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Wrong.')
        self.assertEqual(self.restore(1).status_code, 302)
        t = self.reload()
        self.assertEqual(t.segments[1]['text'], 'Second.')
        self.assertEqual(t.text, 'First. Second. Third.')
        self.assertEqual(t.revision, 2)
        latest = t.revisions.first()
        self.assertEqual(latest.kind, TranscriptionRevision.Kind.RESTORE)
        self.assertEqual(latest.restored_from, 1)
        self.assertEqual(latest.changes['items'][0]['old'], 'Wrong.')

    def test_restore_rename_touches_only_the_renamed_segments(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, speaker='Anna')
        revisions.rename_speaker(self.t.pk, self.owner, 'SPEAKER_00', 'Anna')
        self.restore(2)
        self.assertEqual([s['speaker'] for s in self.reload().segments], ['SPEAKER_00', 'Anna', 'SPEAKER_00'])

    def test_restore_full_text_brings_the_segments_back(self):
        revisions.replace_text(self.t.pk, self.owner, 'All new.')
        self.restore(1)
        t = self.reload()
        self.assertEqual(len(t.segments), 3)
        self.assertEqual(t.text, 'First. Second. Third.')
        # and the restore itself can be undone
        self.restore(2)
        self.assertEqual(self.reload().text, 'All new.')

    def test_segment_revision_cannot_be_restored_after_the_text_was_replaced(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Wrong.')
        revisions.replace_text(self.t.pk, self.owner, 'All new.')
        response = self.restore(1, self.owner)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.reload().text, 'All new.')
        self.assertEqual(self.t.revisions.count(), 2)

    def test_restore_title(self):
        revisions.set_title(self.t.pk, self.owner, 'Renamed')
        self.restore(1)
        self.assertEqual(self.reload().title, 'Meeting')

    def test_unknown_revision_is_404(self):
        self.assertEqual(self.restore(7).status_code, 404)


class HistoryPageTest(RevisionBase):
    def setUp(self):
        super().setUp()
        self.history_url = reverse('core:transcription_history', kwargs={'pk': self.t.pk})

    def test_history_lists_who_changed_what(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Second, fixed.')
        response = self.client.get(self.history_url)
        self.assertContains(response, 'Olga Owner')
        self.assertContains(response, 'Second.')
        self.assertContains(response, 'Second, fixed.')

    def test_detail_names_the_last_editor(self):
        detail = reverse('core:transcription_detail', kwargs={'pk': self.t.pk})
        self.assertNotContains(self.client.get(detail), self.history_url)
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Second, fixed.')
        response = self.client.get(detail)
        self.assertContains(response, 'Olga Owner')
        self.assertContains(response, self.history_url)

    def test_other_user_sees_and_restores_nothing(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Wrong.')
        self.client.login(username='other', password='pw-other-1')
        self.assertEqual(self.client.get(self.history_url).status_code, 404)
        restore = reverse('core:transcription_restore', kwargs={'pk': self.t.pk, 'number': 1})
        self.assertEqual(self.client.post(restore).status_code, 404)
        self.assertEqual(self.reload().segments[1]['text'], 'Wrong.')

    def test_restore_needs_post(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Wrong.')
        restore = reverse('core:transcription_restore', kwargs={'pk': self.t.pk, 'number': 1})
        self.assertEqual(self.client.get(restore).status_code, 405)


class StorageRulesTest(RevisionBase):
    def test_old_revisions_are_pruned(self):
        with mock.patch.object(revisions, 'MAX_REVISIONS', 3):
            for i in range(5):
                revisions.edit_segment(self.t.pk, self.owner, 0, text=f'Version {i}.')
        self.assertEqual(list(self.t.revisions.values_list('number', flat=True)), [5, 4, 3])

    def test_revisions_go_with_the_transcription(self):
        revisions.edit_segment(self.t.pk, self.owner, 0, text='Changed.')
        self.t.delete()
        self.assertFalse(TranscriptionRevision.objects.exists())

    def test_revision_survives_its_author_by_name(self):
        revisions.edit_segment(self.t.pk, self.other, 0, text='Changed.')
        self.other.delete()
        revision = self.t.revisions.get()
        self.assertIsNone(revision.author)
        self.assertEqual(revision.author_name, 'other')

    def test_revision_text_is_kept_out_of_the_audit_log(self):
        self.assertFalse(auditlog.contains(TranscriptionRevision))
        from auditlog.models import LogEntry
        revisions.edit_segment(self.t.pk, self.owner, 0, text='Strictly confidential.')
        self.assertFalse(LogEntry.objects.filter(changes__icontains='Strictly confidential').exists())


class ReviewFindingsTest(RevisionBase):
    """Cases found in review of the first version."""

    def test_stale_client_is_refused_when_the_history_was_pruned(self):
        revisions.edit_segment(self.t.pk, self.other, 0, text='Changed by someone else.')
        with mock.patch.object(revisions, 'MAX_REVISIONS', 2):
            for i in range(3):
                revisions.set_title(self.t.pk, self.other, f'Title {i}')
        response = self.client.post(self.save_url, {'segment_index': '0', 'text': 'Mine.', 'revision': '0'})
        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.json()['reload'])
        self.assertEqual(self.reload().segments[0]['text'], 'Changed by someone else.')

    def test_future_and_malformed_revision_numbers(self):
        response = self.client.post(self.save_url, {'segment_index': '0', 'text': 'Mine.', 'revision': '99'})
        self.assertEqual(response.status_code, 409)
        for bad in ('abc', '-1', ''):
            response = self.client.post(self.save_url, {'segment_index': '0', 'text': 'Mine.', 'revision': bad})
            self.assertEqual(response.status_code, 400, bad)
        response = self.client.post(
            reverse('core:transcription_rename_speaker', kwargs={'pk': self.t.pk}),
            {'old_name': 'SPEAKER_00', 'new_name': 'Anna', 'revision': 'abc'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.reload().revision, 0)

    def test_sentence_editor_from_before_a_whole_text_replacement_must_reload(self):
        revisions.replace_text(self.t.pk, self.other, 'All new.')
        for index in ('0', '1'):
            response = self.client.post(self.save_url, {'segment_index': index, 'text': 'Mine.', 'revision': '0'})
            self.assertEqual(response.status_code, 409, index)
            self.assertTrue(response.json()['reload'])
        self.assertEqual(self.reload().text, 'All new.')

    def test_ordinary_sentence_conflict_does_not_ask_for_a_reload(self):
        revisions.edit_segment(self.t.pk, self.other, 1, text='Changed by someone else.')
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.', 'revision': '0'})
        self.assertFalse(response.json()['reload'])

    def test_no_op_save_does_not_report_a_revision(self):
        revisions.edit_segment(self.t.pk, self.other, 0, text='Changed by someone else.')
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Second.', 'revision': '0'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('X-Transcription-Revision', response)

    def test_speaker_change_leaves_the_full_text_alone(self):
        Transcription.objects.filter(pk=self.t.pk).update(text='First.\nSecond.\nThird.')
        revisions.edit_segment(self.t.pk, self.owner, 0, speaker='Anna')
        self.assertEqual(self.reload().text, 'First.\nSecond.\nThird.')
        revisions.restore(self.t.pk, self.owner, 1)
        self.assertEqual(self.reload().text, 'First.\nSecond.\nThird.')
        revisions.rename_speaker(self.t.pk, self.owner, 'SPEAKER_00', 'Anna')
        self.assertEqual(self.reload().text, 'First.\nSecond.\nThird.')

    def test_restoring_the_same_snapshot_twice_keeps_a_newer_flag(self):
        revisions.replace_text(self.t.pk, self.owner, 'All new.')
        revisions.restore(self.t.pk, self.owner, 1)
        revisions.toggle_flag(self.t.pk, 1)
        revisions.restore(self.t.pk, self.owner, 1)
        t = self.reload()
        self.assertTrue(t.segments[1]['flagged'])
        self.assertEqual(t.revision, 2)

    def test_whole_text_revision_keeps_the_new_text_and_history_shows_both(self):
        revisions.replace_text(self.t.pk, self.owner, 'All new.')
        self.assertEqual(self.t.revisions.get().changes['after_text'], 'All new.')
        response = self.client.get(reverse('core:transcription_history', kwargs={'pk': self.t.pk}))
        self.assertContains(response, 'All new.')
        self.assertContains(response, 'First. Second. Third.')

    def test_same_text_still_collapses_the_sentences(self):
        response = self.client.post(self.save_url, {'text': 'First. Second. Third.'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.reload().segments), 1)

    def test_restore_of_a_pruned_revision_is_404(self):
        revisions.edit_segment(self.t.pk, self.owner, 0, text='Changed.')
        self.t.revisions.all().delete()
        restore = reverse('core:transcription_restore', kwargs={'pk': self.t.pk, 'number': 1})
        self.assertEqual(self.client.post(restore).status_code, 404)

    def test_admin_cannot_edit_the_revision_counter(self):
        from django.contrib import admin
        readonly = admin.site._registry[Transcription].readonly_fields
        for field in ('revision', 'last_edited_by', 'last_edited_at'):
            self.assertIn(field, readonly)


class SystemRewriteTest(RevisionBase):
    def rewrite(self):
        """What a background job does: rebuild the sentences under the lock."""
        from django.db import transaction
        with transaction.atomic():
            row = Transcription.objects.select_for_update().get(pk=self.t.pk)
            before_segments, before_text = row.segments, row.text
            row.segments = [{'start': 0.0, 'end': 3.0, 'text': 'First. Second. Third.', 'speaker': 'A'}]
            row.save(update_fields=['segments'])
            revisions.record_system_rewrite(row, before_segments, before_text)

    def test_rewrite_makes_open_pages_reload(self):
        self.rewrite()
        t = self.reload()
        self.assertEqual(t.revision, 1)
        revision = t.revisions.get()
        self.assertEqual(revision.kind, TranscriptionRevision.Kind.SYSTEM)
        self.assertNotIn('before', revision.changes)  # nobody had edited: nothing to keep
        response = self.client.post(self.save_url, {'segment_index': '1', 'text': 'Mine.', 'revision': '0'})
        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.json()['reload'])

    def test_rewrite_keeps_what_people_had_edited(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Corrected by hand.')
        self.rewrite()
        revision = self.reload().revisions.first()
        self.assertEqual(revision.changes['before']['segments'][1]['text'], 'Corrected by hand.')
        revisions.restore(self.t.pk, self.owner, revision.number)
        self.assertEqual(self.reload().segments[1]['text'], 'Corrected by hand.')

    def test_rewrite_without_a_change_records_nothing(self):
        from django.db import transaction
        with transaction.atomic():
            row = Transcription.objects.select_for_update().get(pk=self.t.pk)
            revisions.record_system_rewrite(row, row.segments, row.text)
        self.assertEqual(self.reload().revision, 0)

    def test_last_editor_is_a_person_not_the_processing(self):
        revisions.edit_segment(self.t.pk, self.owner, 1, text='Corrected by hand.')
        self.rewrite()
        detail = self.client.get(reverse('core:transcription_detail', kwargs={'pk': self.t.pk}))
        self.assertContains(detail, 'Olga Owner')

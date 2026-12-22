"""Who gets access through a share, and how shares are made and ended."""
from django.contrib.auth.models import User

from accounts.models import AuditEvent, Organization
from core import sharing
from core.access import ACTIONS, Role, get_access
from core.models import Share, Transcription
from core.sharing import ShareError
from core.tests.sharing_base import SharingTestCase

VIEWER_MAY = {'view', 'view_summary', 'play_audio'}
EDITOR_MAY = VIEWER_MAY | {'edit', 'flag', 'view_history', 'restore'}


class AccessThroughShareTest(SharingTestCase):
    def allowed(self, user):
        found = get_access(user, self.t)
        return {action for action in ACTIONS if found.allows(action)}

    def test_roles(self):
        self.assertEqual(self.allowed(self.owner), set(ACTIONS))
        self.assertEqual(self.allowed(self.viewer), VIEWER_MAY)
        self.assertEqual(self.allowed(self.editor), EDITOR_MAY)
        self.assertEqual(self.allowed(self.stranger), set())

    def test_flags_of_the_share(self):
        self.viewer_share.include_summary = False
        self.viewer_share.include_audio = False
        self.viewer_share.save()
        self.assertEqual(self.allowed(self.viewer), {'view'})

    def test_nobody_but_the_owner_exports_or_shares(self):
        for user in (self.viewer, self.editor):
            self.assertFalse(get_access(user, self.t).allows('export'))
            self.assertFalse(get_access(user, self.t).allows('share'))

    def test_access_carries_the_share(self):
        self.assertEqual(get_access(self.viewer, self.t).share, self.viewer_share)
        self.assertIsNone(get_access(self.owner, self.t).share)

    def no_access(self, user=None):
        self.assertEqual(get_access(user or self.viewer, self.t).role, Role.NONE)
        self.assertNotIn(self.t, Transcription.objects.accessible_to(user or self.viewer))
        self.assertNotIn(self.t, Transcription.objects.shared_with(user or self.viewer))

    def test_shared_transcription_is_listed(self):
        self.assertIn(self.t, Transcription.objects.shared_with(self.viewer))
        self.assertIn(self.t, Transcription.objects.accessible_to(self.viewer))
        self.assertNotIn(self.t, Transcription.objects.owned_by(self.viewer))
        self.assertNotIn(self.t, Transcription.objects.shared_with(self.owner))
        self.assertEqual(Transcription.objects.accessible_to(self.owner).count(), 1)

    def test_sharing_switched_off_keeps_the_owner_only(self):
        self.site.sharing_enabled = False
        self.site.save()
        self.no_access()
        self.assertEqual(get_access(self.owner, self.t).role, Role.OWNER)

    def test_revoked_share(self):
        sharing.revoke(self.viewer_share, self.owner)
        self.no_access()

    def test_inactive_recipient(self):
        self.viewer.is_active = False
        self.viewer.save()
        self.no_access()

    def test_inactive_owner_suspends_the_share(self):
        self.owner.is_active = False
        self.owner.save()
        self.no_access()
        self.owner.is_active = True
        self.owner.save()
        self.assertEqual(get_access(self.viewer, self.t).role, Role.VIEWER)

    def test_recipient_outside_the_organization(self):
        self.viewer.profile.organization = None
        self.viewer.profile.save()
        self.no_access()

    def test_recipient_in_another_organization(self):
        self.viewer.profile.organization = Organization.objects.create(name='Other')
        self.viewer.profile.save()
        self.no_access()

    def test_owner_without_organization(self):
        self.owner.profile.organization = None
        self.owner.profile.save()
        self.no_access()

    def test_demo_account_never_receives_or_gives(self):
        self.site.demo_user = self.viewer
        self.site.save()
        self.no_access()
        self.site.demo_user = self.owner
        self.site.save()
        self.no_access(self.editor)

    def test_ephemeral_note_is_never_shared(self):
        Transcription.objects.filter(pk=self.t.pk).update(is_ephemeral=True)
        self.t.refresh_from_db()
        self.no_access()

    def test_lowering_the_highest_role_lowers_existing_shares(self):
        self.site.sharing_max_role = 'viewer'
        self.site.save()
        self.assertEqual(self.allowed(self.editor), VIEWER_MAY)

    def test_deleting_the_transcription_deletes_its_shares(self):
        self.t.delete()
        self.assertFalse(Share.objects.exists())


class ShareLifecycleTest(SharingTestCase):
    def events(self, event_type):
        return AuditEvent.objects.filter(event_type=event_type)

    def test_share_with_a_colleague(self):
        share = sharing.share_with(self.t, self.owner, self.stranger, 'viewer', include_audio=False)
        self.assertEqual(share.created_by, self.owner)
        self.assertFalse(share.include_audio)
        self.assertEqual(get_access(self.stranger, self.t).role, Role.VIEWER)
        event = self.events(AuditEvent.EventType.SHARE_CREATED).get()
        self.assertEqual(event.user, self.owner)
        self.assertEqual(event.details['recipient_id'], self.stranger.pk)
        self.assertEqual(event.details['transcription_id'], str(self.t.pk))

    def test_sharing_again_changes_the_existing_share(self):
        share = sharing.share_with(self.t, self.owner, self.viewer, 'editor')
        self.assertEqual(share.pk, self.viewer_share.pk)
        self.assertEqual(Share.objects.active().filter(recipient=self.viewer).count(), 1)
        self.assertEqual(self.events(AuditEvent.EventType.SHARE_UPDATED).count(), 1)
        sharing.share_with(self.t, self.owner, self.viewer, 'editor')
        self.assertEqual(self.events(AuditEvent.EventType.SHARE_UPDATED).count(), 1)

    def test_sharing_after_a_revoke_makes_a_new_share(self):
        sharing.revoke(self.viewer_share, self.owner)
        share = sharing.share_with(self.t, self.owner, self.viewer, 'viewer')
        self.assertNotEqual(share.pk, self.viewer_share.pk)
        self.assertEqual(Share.objects.filter(recipient=self.viewer).count(), 2)

    def refused(self, code, **kwargs):
        params = {'transcription': self.t, 'actor': self.owner, 'recipient': self.stranger,
                  'role': 'viewer'}
        params.update(kwargs)
        with self.assertRaises(ShareError) as caught:
            sharing.share_with(**params)
        self.assertEqual(caught.exception.code, code)

    def test_refusals(self):
        self.refused('not_allowed', actor=self.editor)
        self.refused('recipient_not_found', recipient=self.owner)
        self.refused('recipient_not_found', recipient=None)
        self.refused('role_not_allowed', role='manager')
        self.refused('bad_role', role='owner')
        outsider = self.make_user('outsider', organization=None)
        self.refused('recipient_not_found', recipient=outsider)
        elsewhere = self.make_user('elsewhere', organization=Organization.objects.create(name='Other'))
        self.refused('recipient_not_found', recipient=elsewhere)
        gone = self.make_user('gone', is_active=False)
        self.refused('recipient_not_found', recipient=gone)
        self.assertFalse(Share.objects.filter(recipient=self.stranger).exists())

    def test_refused_when_not_completed_or_ephemeral(self):
        Transcription.objects.filter(pk=self.t.pk).update(status='processing')
        self.t.refresh_from_db()
        self.refused('not_completed')
        Transcription.objects.filter(pk=self.t.pk).update(status='completed', is_ephemeral=True)
        self.t.refresh_from_db()
        self.refused('not_completed')

    def test_refused_when_sharing_is_off_or_owner_has_no_organization(self):
        self.site.sharing_enabled = False
        self.site.save()
        self.refused('sharing_unavailable')
        self.site.sharing_enabled = True
        self.site.save()
        self.owner.profile.organization = None
        self.owner.profile.save()
        self.refused('sharing_unavailable')

    def test_demo_account_cannot_share_or_receive(self):
        self.site.demo_user = self.stranger
        self.site.save()
        self.refused('recipient_not_found')
        self.site.demo_user = self.owner
        self.site.save()
        self.refused('sharing_unavailable')

    def test_editor_role_can_be_switched_off(self):
        self.site.sharing_max_role = 'viewer'
        self.site.save()
        self.refused('role_not_allowed', role='editor')

    def test_revoke_keeps_the_row_and_logs_once(self):
        self.assertTrue(sharing.revoke(self.viewer_share, self.owner))
        self.assertFalse(sharing.revoke(self.viewer_share, self.owner))
        self.viewer_share.refresh_from_db()
        self.assertIsNotNone(self.viewer_share.revoked_at)
        self.assertEqual(self.viewer_share.revoked_by, self.owner)
        self.assertEqual(self.events(AuditEvent.EventType.SHARE_REVOKED).count(), 1)

    def test_deactivating_the_recipient_revokes_for_good(self):
        self.viewer.is_active = False
        self.viewer.save()
        self.viewer_share.refresh_from_db()
        self.assertIsNotNone(self.viewer_share.revoked_at)
        self.viewer.is_active = True
        self.viewer.save()
        self.assertEqual(get_access(self.viewer, self.t).role, Role.NONE)
        event = self.events(AuditEvent.EventType.SHARE_REVOKED).get()
        self.assertEqual(event.details['reason'], 'recipient_deactivated')

    def test_audit_details_hold_ids_only(self):
        sharing.share_with(self.t, self.owner, self.stranger, 'viewer')
        sharing.revoke(self.viewer_share, self.owner)
        for event in AuditEvent.objects.filter(event_type__startswith='share'):
            text = str(event.details)
            for secret in ('Board meeting', 'owner.mp3', 'example.com', 'Confidential'):
                self.assertNotIn(secret, text)


class RecipientLookupTest(SharingTestCase):
    def test_exact_mode_suggests_nothing(self):
        self.assertEqual(sharing.find_recipients(self.owner, 'stranger'), [])

    def test_exact_email_resolves_case_insensitively(self):
        self.assertEqual(sharing.resolve_recipient(self.owner, ' Stranger@Example.com '), self.stranger)

    def test_unknown_outside_inactive_self_and_demo_all_resolve_to_none(self):
        self.make_user('outsider', organization=None)
        self.make_user('gone', is_active=False)
        self.site.demo_user = self.make_user('demo')
        self.site.save()
        for email in ('nobody@example.com', 'outsider@example.com', 'gone@example.com',
                      'owner@example.com', 'demo@example.com', '', 'stranger'):
            self.assertIsNone(sharing.resolve_recipient(self.owner, email), email)

    def test_two_accounts_with_one_address_resolve_to_none(self):
        twin = self.make_user('twin')
        User.objects.filter(pk=twin.pk).update(email='stranger@example.com')
        self.assertIsNone(sharing.resolve_recipient(self.owner, 'stranger@example.com'))

    def test_directory_mode_suggests_colleagues_only(self):
        self.site.sharing_recipient_lookup = 'directory'
        self.site.save()
        self.make_user('outsider', 'Standa', 'Outside', organization=None)
        self.make_user('gone', 'Standa', 'Gone', is_active=False)
        found = sharing.find_recipients(self.owner, 'stan')
        self.assertEqual(found, [{'name': 'Standa Stranger', 'email': 'stranger@example.com'}])
        self.assertEqual(sharing.find_recipients(self.owner, 's'), [])
        self.assertEqual(sharing.find_recipients(self.owner, 'olga'), [])

    def test_directory_is_closed_to_accounts_outside_the_organization(self):
        self.site.sharing_recipient_lookup = 'directory'
        self.site.save()
        outsider = self.make_user('outsider', organization=None)
        self.assertEqual(sharing.find_recipients(outsider, 'stan'), [])

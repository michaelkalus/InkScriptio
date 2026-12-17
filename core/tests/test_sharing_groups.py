"""Sharing with a group of the identity provider."""
import datetime

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditEvent, Organization, UserIdentity
from core import sharing
from core.access import Role, get_access
from core.models import Share, ShareGroup, Transcription
from core.sharing import ShareError
from core.tests.sharing_base import SECRET
from core.tests.test_sharing_views import SharingViewsBase

LEGAL = '11111111-aaaa-bbbb-cccc-000000000001'
SALES = '11111111-aaaa-bbbb-cccc-000000000002'


class GroupBase(SharingViewsBase):
    def setUp(self):
        super().setUp()
        self.site.sharing_groups_enabled = True
        self.site.save()
        self.legal = ShareGroup.objects.create(organization=self.org, external_id=LEGAL, name='Legal')
        self.member = self.make_user('member', 'Mila', 'Member')
        self.identity = self.sign_in(self.member, [LEGAL, SALES])

    def sign_in(self, user, groups):
        """What a sign-in through the provider leaves behind."""
        identity, _created = UserIdentity.objects.update_or_create(
            user=user, defaults={'issuer': 'https://idp.example.com', 'subject': f'sub-{user.pk}',
                                 'groups': groups, 'last_login_at': timezone.now()})
        return identity

    def login(self, user):
        """Linked accounts cannot use a password, so sign in without one."""
        self.client.logout()
        self.client.force_login(user, backend='accounts.backends.PasswordBackend')

    def share(self, role='viewer', **kwargs):
        return sharing.share_with_group(self.t, self.owner, self.legal, role, **kwargs)


class GroupShareTest(GroupBase):
    def test_off_by_default(self):
        self.site.sharing_groups_enabled = False
        self.site.save()
        with self.assertRaises(ShareError) as caught:
            self.share()
        self.assertEqual(caught.exception.code, 'groups_off')
        self.login(self.owner)
        self.assertNotContains(self.client.get(self.url('transcription_shares')), 'id="group-form"')
        self.client.post(self.url('share_group_add'), {'group': str(self.legal.pk), 'role': 'viewer'})
        self.assertFalse(Share.objects.filter(scope='group').exists())

    def test_members_get_access_and_others_do_not(self):
        share = self.share()
        self.assertEqual((share.scope, share.group, share.recipient), ('group', self.legal, None))
        self.assertEqual(get_access(self.member, self.t).role, Role.VIEWER)
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)
        self.sign_in(self.stranger, [SALES])
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)
        self.login(self.member)
        self.assertContains(self.client.get(self.url('transcription_detail')), SECRET)
        self.assertContains(self.client.get(reverse('core:shared_with_me')), 'Board meeting')
        self.assertEqual(self.client.post(self.url('transcription_save'),
                                          {'segment_index': '0', 'text': 'x'}).status_code, 403)
        self.login(self.stranger)
        self.assertEqual(self.client.get(self.url('transcription_detail')).status_code, 404)

    def test_membership_follows_the_last_sign_in(self):
        self.share()
        self.sign_in(self.member, [SALES])
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        self.sign_in(self.member, [])
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        self.sign_in(self.member, [LEGAL])
        self.assertEqual(get_access(self.member, self.t).role, Role.VIEWER)

    def test_only_the_identity_of_the_last_sign_in_counts(self):
        """An older linked identity that once listed the group gives nothing."""
        self.share()
        self.identity.last_login_at = timezone.now() - datetime.timedelta(days=30)
        self.identity.save()
        newer = UserIdentity.objects.create(
            user=self.member, issuer='https://other-idp.example.com', subject='second',
            groups=[SALES], last_login_at=timezone.now())
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        newer.groups = [LEGAL]
        newer.save()
        self.assertEqual(get_access(self.member, self.t).role, Role.VIEWER)
        # An identity that never signed in (linked by the administrator) counts for nothing
        UserIdentity.objects.filter(user=self.member).update(last_login_at=None)
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)

    def test_account_without_an_identity_is_in_no_group(self):
        self.share()
        self.assertEqual(get_access(self.viewer, self.t).role, Role.VIEWER)  # the personal share only
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)

    def test_group_belongs_to_one_organization(self):
        other = Organization.objects.create(name='Other')
        foreign_group = ShareGroup.objects.create(organization=other, external_id=SALES, name='Sales')
        with self.assertRaises(ShareError) as caught:
            sharing.share_with_group(self.t, self.owner, foreign_group, 'viewer')
        self.assertEqual(caught.exception.code, 'group_not_found')
        with self.assertRaises(ShareError):
            sharing.share_with_group(self.t, self.owner, None, 'viewer')
        # The same group id in another organization opens nothing
        self.share()
        outsider = self.make_user('outsider', organization=other)
        self.sign_in(outsider, [LEGAL])
        self.assertEqual(get_access(outsider, self.t).role, Role.NONE)
        nowhere = self.make_user('nowhere', organization=None)
        self.sign_in(nowhere, [LEGAL])
        self.assertEqual(get_access(nowhere, self.t).role, Role.NONE)

    def test_demo_inactive_and_owner(self):
        self.share()
        demo = self.make_user('demo')
        self.sign_in(demo, [LEGAL])
        self.site.demo_user = demo
        self.site.save()
        self.assertEqual(get_access(demo, self.t).role, Role.NONE)
        self.member.is_active = False
        self.member.save()
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        self.sign_in(self.owner, [LEGAL])
        self.assertTrue(get_access(self.owner, self.t).is_owner)
        self.assertFalse(Transcription.objects.shared_with(self.owner).exists())

    def test_owner_deactivated_or_sharing_off(self):
        self.share()
        self.owner.is_active = False
        self.owner.save()
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        self.owner.is_active = True
        self.owner.save()
        self.site.sharing_enabled = False
        self.site.save()
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)

    def test_role_is_capped(self):
        with self.assertRaises(ShareError) as caught:
            self.share('editor')
        self.assertEqual(caught.exception.code, 'role_not_allowed')
        self.site.sharing_group_max_role = 'editor'
        self.site.sharing_max_role = 'manager'
        self.site.save()
        with self.assertRaises(ShareError):
            self.share('manager')
        self.share('editor')
        self.assertEqual(get_access(self.member, self.t).role, Role.EDITOR)
        self.site.sharing_group_max_role = 'viewer'
        self.site.save()
        self.assertEqual(get_access(self.member, self.t).role, Role.VIEWER)

    def test_switch_suspends_and_restores(self):
        self.share()
        self.site.sharing_groups_enabled = False
        self.site.save()
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        self.login(self.owner)
        self.assertContains(self.client.get(self.url('transcription_shares')),
                            'Sharing with groups is switched off by the administrator')
        self.site.sharing_groups_enabled = True
        self.site.save()
        self.assertEqual(get_access(self.member, self.t).role, Role.VIEWER)

    def test_expiry_revoke_and_deleting_the_group(self):
        share = self.share()
        sharing.revoke_as(share, self.owner)
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        share = self.share()
        Share.objects.filter(pk=share.pk).update(expires_at='2020-01-01T00:00:00Z')
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)
        Share.objects.filter(pk=share.pk).update(expires_at=None)
        self.assertEqual(get_access(self.member, self.t).role, Role.VIEWER)
        self.legal.delete()
        self.assertFalse(Share.objects.filter(scope='group').exists())
        self.assertEqual(get_access(self.member, self.t).role, Role.NONE)

    def test_sharing_again_changes_the_existing_share(self):
        first = self.share()
        second = self.share(include_audio=False)
        self.assertEqual(first.pk, second.pk)
        self.assertFalse(get_access(self.member, self.t).allows('play_audio'))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Share.objects.create(transcription=self.t, scope='group', group=self.legal, role='viewer')

    def test_personal_share_and_group_add_up(self):
        self.site.sharing_group_max_role = 'editor'
        self.site.save()
        self.sign_in(self.viewer, [LEGAL])
        self.share('editor', allow_export=True)
        access = get_access(self.viewer, self.t)
        self.assertEqual(access.role, Role.EDITOR)
        self.assertTrue(access.allow_export)
        self.assertEqual(Transcription.objects.shared_with(self.viewer).count(), 1)

    def test_leaving_does_not_remove_a_group_share(self):
        self.share()
        self.login(self.member)
        response = self.client.post(self.url('share_leave'), follow=True)
        self.assertContains(response, 'shared with a group you belong to')
        self.assertEqual(get_access(self.member, self.t).role, Role.VIEWER)

    def test_audit(self):
        share = self.share()
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.SHARE_CREATED)
        self.assertEqual(event.details['scope'], 'group')
        self.assertEqual(event.details['group_id'], str(self.legal.pk))
        self.assertIsNone(event.details['recipient_id'])
        self.assertEqual(event.details['share_id'], str(share.pk))
        self.login(self.member)
        self.client.get(self.url('transcription_detail'))
        opened = AuditEvent.objects.get(event_type=AuditEvent.EventType.SHARED_OPEN)
        self.assertEqual((opened.user, opened.details['share_id']), (self.member, str(share.pk)))


class GroupPageTest(GroupBase):
    def test_identifier_of_a_group_is_fixed_once_it_exists(self):
        """Changing it would hand the existing shares to other people."""
        from django.contrib import admin
        from core.admin import ShareGroupAdmin
        model_admin = ShareGroupAdmin(ShareGroup, admin.site)
        self.assertEqual(model_admin.get_readonly_fields(None), [])
        self.assertEqual(model_admin.get_readonly_fields(None, self.legal), ['organization', 'external_id'])

    def test_owner_shares_changes_and_ends_on_the_page(self):
        other = Organization.objects.create(name='Other')
        ShareGroup.objects.create(organization=other, external_id=SALES, name='Foreign sales')
        self.login(self.owner)
        page = self.client.get(self.url('transcription_shares'))
        self.assertContains(page, 'id="group-form"')
        self.assertContains(page, '>Legal</option>')
        self.assertNotContains(page, 'Foreign sales')
        self.client.post(self.url('share_group_add'),
                         {'group': str(self.legal.pk), 'role': 'viewer', 'include_summary': '1'})
        share = Share.objects.get(scope='group')
        self.assertEqual((share.include_summary, share.include_audio), (True, False))
        self.assertContains(self.client.get(self.url('transcription_shares')), 'Legal')
        self.client.post(self.url('share_update', share_id=share.pk),
                         {'role': 'viewer', 'include_audio': '1', 'allow_export': '1'})
        share.refresh_from_db()
        self.assertEqual((share.include_summary, share.include_audio, share.allow_export),
                         (False, True, True))
        self.client.post(self.url('share_revoke', share_id=share.pk))
        share.refresh_from_db()
        self.assertIsNotNone(share.revoked_at)

    def test_bad_group_values(self):
        self.login(self.owner)
        for value in ('', 'not-a-uuid', '11111111-2222-3333-4444-555555555555'):
            response = self.client.post(self.url('share_group_add'), {'group': value, 'role': 'viewer'})
            self.assertEqual(response.status_code, 302)
        self.assertFalse(Share.objects.filter(scope='group').exists())

    def test_manager_cannot_manage_group_shares(self):
        self.site.sharing_max_role = 'manager'
        self.site.save()
        manager = self.make_user('manager')
        Share.objects.create(transcription=self.t, recipient=manager, role='manager')
        share = self.share()
        self.login(manager)
        page = self.client.get(self.url('transcription_shares'))
        self.assertNotContains(page, 'id="group-form"')
        self.assertNotContains(page, 'Legal')
        self.assertEqual(self.client.post(self.url('share_group_add'),
                                          {'group': str(self.legal.pk), 'role': 'viewer'}).status_code, 403)
        # As absent for a manager as an unknown id
        self.assertEqual(self.client.post(self.url('share_update', share_id=share.pk),
                                          {'role': 'viewer', 'allow_export': '1'}).status_code, 404)
        self.assertEqual(self.client.post(self.url('share_revoke', share_id=share.pk)).status_code, 404)
        share.refresh_from_db()
        self.assertFalse(share.allow_export)
        self.assertIsNone(share.revoked_at)
        with self.assertRaises(ShareError):
            sharing.share_with_group(self.t, manager, self.legal, 'viewer')

    def test_recipients_do_not_see_the_group_or_its_members(self):
        self.share()
        self.login(self.member)
        page = self.client.get(self.url('transcription_detail')).content.decode()
        self.assertNotIn('Legal', page)
        self.assertEqual(self.client.get(self.url('transcription_shares')).status_code, 403)

    def test_admin_manages_groups(self):
        admin = self.make_user('root', is_staff=True, is_superuser=True)
        self.login(admin)
        response = self.client.post(reverse('admin:core_sharegroup_add'), {
            'organization': str(self.org.pk), 'name': 'Sales', 'external_id': f'  {SALES} '})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ShareGroup.objects.get(name='Sales').external_id, SALES)
        self.assertEqual(self.client.get(reverse('admin:core_sharegroup_changelist')).status_code, 200)

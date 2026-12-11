"""Sharing, second part: end date, export by a recipient, the manager role,
the link for the organization and the email about a new share."""
import datetime
from unittest.mock import patch

from django.core import mail
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditEvent, Organization
from core import sharing
from core.access import Role, get_access
from core.models import AIToolResult, MediaFile, Share, ShareMember, SummaryTemplate, Transcription
from core.notifications import send_notification_email
from core.sharing import ShareError
from core.tests.sharing_base import SECRET, SUMMARY_SECRET
from core.tests.test_sharing_views import SharingViewsBase


def in_days(days):
    return timezone.now() + datetime.timedelta(days=days)


def day(days):
    return (timezone.localdate() + datetime.timedelta(days=days)).isoformat()


def events(event_type):
    return AuditEvent.objects.filter(event_type=event_type)


class ExpiryTest(SharingViewsBase):
    def test_expired_share_gives_nothing_and_can_be_renewed(self):
        Share.objects.filter(pk=self.viewer_share.pk).update(expires_at=in_days(-1))
        self.assertEqual(get_access(self.viewer, self.t).role, Role.NONE)
        self.assertFalse(Transcription.objects.accessible_to(self.viewer).exists())
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.url('transcription_detail')).status_code, 404)
        self.assertNotContains(self.client.get(reverse('core:shared_with_me')), 'Board meeting')
        # The owner still sees it and renews it
        self.login(self.owner)
        self.assertContains(self.client.get(self.url('transcription_shares')), 'This share has expired')
        self.client.post(self.url('share_update', share_id=self.viewer_share.pk),
                         {'role': 'viewer', 'include_summary': '1', 'expires': day(5)})
        self.assertEqual(get_access(self.viewer, self.t).role, Role.VIEWER)

    def test_share_lasts_to_the_end_of_the_chosen_day(self):
        self.login(self.owner)
        self.client.post(self.url('transcription_shares'),
                         {'email': 'stranger@example.com', 'role': 'viewer', 'expires': day(0)})
        share = Share.objects.get(recipient=self.stranger)
        self.assertGreater(share.expires_at, timezone.now())
        self.assertLessEqual(share.expires_at, timezone.now() + datetime.timedelta(days=1))
        self.assertContains(self.client.get(self.url('transcription_shares')), f'value="{day(0)}"')

    def test_no_end_date_by_default(self):
        self.login(self.owner)
        self.client.post(self.url('transcription_shares'), {'email': 'stranger@example.com', 'role': 'viewer'})
        self.assertIsNone(Share.objects.get(recipient=self.stranger).expires_at)

    def test_past_and_invalid_dates_are_refused(self):
        self.login(self.owner)
        for value in (day(-1), 'tomorrow', '2026-13-45'):
            self.client.post(self.url('transcription_shares'),
                             {'email': 'stranger@example.com', 'role': 'viewer', 'expires': value})
            self.assertFalse(Share.objects.filter(recipient=self.stranger).exists(), value)

    def test_longest_time_allowed_by_the_administrator(self):
        self.site.sharing_max_expiry_days = 30
        self.site.sharing_default_expiry_days = 90
        self.site.save()
        with self.assertRaises(ShareError) as caught:
            sharing.share_with(self.t, self.owner, self.stranger, 'viewer', expires_at=in_days(60))
        self.assertEqual(caught.exception.code, 'expiry_too_long')
        with self.assertRaises(ShareError):
            sharing.share_with(self.t, self.owner, self.stranger, 'viewer', expires_at=None)
        # An empty date in the form means the longest time allowed
        self.login(self.owner)
        page = self.client.get(self.url('transcription_shares'))
        self.assertContains(page, f'value="{day(30)}"')  # the offered date is capped too
        self.client.post(self.url('transcription_shares'), {'email': 'stranger@example.com', 'role': 'viewer'})
        share = Share.objects.get(recipient=self.stranger)
        self.assertLessEqual(share.expires_at, in_days(31))
        self.assertGreater(share.expires_at, in_days(29))

    def test_other_changes_do_not_need_a_new_date_for_an_older_share(self):
        """A share made before the limit keeps its end; the rest can still be changed."""
        self.site.sharing_max_expiry_days = 30
        self.site.save()
        sharing.update_share(self.viewer_share, self.owner, 'viewer', include_summary=False,
                             include_audio=True, expires_at=None)
        self.viewer_share.refresh_from_db()
        self.assertFalse(self.viewer_share.include_summary)
        self.assertIsNone(self.viewer_share.expires_at)

    def test_edit_waiting_for_the_lock_is_refused_once_the_share_expired(self):
        from core import revisions
        from core.access import still_allowed
        from django.core.exceptions import PermissionDenied
        from django.http import Http404
        Share.objects.filter(pk=self.editor_share.pk).update(expires_at=in_days(-1))
        with self.assertRaises((Http404, PermissionDenied)):
            revisions.edit_segment(self.t.pk, self.editor, 0, text='Late.',
                                   authorize=still_allowed(self.editor, 'edit'))
        self.assertEqual(Transcription.objects.get(pk=self.t.pk).segments[0]['text'], SECRET)


class RecipientExportTest(SharingViewsBase):
    def setUp(self):
        super().setUp()
        self.site.ai_disclosure_transcription_enabled = True
        self.site.ai_disclosure_transcription_text = 'Created by AI - check it.'
        self.site.ai_disclosure_summary_enabled = True
        self.site.ai_disclosure_summary_text = 'Summary made by AI.'
        self.site.save()

    def allow(self, share):
        share.allow_export = True
        share.save()

    def test_export_is_closed_unless_allowed(self):
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.url('export_transcription', format='txt')).status_code, 403)
        self.assertNotContains(self.client.get(self.url('transcription_detail')), 'export/txt')

    def test_allowed_export_carries_the_ai_notice(self):
        self.allow(self.viewer_share)
        self.login(self.viewer)
        self.assertContains(self.client.get(self.url('transcription_detail')), 'export/txt')
        for fmt in ('txt', 'pdf', 'docx', 'srt', 'vtt'):
            response = self.client.get(self.url('export_transcription', format=fmt))
            self.assertEqual(response.status_code, 200, fmt)
        text = self.client.get(self.url('export_transcription', format='txt')).content.decode()
        self.assertIn(SECRET, text)
        self.assertIn('Created by AI - check it.', text)
        self.login(self.owner)
        owner_text = self.client.get(self.url('export_transcription', format='txt')).content.decode()
        self.assertEqual(text, owner_text)

    def test_metadata_only_switch_applies_to_recipients_too(self):
        self.allow(self.viewer_share)
        self.site.ai_disclosure_metadata_formats_only = True
        self.site.save()
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.url('export_transcription', format='txt')).status_code, 404)
        self.assertEqual(self.client.get(self.url('export_transcription', format='pdf')).status_code, 200)

    def test_summary_export_needs_summaries_in_the_share(self):
        self.allow(self.viewer_share)
        self.login(self.viewer)
        url = self.url('export_summary', summary_id=self.summary.pk, format='txt')
        text = self.client.get(url).content.decode()
        self.assertIn(SUMMARY_SECRET, text)
        self.assertIn('Summary made by AI.', text)
        self.viewer_share.include_summary = False
        self.viewer_share.save()
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_summary_export_hides_the_owners_template_and_unfinished_results(self):
        template = SummaryTemplate.objects.create(owner=self.owner, name='Client Novak', prompt='x {text}')
        self.summary.template = template
        self.summary.save()
        failed = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY, template=template,
            result={'status': 'failed', 'error': 'x'}, llm_provider='ollama')
        self.allow(self.viewer_share)
        self.login(self.viewer)
        for fmt in ('txt', 'pdf', 'docx'):
            response = self.client.get(self.url('export_summary', summary_id=self.summary.pk, format=fmt))
            self.assertEqual(response.status_code, 200)
        text = self.client.get(
            self.url('export_summary', summary_id=self.summary.pk, format='txt')).content.decode()
        self.assertNotIn('Client Novak', text)
        self.assertEqual(self.client.get(
            self.url('export_summary', summary_id=failed.pk, format='txt')).status_code, 404)
        self.summary.refresh_from_db()
        self.assertEqual(self.summary.template, template)  # nothing was saved
        self.login(self.owner)
        self.assertIn('Client Novak', self.client.get(
            self.url('export_summary', summary_id=self.summary.pk, format='txt')).content.decode())

    def test_every_export_of_a_recipient_is_audited(self):
        self.allow(self.viewer_share)
        self.login(self.viewer)
        self.client.get(self.url('export_transcription', format='txt'))
        self.client.get(self.url('export_transcription', format='txt'))
        self.client.get(self.url('export_summary', summary_id=self.summary.pk, format='txt'))
        shared = events(AuditEvent.EventType.SHARED_EXPORT)
        self.assertEqual(shared.count(), 3)
        details = shared.first().details
        self.assertEqual(details['owner_id'], self.owner.pk)
        self.assertEqual(details['share_id'], str(self.viewer_share.pk))
        export = events(AuditEvent.EventType.EXPORT_TRANSCRIPTION).first()
        self.assertEqual(export.user, self.viewer)
        self.assertEqual(export.details['owner_id'], self.owner.pk)
        self.assertNotIn(SECRET, str(list(AuditEvent.objects.values_list('details', flat=True))))
        self.assertNotIn('Board meeting', str(list(shared.values_list('details', flat=True))))

    def test_owner_export_is_logged_as_before(self):
        self.login(self.owner)
        self.client.get(self.url('export_transcription', format='txt'))
        self.assertEqual(events(AuditEvent.EventType.SHARED_EXPORT).count(), 0)
        details = events(AuditEvent.EventType.EXPORT_TRANSCRIPTION).get().details
        self.assertEqual(details, {'transcription_id': str(self.t.pk), 'format': 'txt'})

    def test_export_ends_with_the_share(self):
        self.allow(self.viewer_share)
        sharing.revoke(self.viewer_share, self.owner)
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.url('export_transcription', format='txt')).status_code, 404)


class ManagerTest(SharingViewsBase):
    MANAGER = {'view', 'view_summary', 'play_audio', 'edit', 'flag', 'view_history', 'restore', 'share'}

    def setUp(self):
        super().setUp()
        self.site.sharing_max_role = 'manager'
        self.site.save()
        self.manager = self.make_user('manager', 'Marie', 'Manager')
        self.manager_share = Share.objects.create(
            transcription=self.t, recipient=self.manager, role='manager', created_by=self.owner)

    def test_manager_role_is_off_by_default(self):
        self.site.sharing_max_role = 'editor'
        self.site.save()
        with self.assertRaises(ShareError) as caught:
            sharing.share_with(self.t, self.owner, self.stranger, 'manager')
        self.assertEqual(caught.exception.code, 'role_not_allowed')
        # An existing manager share is lowered to an editor
        access = get_access(self.manager, self.t)
        self.assertEqual(access.role, Role.EDITOR)
        self.assertFalse(access.allows('share'))
        self.login(self.manager)
        self.assertEqual(self.client.get(self.url('transcription_shares')).status_code, 403)
        self.login(self.owner)
        self.assertNotContains(self.client.get(self.url('transcription_shares')), 'value="manager">')

    def test_manager_gets_403_above_sharing(self):
        self.login(self.manager)
        requests = self.requests()
        before = Transcription.objects.get(pk=self.t.pk)
        for action, method, url, data in requests:
            if action in self.MANAGER:
                continue
            response = getattr(self.client, method)(url, data)
            self.assertEqual(response.status_code, 403, f'{method} {url}')
        after = Transcription.objects.get(pk=self.t.pk)
        self.assertEqual(after.text, before.text)
        self.assertTrue(MediaFile.objects.filter(pk=self.media.pk).exists())
        self.assertTrue(AIToolResult.objects.filter(pk=self.summary.pk).exists())
        self.assertFalse(Share.objects.filter(scope='org').exists())

    def test_manager_shares_changes_and_ends_shares_of_others(self):
        self.login(self.manager)
        detail = self.client.get(self.url('transcription_detail'))
        self.assertContains(detail, 'id="share-link"')
        self.assertNotContains(detail, 'delete-media')
        page = self.client.get(self.url('transcription_shares'))
        self.assertContains(page, 'viewer@example.com')
        self.assertNotContains(page, 'manager@example.com')  # not the own share
        self.assertNotContains(page, 'Link for the organization')

        self.client.post(self.url('transcription_shares'), {'email': 'stranger@example.com', 'role': 'editor'})
        share = Share.objects.get(recipient=self.stranger)
        self.assertEqual((share.role, share.created_by), ('editor', self.manager))
        created = events(AuditEvent.EventType.SHARE_CREATED).get()
        self.assertEqual((created.user, created.details['owner_id']), (self.manager, self.owner.pk))

        self.client.post(self.url('share_update', share_id=self.viewer_share.pk),
                         {'role': 'editor', 'include_summary': '1'})
        self.viewer_share.refresh_from_db()
        self.assertEqual(self.viewer_share.role, 'editor')
        self.client.post(self.url('share_revoke', share_id=self.editor_share.pk))
        self.editor_share.refresh_from_db()
        self.assertEqual(self.editor_share.revoked_by, self.manager)

    def test_manager_cannot_change_the_own_share_or_share_with_self(self):
        self.login(self.manager)
        self.client.post(self.url('share_update', share_id=self.manager_share.pk),
                         {'role': 'manager', 'allow_export': '1'})
        self.client.post(self.url('share_revoke', share_id=self.manager_share.pk))
        self.client.post(self.url('transcription_shares'),
                         {'email': 'manager@example.com', 'role': 'manager', 'allow_export': '1'})
        self.client.post(self.url('transcription_shares'), {'email': 'owner@example.com', 'role': 'viewer'})
        self.manager_share.refresh_from_db()
        self.assertFalse(self.manager_share.allow_export)
        self.assertIsNone(self.manager_share.revoked_at)
        self.assertFalse(Share.objects.filter(recipient=self.owner).exists())
        # Leaving is the way out
        self.client.post(self.url('share_leave'))
        self.assertEqual(get_access(self.manager, self.t).role, Role.NONE)

    def test_manager_cannot_touch_the_link(self):
        self.site.sharing_org_links_enabled = True
        self.site.save()
        share, _token = sharing.create_org_link(self.t, self.owner, 'viewer')
        self.login(self.manager)
        for name in ('org_link_create', 'org_link_update', 'org_link_revoke'):
            self.assertEqual(self.client.post(self.url(name), {'role': 'viewer'}).status_code, 403, name)
        self.assertEqual(self.client.post(self.url('share_update', share_id=share.pk), {'role': 'viewer'}).status_code, 404)
        self.assertEqual(self.client.post(self.url('share_revoke', share_id=share.pk)).status_code, 404)
        with self.assertRaises(ShareError):
            sharing.create_org_link(self.t, self.manager, 'viewer')
        with self.assertRaises(ShareError):
            sharing.revoke_as(share, self.manager)
        self.assertIsNotNone(sharing.org_link(self.t))

    def test_former_manager_cannot_share(self):
        sharing.revoke(self.manager_share, self.owner)
        with self.assertRaises(ShareError) as caught:
            sharing.share_with(self.t, self.manager, self.stranger, 'viewer')
        self.assertEqual(caught.exception.code, 'not_allowed')
        with self.assertRaises(ShareError):
            sharing.revoke_as(self.viewer_share, self.manager)
        with self.assertRaises(ShareError):
            sharing.update_share(self.viewer_share, self.manager, 'editor',
                                 include_summary=True, include_audio=True)
        self.login(self.manager)
        self.assertEqual(self.client.get(self.url('transcription_shares')).status_code, 404)

    def test_manager_shares_inside_the_owners_organization_only(self):
        other = Organization.objects.create(name='Other')
        elsewhere = self.make_user('elsewhere', organization=other)
        with self.assertRaises(ShareError) as caught:
            sharing.share_with(self.t, self.manager, elsewhere, 'viewer')
        self.assertEqual(caught.exception.code, 'recipient_not_found')

    def test_manager_cannot_give_more_than_the_own_share_has(self):
        Share.objects.filter(pk=self.manager_share.pk).update(
            include_audio=False, allow_export=False, expires_at=in_days(10))

        def refused(**kwargs):
            params = {'include_summary': True, 'include_audio': False, 'allow_export': False,
                      'expires_at': in_days(5)}
            params.update(kwargs)
            with self.assertRaises(ShareError) as caught:
                sharing.share_with(self.t, self.manager, self.stranger, 'viewer', **params)
            self.assertEqual(caught.exception.code, 'beyond_own')

        refused(include_audio=True)
        refused(allow_export=True)
        refused(expires_at=in_days(20))
        refused(expires_at=None)
        share = sharing.share_with(self.t, self.manager, self.stranger, 'manager',
                                   include_audio=False, expires_at=in_days(5))
        self.assertEqual(share.role, 'manager')
        # What the owner gave somebody else may stay when the manager changes the rest
        self.assertTrue(self.viewer_share.include_audio)
        sharing.update_share(self.viewer_share, self.manager, 'editor', include_summary=True,
                             include_audio=True, expires_at=None)
        self.viewer_share.refresh_from_db()
        self.assertEqual((self.viewer_share.role, self.viewer_share.include_audio), ('editor', True))
        with self.assertRaises(ShareError):
            sharing.update_share(self.viewer_share, self.manager, 'editor', include_summary=True,
                                 include_audio=True, allow_export=True, expires_at=None)
        # The page does not offer what the manager cannot give
        self.login(self.manager)
        form = self.client.get(self.url('transcription_shares')).content.decode().split('id="share-form"')[1].split('</form>')[0]
        self.assertIn('name="include_summary"', form)
        self.assertNotIn('name="include_audio"', form)
        self.assertNotIn('name="allow_export"', form)

    def test_manager_does_not_export_without_the_flag(self):
        self.login(self.manager)
        self.assertEqual(self.client.get(self.url('export_transcription', format='txt')).status_code, 403)


class OrgLinkBase(SharingViewsBase):
    def setUp(self):
        super().setUp()
        self.site.sharing_org_links_enabled = True
        self.site.save()

    def make_link(self, role='viewer', **kwargs):
        return sharing.create_org_link(self.t, self.owner, role, **kwargs)

    def join(self, user, token):
        self.login(user)
        return self.client.get(reverse('core:share_join', kwargs={'token': token}))


class OrgLinkTest(OrgLinkBase):
    def test_links_are_off_by_default(self):
        self.site.sharing_org_links_enabled = False
        self.site.save()
        with self.assertRaises(ShareError) as caught:
            self.make_link()
        self.assertEqual(caught.exception.code, 'links_off')
        self.login(self.owner)
        self.assertNotContains(self.client.get(self.url('transcription_shares')), 'Link for the organization')
        self.client.post(self.url('org_link_create'), {'role': 'viewer'})
        self.assertFalse(Share.objects.filter(scope='org').exists())

    def test_token_is_shown_once_and_only_its_hash_is_stored(self):
        self.login(self.owner)
        response = self.client.post(self.url('org_link_create'), {'role': 'viewer', 'include_summary': '1'})
        self.assertRedirects(response, self.url('transcription_shares'), fetch_redirect_response=False)
        page = self.client.get(self.url('transcription_shares'))
        self.assertContains(page, 'id="link-url"')
        url = page.content.decode().split('id="link-url" type="text" readonly value="')[1].split('"')[0]
        token = url.rstrip('/').rsplit('/', 1)[1]
        self.assertGreaterEqual(len(token), 40)
        share = Share.objects.get(scope='org')
        self.assertEqual(share.token_hash, sharing.hash_token(token))
        self.assertEqual(share.organization, self.org)
        self.assertIsNone(share.recipient)
        again = self.client.get(self.url('transcription_shares'))
        self.assertNotContains(again, token)
        self.assertContains(again, 'The link is active')
        # Nowhere in the database or the audit trail
        from auditlog.models import LogEntry
        stored = str(list(AuditEvent.objects.values_list('details', flat=True)))
        stored += str(list(LogEntry.objects.values_list('changes', flat=True)))
        stored += str(list(Share.objects.values()))
        self.assertNotIn(token, stored)
        self.assertNotIn(share.token_hash, str(list(LogEntry.objects.values_list('changes', flat=True))))

    def test_colleague_opens_the_link(self):
        _share, token = self.make_link()
        response = self.join(self.stranger, token)
        self.assertRedirects(response, self.url('transcription_detail'))
        self.assertEqual(response['Cache-Control'], 'no-store')
        access = get_access(self.stranger, self.t)
        self.assertEqual(access.role, Role.VIEWER)
        self.assertContains(self.client.get(self.url('transcription_detail')), SECRET)
        self.assertContains(self.client.get(reverse('core:shared_with_me')), 'Board meeting')
        self.assertEqual(self.client.post(self.url('transcription_save'),
                                          {'segment_index': '0', 'text': 'x'}).status_code, 403)
        self.join(self.stranger, token)
        joined = events(AuditEvent.EventType.SHARE_JOINED)
        self.assertEqual(joined.count(), 1)
        self.assertEqual(joined.get().details['member_id'], self.stranger.pk)
        self.assertEqual(ShareMember.objects.count(), 1)

    def test_link_does_nothing_before_it_is_opened(self):
        self.make_link()
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)
        self.login(self.stranger)
        self.assertEqual(self.client.get(self.url('transcription_detail')).status_code, 404)

    def test_anonymous_visitor_is_sent_to_login(self):
        _share, token = self.make_link()
        self.client.logout()
        response = self.client.get(reverse('core:share_join', kwargs={'token': token}))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response['Location'])
        self.assertFalse(ShareMember.objects.exists())

    def test_every_refusal_is_the_same_404(self):
        share, token = self.make_link()
        outsider = self.make_user('outsider', organization=None)
        elsewhere = self.make_user('elsewhere', organization=Organization.objects.create(name='Other'))
        demo = self.make_user('demo')
        self.site.demo_user = demo
        self.site.save()
        bodies = set()
        for user, value in ((outsider, token), (elsewhere, token), (demo, token),
                            (self.stranger, 'wrong-token'), (self.stranger, 'x' * 500)):
            response = self.join(user, value)
            self.assertEqual(response.status_code, 404, user.username)
            bodies.add(response.content)
        self.assertEqual(len(bodies), 1)
        self.assertFalse(ShareMember.objects.exists())

        Share.objects.filter(pk=share.pk).update(expires_at=in_days(-1))
        self.assertEqual(self.join(self.stranger, token).status_code, 404)
        Share.objects.filter(pk=share.pk).update(expires_at=None)
        self.owner.is_active = False
        self.owner.save()
        self.assertEqual(self.join(self.stranger, token).status_code, 404)
        self.owner.is_active = True
        self.owner.save()
        self.site.sharing_org_links_enabled = False
        self.site.save()
        self.assertEqual(self.join(self.stranger, token).status_code, 404)
        self.site.sharing_org_links_enabled = True
        self.site.sharing_enabled = False
        self.site.save()
        self.assertEqual(self.join(self.stranger, token).status_code, 404)
        self.assertFalse(ShareMember.objects.exists())

    def test_owner_moved_to_another_organization(self):
        _share, token = self.make_link()
        self.join(self.stranger, token)
        self.owner.profile.organization = Organization.objects.create(name='Other')
        self.owner.profile.save()
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)
        self.assertEqual(self.join(self.viewer, token).status_code, 404)

    def test_owner_opening_the_own_link_is_not_a_recipient(self):
        _share, token = self.make_link()
        self.assertRedirects(self.join(self.owner, token), self.url('transcription_detail'))
        self.assertFalse(ShareMember.objects.exists())
        self.assertTrue(get_access(self.owner, self.t).is_owner)

    def test_switching_the_link_off_ends_access_of_everyone_who_opened_it(self):
        share, token = self.make_link()
        self.join(self.stranger, token)
        self.login(self.owner)
        self.assertContains(self.client.get(self.url('transcription_shares')), 'Opened by 1 person.')
        self.client.post(self.url('org_link_revoke'))
        share.refresh_from_db()
        self.assertEqual(share.revoked_by, self.owner)
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)
        self.assertEqual(self.join(self.stranger, token).status_code, 404)
        self.assertEqual(events(AuditEvent.EventType.SHARE_REVOKED).count(), 1)

    def test_new_link_replaces_the_old_one(self):
        old, old_token = self.make_link()
        self.join(self.stranger, old_token)
        new, new_token = self.make_link()
        self.assertNotEqual(old_token, new_token)
        old.refresh_from_db()
        self.assertIsNotNone(old.revoked_at)
        self.assertEqual(Share.objects.active().filter(scope='org').count(), 1)
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)
        self.assertEqual(self.join(self.stranger, old_token).status_code, 404)
        self.assertEqual(self.join(self.stranger, new_token).status_code, 302)

    def test_one_active_link_per_transcription(self):
        self.make_link()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Share.objects.create(transcription=self.t, scope='org', organization=self.org,
                                 token_hash='0' * 64, role='viewer')

    def test_administrator_switch_suspends_and_restores(self):
        _share, token = self.make_link()
        self.join(self.stranger, token)
        self.site.sharing_org_links_enabled = False
        self.site.save()
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)
        self.assertEqual(get_access(self.viewer, self.t).role, Role.VIEWER)  # personal shares stay
        self.login(self.owner)
        page = self.client.get(self.url('transcription_shares'))
        self.assertContains(page, 'Links are switched off by the administrator')
        self.assertNotContains(page, 'id="link-form"')
        self.client.post(self.url('org_link_revoke'))  # the owner can still end it
        self.assertIsNone(sharing.org_link(self.t))

    def test_role_of_a_link_is_capped(self):
        with self.assertRaises(ShareError) as caught:
            self.make_link('editor')
        self.assertEqual(caught.exception.code, 'role_not_allowed')
        with self.assertRaises(ShareError):
            self.make_link('manager')
        self.site.sharing_org_link_max_role = 'editor'
        self.site.sharing_max_role = 'manager'
        self.site.save()
        with self.assertRaises(ShareError):
            self.make_link('manager')  # never through a link
        _share, token = self.make_link('editor')
        self.join(self.stranger, token)
        self.assertEqual(get_access(self.stranger, self.t).role, Role.EDITOR)
        self.site.sharing_org_link_max_role = 'viewer'
        self.site.save()
        self.assertEqual(get_access(self.stranger, self.t).role, Role.VIEWER)
        self.site.sharing_org_link_max_role = 'editor'
        self.site.sharing_max_role = 'viewer'
        self.site.save()
        self.assertEqual(get_access(self.stranger, self.t).role, Role.VIEWER)

    def test_changing_the_link_keeps_it_and_its_users(self):
        share, token = self.make_link(include_audio=False)
        self.join(self.stranger, token)
        self.assertFalse(get_access(self.stranger, self.t).allows('play_audio'))
        self.login(self.owner)
        self.client.post(self.url('org_link_update'),
                         {'role': 'viewer', 'include_audio': '1', 'allow_export': '1', 'expires': day(3)})
        share.refresh_from_db()
        self.assertEqual(share.token_hash, sharing.hash_token(token))
        access = get_access(self.stranger, self.t)
        self.assertTrue(access.allows('play_audio') and access.allows('export'))
        self.assertFalse(access.allows('view_summary'))
        self.assertIsNotNone(share.expires_at)

    def test_personal_share_and_link_add_up(self):
        self.site.sharing_org_link_max_role = 'editor'
        self.site.save()
        self.viewer_share.include_summary = False
        self.viewer_share.save()
        _share, token = self.make_link('editor', include_summary=True, include_audio=False, allow_export=True)
        self.join(self.viewer, token)
        access = get_access(self.viewer, self.t)
        self.assertEqual(access.role, Role.EDITOR)
        self.assertTrue(access.include_summary and access.include_audio and access.allow_export)
        self.assertEqual(Transcription.objects.shared_with(self.viewer).count(), 1)
        self.login(self.viewer)
        self.assertContains(self.client.get(reverse('core:shared_with_me')), 'Editor')
        # Leaving removes both ways in
        self.client.post(self.url('share_leave'))
        self.assertEqual(get_access(self.viewer, self.t).role, Role.NONE)
        self.assertFalse(ShareMember.objects.exists())
        self.assertEqual(events(AuditEvent.EventType.SHARE_LEFT).count(), 2)

    def test_deactivated_user_loses_the_membership_for_good(self):
        _share, token = self.make_link()
        self.join(self.stranger, token)
        self.stranger.is_active = False
        self.stranger.save()
        self.assertFalse(ShareMember.objects.exists())
        self.stranger.is_active = True
        self.stranger.save()
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)

    def test_user_moved_out_of_the_organization_loses_access(self):
        _share, token = self.make_link()
        self.join(self.stranger, token)
        self.stranger.profile.organization = None
        self.stranger.profile.save()
        self.assertEqual(get_access(self.stranger, self.t).role, Role.NONE)

    def test_link_of_an_unfinished_or_ephemeral_transcription(self):
        Transcription.objects.filter(pk=self.t.pk).update(status='processing')
        with self.assertRaises(ShareError):
            self.make_link()
        Transcription.objects.filter(pk=self.t.pk).update(status='completed')
        _share, token = self.make_link()
        Transcription.objects.filter(pk=self.t.pk).update(is_ephemeral=True)
        self.assertEqual(self.join(self.stranger, token).status_code, 404)

    def test_link_dies_with_the_transcription(self):
        _share, token = self.make_link()
        self.join(self.stranger, token)
        self.t.delete()
        self.assertFalse(Share.objects.exists())
        self.assertFalse(ShareMember.objects.exists())
        self.assertEqual(self.join(self.stranger, token).status_code, 404)

    def test_recipients_cannot_see_who_else_opened_the_link(self):
        _share, token = self.make_link()
        self.join(self.stranger, token)
        self.join(self.viewer, token)
        page = self.client.get(self.url('transcription_detail')).content.decode()
        self.assertNotIn('Standa', page)
        self.assertEqual(self.client.get(self.url('transcription_shares')).status_code, 403)

    def test_admin_lists_links_without_the_hash(self):
        share, token = self.make_link()
        self.join(self.stranger, token)
        admin = self.make_user('root', is_staff=True, is_superuser=True)
        self.login(admin)
        page = self.client.get(reverse('admin:core_share_change', args=[share.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'stranger')
        self.assertNotContains(page, share.token_hash)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   EMAIL_HOST='smtp.example.com', SITE_URL='https://ink.example.com')
class ShareEmailTest(SharingViewsBase):
    def setUp(self):
        super().setUp()
        self.site.email_notifications_enabled = True
        self.site.sharing_email_notifications = True
        self.site.save()
        self.stranger.profile.email_notifications = True
        self.stranger.profile.save()

    def share(self, **kwargs):
        with patch('core.notifications.send_notification_email.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                sharing.share_with(self.t, self.owner, self.stranger, 'viewer', **kwargs)
        return delay

    def test_new_share_is_announced_once(self):
        delay = self.share()
        delay.assert_called_once_with(
            'transcription_shared', self.stranger.pk,
            {'transcription_id': str(self.t.pk), 'sharer_name': 'Olga Owner'})
        self.assertFalse(self.share(include_audio=False).called)  # a change is not announced

    def test_switches_and_the_recipients_preference(self):
        self.stranger.profile.email_notifications = False
        self.stranger.profile.save()
        self.assertFalse(self.share().called)
        sharing.revoke(Share.objects.get(recipient=self.stranger), self.owner)
        self.stranger.profile.email_notifications = True
        self.stranger.profile.save()
        self.site.sharing_email_notifications = False
        self.site.save()
        self.assertFalse(self.share().called)
        sharing.revoke(Share.objects.active().get(recipient=self.stranger), self.owner)
        self.site.sharing_email_notifications = True
        self.site.email_notifications_enabled = False
        self.site.save()
        self.assertFalse(self.share().called)

    def test_off_by_default(self):
        from core.models import SiteSettings
        self.assertFalse(SiteSettings._meta.get_field('sharing_email_notifications').default)

    def test_link_opened_by_a_colleague_sends_nothing(self):
        self.site.sharing_org_links_enabled = True
        self.site.save()
        with patch('core.notifications.send_notification_email.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                _share, token = sharing.create_org_link(self.t, self.owner, 'viewer')
                sharing.join_org_link(self.stranger, token)
        self.assertFalse(delay.called)

    def test_message_names_the_sharer_and_nothing_of_the_content(self):
        send_notification_email.run(
            'transcription_shared', self.stranger.pk,
            {'transcription_id': str(self.t.pk), 'sharer_name': 'Olga Owner'})
        message = mail.outbox[0]
        self.assertEqual(message.to, ['stranger@example.com'])
        html = message.alternatives[0][0]
        for body in (message.subject + message.body, html):
            self.assertIn('Olga Owner', body)
            self.assertNotIn('Board meeting', body)
            self.assertNotIn('owner.mp3', body)
            self.assertNotIn(SECRET, body)
        self.assertIn(f'https://ink.example.com/transcriptions/{self.t.pk}/', message.body)
        sent = events(AuditEvent.EventType.EMAIL_SENT).get()
        self.assertEqual(sent.details['type'], 'transcription_shared')

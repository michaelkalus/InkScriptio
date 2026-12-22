"""The owner's overview of what they share: badge and filter in the list of own transcriptions."""
import datetime

from django.urls import reverse
from django.utils import timezone

from core import sharing
from core.models import Share, ShareGroup, Transcription
from core.tests.test_sharing_views import SharingViewsBase


class SharedFilterTest(SharingViewsBase):
    def setUp(self):
        super().setUp()
        self.private = Transcription.objects.create(
            owner=self.owner, status='completed', title='Private notes', text='x', segments=[])
        self.list_url = reverse('core:transcription_list')

    def titles(self, query=''):
        self.login(self.owner)
        page = self.client.get(self.list_url + query)
        self.assertEqual(page.status_code, 200)
        return page, [t.pk for t in page.context['transcriptions']]

    def test_badge_says_with_whom(self):
        page, _ids = self.titles()
        self.assertContains(page, 'Shared with: 2 people')
        self.assertContains(page, '>shared<', count=1)  # the private one has no badge
        dashboard = self.client.get(reverse('core:dashboard'))
        self.assertContains(dashboard, 'Shared with: 2 people')

    def test_filter_keeps_only_what_is_shared_now(self):
        _page, ids = self.titles()
        self.assertEqual(set(ids), {self.t.pk, self.private.pk})
        page, ids = self.titles('?shared=any')
        self.assertEqual(ids, [self.t.pk])
        self.assertContains(page, 'filtered')
        # Ended and expired shares do not count
        sharing.revoke(self.viewer_share, self.owner)
        Share.objects.filter(pk=self.editor_share.pk).update(
            expires_at=timezone.now() - datetime.timedelta(days=1))
        page, ids = self.titles('?shared=any')
        self.assertEqual(ids, [])
        self.assertNotContains(self.titles()[0], '>shared<')

    def test_filter_by_kind(self):
        self.site.sharing_org_links_enabled = True
        self.site.sharing_groups_enabled = True
        self.site.save()
        group = ShareGroup.objects.create(organization=self.org, external_id='g-1', name='Legal')
        sharing.share_with_group(self.private, self.owner, group, 'viewer')
        sharing.create_org_link(self.private, self.owner, 'viewer')
        self.assertEqual(self.titles('?shared=person')[1], [self.t.pk])
        self.assertEqual(self.titles('?shared=group')[1], [self.private.pk])
        page, ids = self.titles('?shared=link')
        self.assertEqual(ids, [self.private.pk])
        self.assertContains(page, 'Shared with: 1 group, link for the organization')
        self.assertEqual(set(self.titles('?shared=any')[1]), {self.t.pk, self.private.pk})
        page, ids = self.titles('?shared=nonsense')  # an unknown value is no filter at all
        self.assertEqual(len(ids), 2)
        self.assertNotContains(page, 'filtered')

    def test_only_own_transcriptions_and_no_trace_for_recipients(self):
        """The list stays the owner's own; a recipient learns nothing about other shares."""
        self.login(self.viewer)
        page = self.client.get(self.list_url + '?shared=any')
        self.assertEqual(list(page.context['transcriptions']), [])
        shared = self.client.get(reverse('core:shared_with_me'))
        self.assertNotContains(shared, '2 people')
        self.assertNotContains(shared, '>shared<')
        self.assertNotContains(self.client.get(reverse('core:dashboard')), '>shared<')

    def test_page_links_keep_the_filter_whatever_the_search_holds(self):
        for index in range(25):
            extra = Transcription.objects.create(
                owner=self.owner, status='completed', title=f'#weekly & more {index}',
                text='#weekly & more', segments=[])
            sharing.share_with(extra, self.owner, self.viewer, 'viewer')
        self.login(self.owner)
        page = self.client.get(self.list_url, {'search': '#weekly & more', 'shared': 'person'})
        self.assertEqual(page.context['total_count'], 25)
        self.assertContains(page, '?page=2&search=%23weekly+%26+more&amp;shared=person')
        second = self.client.get(self.list_url + '?page=2&search=%23weekly+%26+more&shared=person')
        self.assertEqual(len(second.context['transcriptions']), 5)

    def test_administrator_filters_the_shares_by_state(self):
        root = self.make_user('root', is_staff=True, is_superuser=True)
        sharing.revoke(self.viewer_share, self.owner)
        self.login(root)
        url = reverse('admin:core_share_changelist')
        expired = sharing.share_with(self.t, self.owner, self.stranger, 'viewer')
        Share.objects.filter(pk=expired.pk).update(expires_at=timezone.now() - datetime.timedelta(days=1))
        for state, expected in (('current', [self.editor_share.pk]), ('ended', [self.viewer_share.pk]),
                                ('expired', [expired.pk])):
            page = self.client.get(url, {'state': state})
            self.assertEqual([s.pk for s in page.context['cl'].result_list], expected, state)
        from django.utils import translation
        with translation.override('cs'):
            from core.admin import ShareStateFilter
            labels = [str(label) for _value, label in ShareStateFilter.lookups(None, None, None)]
        self.assertEqual(labels[0], 'Trvaj\u00edc\u00ed')

    def test_nothing_changes_while_sharing_is_off(self):
        self.site.sharing_enabled = False
        self.site.save()
        page, ids = self.titles('?shared=any')
        self.assertEqual(len(ids), 2)  # the parameter is ignored
        self.assertNotContains(page, 'filtered')
        self.assertNotContains(page, 'Clear filters')
        self.assertNotContains(page, 'id="shared"')
        self.assertNotContains(page, '>shared<')

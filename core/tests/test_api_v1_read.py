import datetime
import uuid

from django.utils import timezone

from accounts.models import ApiKey, AuditEvent
from core.models import AIToolResult, Share, ShareMember, SummaryTemplate, Tag, Transcription
from core.tests.sharing_base import SECRET, SUMMARY_SECRET, SharingTestCase

URL = '/api/v1/transcriptions'


class ApiV1ReadTestCase(SharingTestCase):
    def setUp(self):
        super().setUp()
        self.site.api_enabled = True
        self.site.sharing_org_links_enabled = True
        self.site.save()
        self.keys = {}
        for user in (self.owner, self.viewer, self.editor, self.stranger):
            # Read keys need a recent web sign-in (api_read_sign_in_max_age_days).
            user.last_login = timezone.now()
            user.save(update_fields=['last_login'])
        for user in (self.owner, self.viewer, self.editor):
            _key, plain = ApiKey.create_key(user, 'k', scopes=['read'])
            self.keys[user.username] = {'HTTP_AUTHORIZATION': f'Bearer {plain}'}

    def get(self, user, path=URL, **params):
        return self.client.get(path, params, **self.keys[user.username])

    def detail(self, user, pk=None):
        return self.get(user, f'{URL}/{pk or self.t.pk}')

    def export_share(self, **extra):
        self.viewer_share.allow_export = True
        for k, v in extra.items():
            setattr(self.viewer_share, k, v)
        self.viewer_share.save()

    def org_share(self, member, **flags):
        share = Share.objects.create(
            transcription=self.t, scope='org', organization=self.org, role='viewer',
            created_by=self.owner, token_hash='a' * 64, **flags)
        ShareMember.objects.create(share=share, user=member)
        return share


class ListDetailTest(ApiV1ReadTestCase):
    def test_owner_lists_own(self):
        data = self.get(self.owner).json()
        self.assertEqual(data['total'], 1)
        item = data['items'][0]
        self.assertEqual(sorted(item), sorted([
            'id', 'title', 'status', 'created_at', 'completed_at', 'duration_s', 'language',
            'access', 'owner', 'tags', 'speakers', 'has_summary', 'segments', 'characters',
            'revision']))
        self.assertEqual(item['id'], str(self.t.pk))
        self.assertEqual(item['title'], 'Board meeting')
        self.assertEqual(item['status'], 'done')
        self.assertEqual(item['access'], 'owner')
        self.assertIsNone(item['owner'])
        self.assertEqual(item['tags'], ['owner-tag'])
        self.assertEqual(item['speakers'], ['SPEAKER_00', 'SPEAKER_01'])
        self.assertTrue(item['has_summary'])
        self.assertEqual(item['segments'], 2)
        self.assertEqual(item['characters'], len(SECRET))
        self.assertEqual(item['duration_s'], 60.0)
        self.assertNotIn(SECRET, str(data))
        self.assertEqual(data['next_page'], None)

    def test_title_falls_back_to_filename_and_snapshot(self):
        self.t.title = ''
        self.t.save()
        self.assertEqual(self.get(self.owner).json()['items'][0]['title'], 'owner.mp3')
        self.t.media_file = None
        self.t.original_filename_snapshot = 'snap.mp3'
        self.t.save()
        self.assertEqual(self.get(self.owner).json()['items'][0]['title'], 'snap.mp3')

    def test_viewer_without_export_sees_nothing(self):
        data = self.get(self.viewer).json()
        self.assertEqual(data['items'], [])
        self.assertEqual(data['total'], 0)
        missing = self.detail(self.viewer, uuid.uuid4())
        bad = self.detail(self.viewer, 'not-a-uuid')
        mine = self.detail(self.viewer)
        for response in (missing, bad, mine):
            self.assertEqual(response.status_code, 404)
        self.assertEqual(mine.content, missing.content)
        self.assertEqual(bad.content, missing.content)
        self.assertEqual(missing.json(), {'error': 'not found'})

    def test_export_share_listed_with_owner_name_no_tags(self):
        self.export_share()
        item = self.get(self.viewer).json()['items'][0]
        self.assertEqual(item['access'], 'shared')
        self.assertEqual(item['owner'], 'Olga Owner')
        self.assertEqual(item['tags'], [])
        self.assertEqual(self.detail(self.viewer).status_code, 200)

    def test_tag_filter_excludes_shared(self):
        self.export_share()
        self.assertEqual(self.get(self.owner, tag='owner-tag').json()['total'], 1)
        self.assertEqual(self.get(self.viewer, tag='owner-tag').json()['total'], 0)
        # viewer's own tag of the same name does not match the shared row either
        mine = Tag.objects.create(name='owner-tag', owner=self.viewer)
        self.assertEqual(self.get(self.viewer, tag='owner-tag').json()['total'], 0)
        mine.delete()

    def test_scope_filter(self):
        self.export_share()
        self.assertEqual(self.get(self.owner, scope='shared').json()['total'], 0)
        self.assertEqual(self.get(self.viewer, scope='own').json()['total'], 0)
        self.assertEqual(self.get(self.viewer, scope='shared').json()['total'], 1)
        self.assertEqual(self.get(self.owner, scope='own').json()['total'], 1)

    def test_summary_needs_include_summary_even_with_export_from_other_share(self):
        self.export_share(include_summary=False)
        org = self.org_share(self.viewer, include_summary=True, allow_export=False)
        item = self.get(self.viewer).json()['items'][0]
        self.assertTrue(item['has_summary'])
        self.assertEqual(self.detail(self.viewer).json()['summary']['text'], SUMMARY_SECRET)
        org.revoked_at = timezone.now()
        org.save()
        self.assertFalse(self.get(self.viewer).json()['items'][0]['has_summary'])
        data = self.detail(self.viewer).json()
        self.assertIsNone(data['summary'])
        self.assertNotIn(SUMMARY_SECRET, str(data))

    def test_shared_summary_template_hidden(self):
        template = SummaryTemplate.objects.create(
            owner=self.owner, name='Secret template name', prompt='x')
        self.summary.template = template
        self.summary.save()
        self.export_share()
        self.assertIsNone(self.detail(self.viewer).json()['summary']['template'])
        own = self.detail(self.owner).json()['summary']
        self.assertEqual(own['template'], 'Secret template name')
        self.assertEqual(sorted(own), ['created_at', 'template', 'text'])

    def test_error_is_fixed_code(self):
        self.t.status = Transcription.Status.FAILED
        self.t.error_message = 'Traceback /srv/x'
        self.t.save()
        data = self.detail(self.owner).json()
        self.assertEqual(data['error'], 'failed')
        self.assertEqual(data['status'], 'error')
        self.t.status = Transcription.Status.CANCELLED
        self.t.save()
        self.assertEqual(self.detail(self.owner).json()['error'], 'cancelled')
        self.t.status = Transcription.Status.COMPLETED
        self.t.save()
        self.assertNotIn('error', self.detail(self.owner).json())

    def test_unfinished_summary_not_usable(self):
        self.summary.result = {'status': 'processing', 'text': ''}
        self.summary.save()
        self.assertFalse(self.get(self.owner).json()['items'][0]['has_summary'])
        self.assertIsNone(self.detail(self.owner).json()['summary'])

    def test_latest_usable_summary_wins(self):
        AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            result={'status': 'failed', 'text': 'bad'}, llm_provider='ollama')
        self.assertEqual(self.detail(self.owner).json()['summary']['text'], SUMMARY_SECRET)

    def test_detail_has_ai_disclosure_when_on(self):
        self.site.ai_disclosure_summary_enabled = True
        self.site.ai_disclosure_summary_text = 'AI summary'
        self.site.ai_disclosure_transcription_enabled = True
        self.site.ai_disclosure_transcription_text = 'AI transcript'
        self.site.save()
        data = self.detail(self.owner).json()
        self.assertEqual(data['ai_disclosure'], {'transcript': 'AI transcript', 'summary': 'AI summary'})
        self.assertNotIn(SECRET, str(data))

    def test_ephemeral_never_listed(self):
        e = Transcription.objects.create(
            owner=self.owner, status=Transcription.Status.COMPLETED, is_ephemeral=True, text='x')
        self.assertEqual(self.get(self.owner).json()['total'], 1)
        self.assertEqual(self.detail(self.owner, e.pk).status_code, 404)

    def test_pagination_and_bad_params(self):
        for i in range(4):
            Transcription.objects.create(
                owner=self.owner, status=Transcription.Status.PENDING, title=f't{i}')
        data = self.get(self.owner, page_size=2).json()
        self.assertEqual((data['total'], len(data['items']), data['next_page']), (5, 2, 2))
        last = self.get(self.owner, page_size=2, page=3).json()
        self.assertEqual((len(last['items']), last['next_page']), (1, None))
        self.assertEqual(self.get(self.owner, page_size=2, page=9).json()['items'], [])
        asc = self.get(self.owner, sort='created_at').json()['items']
        desc = self.get(self.owner).json()['items']
        self.assertEqual([i['id'] for i in asc], [i['id'] for i in reversed(desc)])
        self.assertEqual(self.get(self.owner, status='queued').json()['total'], 4)
        self.assertEqual(self.get(self.owner, status='done').json()['total'], 1)
        for params in ({'page': 0}, {'page': 'x'}, {'page_size': 0}, {'page_size': 101},
                       {'page_size': 'x'}, {'sort': 'title'}, {'scope': 'x'},
                       {'status': 'completed'}, {'from': 'yesterday'}, {'to': '2026-13-01'}):
            with self.subTest(params=params):
                response = self.get(self.owner, **params)
                self.assertEqual(response.status_code, 400)
                body = response.json()
                self.assertEqual(body['error'], 'bad request')
                self.assertIn('detail', body)

    def test_date_filter_inclusive(self):
        prague = timezone.get_current_timezone()
        day = datetime.datetime(2026, 3, 10, 23, 30, tzinfo=prague)
        Transcription.objects.filter(pk=self.t.pk).update(created_at=day)
        self.assertEqual(self.get(self.owner, **{'from': '2026-03-10', 'to': '2026-03-10'}).json()['total'], 1)
        self.assertEqual(self.get(self.owner, **{'from': '2026-03-11'}).json()['total'], 0)
        self.assertEqual(self.get(self.owner, to='2026-03-09').json()['total'], 0)

    def test_detail_audit_has_share_ids_no_text(self):
        self.export_share()
        self.org_share(self.viewer, allow_export=False)
        self.detail(self.viewer)
        event = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ).latest('timestamp')
        self.assertEqual(event.details['transcription_id'], str(self.t.pk))
        self.assertEqual(event.details['endpoint'], 'detail')
        self.assertTrue(event.details['api_key_prefix'])
        self.assertEqual(event.details['share_ids'], [str(self.viewer_share.pk)])
        self.assertNotIn(SECRET, str(event.details))
        self.assertNotIn(SUMMARY_SECRET, str(event.details))

    def test_owner_detail_audit_has_no_share_ids(self):
        self.detail(self.owner)
        event = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ).latest('timestamp')
        self.assertNotIn('share_ids', event.details)

    def test_list_query_count_constant(self):
        self.export_share()
        few = self._count_for(self.viewer)
        for i in range(5):
            t = Transcription.objects.create(
                owner=self.owner, status=Transcription.Status.COMPLETED, title=f'x{i}', text='a')
            t.tags.add(self.tag)
            AIToolResult.objects.create(
                transcription=t, tool_type=AIToolResult.ToolType.SUMMARY,
                result={'status': 'completed', 'text': 's'}, llm_provider='ollama')
            Share.objects.create(transcription=t, recipient=self.viewer, role='viewer',
                                 allow_export=True, created_by=self.owner)
        self.assertEqual(self._count_for(self.viewer), few)
        owner_few = self._count_for(self.owner)
        for i in range(5):
            t = Transcription.objects.create(
                owner=self.owner, status=Transcription.Status.COMPLETED, title=f'y{i}', text='a')
            t.tags.add(self.tag)
            AIToolResult.objects.create(
                transcription=t, tool_type=AIToolResult.ToolType.SUMMARY,
                result={'status': 'completed', 'text': 's'}, llm_provider='ollama')
        self.assertEqual(self._count_for(self.owner), owner_few)

    def test_page_upper_bound(self):
        self.assertEqual(self.get(self.owner, page=10000).status_code, 200)
        response = self.get(self.owner, page=10001)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'bad request')
        self.assertIn('detail', response.json())

    def test_detail_omits_empty_ai_disclosure(self):
        self.site.ai_disclosure_summary_enabled = False
        self.site.ai_disclosure_transcription_enabled = False
        self.site.save()
        self.assertNotIn('ai_disclosure', self.detail(self.owner).json())

    def _count_for(self, user):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.get(user)
        return len(ctx)

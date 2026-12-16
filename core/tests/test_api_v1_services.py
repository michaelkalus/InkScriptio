import json
import uuid

from django.test import RequestFactory

from accounts.models import ApiKey, AuditEvent
from core.api_v1.read import ApiError, BadParam, _int_param, content_data, detail_data, list_data
from core.api_v1.search import search_data
from core.models import Transcription
from core.tests.test_api_v1_read import ApiV1ReadTestCase


class ServiceFunctionsTest(ApiV1ReadTestCase):
    def request_for(self, user):
        request = RequestFactory().get('/')
        request.user = user
        request.api_key = ApiKey.objects.filter(owner=user).first()
        return request

    def make_transcription(self, **fields):
        defaults = dict(owner=self.owner, title='Extra', status=Transcription.Status.COMPLETED)
        defaults.update(fields)
        return Transcription.objects.create(**defaults)

    def test_list_data_equals_rest_body(self):
        request = self.request_for(self.owner)
        self.assertEqual(list_data(request, {}), self.get(self.owner).json())

    def test_list_data_keeps_status_filter(self):
        request = self.request_for(self.owner)
        self.assertEqual(list_data(request, {'status': 'done'})['total'], 1)
        self.assertEqual(list_data(request, {'status': 'error'})['total'], 0)

    def test_search_data_ignores_status(self):
        request = self.request_for(self.owner)
        body = {'q': 'Board', 'status': 'bogus'}
        self.assertGreaterEqual(search_data(request, body)['total'], 1)

    def test_search_data_equals_rest_body(self):
        request = self.request_for(self.owner)
        rest = self.client.post(
            '/api/v1/search', data=json.dumps({'q': 'Board'}),
            content_type='application/json', **self.keys[self.owner.username])
        self.assertEqual(rest.status_code, 200)
        self.assertEqual(search_data(request, {'q': 'Board'}), rest.json())

    def test_content_data_char_budget_limits_page(self):
        t = self.make_transcription(
            text='x' * 1000,
            segments=[{'start': i, 'end': i + 1, 'text': 'a' * 100} for i in range(10)])
        data = content_data(self.request_for(self.owner), str(t.pk), {}, char_budget=250)
        self.assertEqual(len(data['segments']), 2)
        self.assertEqual(data['next_offset'], 2)

    def test_content_data_segment_size_default_equals_rest_body(self):
        t = self.make_transcription(
            text='x', segments=[{'start': i, 'end': i + 1, 'speaker': 'S', 'text': 'abcdefghij'}
                                for i in range(1000)])
        params = {'limit': '1000', 'offset': '3'}
        rest = self.get(self.owner, f'/api/v1/transcriptions/{t.pk}/content', **params)
        self.assertEqual(rest.status_code, 200)
        request = self.request_for(self.owner)
        self.assertEqual(content_data(request, str(t.pk), params), rest.json())
        self.assertEqual(content_data(request, str(t.pk), params, segment_size=None), rest.json())

    def test_content_data_segment_size_sets_the_cost(self):
        t = self.make_transcription(
            text='x', segments=[{'start': i, 'end': i + 1, 'text': 'a'} for i in range(10)])
        seen = []

        def cost(segment):
            seen.append(segment['index'])
            return 100

        data = content_data(self.request_for(self.owner), str(t.pk), {}, char_budget=250,
                            segment_size=cost)
        self.assertEqual([s['index'] for s in data['segments']], [0, 1])
        self.assertEqual(data['next_offset'], 2)
        self.assertEqual(seen, [0, 1, 2])
        # at least one segment, even when it alone is over the budget
        data = content_data(self.request_for(self.owner), str(t.pk), {}, char_budget=50,
                            segment_size=cost)
        self.assertEqual(len(data['segments']), 1)

    def test_content_data_not_ready_raises_api_error(self):
        t = self.make_transcription(status=Transcription.Status.PROCESSING)
        with self.assertRaises(ApiError) as ctx:
            content_data(self.request_for(self.owner), str(t.pk), {})
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.payload, {'error': 'not ready', 'status': 'processing'})

    def test_detail_data_unknown_id_raises_404(self):
        with self.assertRaises(ApiError) as ctx:
            detail_data(self.request_for(self.owner), str(uuid.uuid4()))
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(ctx.exception.payload, {'error': 'not found'})

    def test_via_is_recorded_only_when_not_api(self):
        request = self.request_for(self.owner)
        detail_data(request, str(self.t.pk), via='mcp')
        self.assertEqual(
            AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ).latest(
                'timestamp').details['via'], 'mcp')
        AuditEvent.objects.all().delete()
        self.assertEqual(self.detail(self.owner).status_code, 200)
        details = AuditEvent.objects.get(event_type=AuditEvent.EventType.API_READ).details
        self.assertNotIn('via', details)

    def test_int_param_rejects_bool_none_and_float(self):
        for bad in (True, None, 1.5, [1], {'a': 1}):
            with self.assertRaises(BadParam):
                _int_param({'n': bad}, 'n', 1, 1)
        self.assertEqual(_int_param({}, 'n', 7, 1), 7)
        self.assertEqual(_int_param({'n': 3}, 'n', 7, 1), 3)
        self.assertEqual(_int_param({'n': '3'}, 'n', 7, 1), 3)

    def test_content_data_text_fallback_is_one_audit_row(self):
        t = self.make_transcription(text='hello world', segments=[])
        request = self.request_for(self.owner)
        data = content_data(request, str(t.pk), {}, text_when_no_segments=True)
        self.assertEqual(data['text'], 'hello world')
        self.assertEqual(
            AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ).count(), 1)

    def test_shared_export_audit_carries_caller_channel(self):
        self.export_share()
        request = self.request_for(self.viewer)
        content_data(request, str(self.t.pk), {'format': 'txt'}, via='mcp')
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.SHARED_EXPORT)
        self.assertEqual(event.details['via'], 'mcp')
        AuditEvent.objects.all().delete()
        response = self.get(self.viewer, f'/api/v1/transcriptions/{self.t.pk}/content', format='txt')
        self.assertEqual(response.status_code, 200)
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.SHARED_EXPORT)
        self.assertEqual(event.details['via'], 'api')

    def test_text_fallback_not_used_when_segments_exist(self):
        data = content_data(self.request_for(self.owner), str(self.t.pk), {},
                            text_when_no_segments=True)
        self.assertIn('segments', data)
        self.assertNotIn('text', data)

    def test_search_summary_match_only_with_visible_summary(self):
        """One visibility snapshot: a summary revoked between two checks never yields a
        summary match on an item whose has_summary is false."""
        from unittest import mock

        from core import access
        real = access.api_summary_visible_ids
        calls = []

        def revoked_after_first_call(user, ids):
            calls.append(list(ids))
            return real(user, ids) if len(calls) == 1 else set()

        request = self.request_for(self.owner)
        with mock.patch.object(access, 'api_summary_visible_ids', side_effect=revoked_after_first_call):
            data = search_data(request, {'q': 'confidential summary'})
        self.assertEqual(data['total'], 1)
        for item in data['items']:
            if any(match['field'] == 'summary' for match in item['matches']):
                self.assertTrue(item['has_summary'], item['id'])
        self.assertEqual(len(calls), 1)

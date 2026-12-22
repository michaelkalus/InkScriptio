from django.test import override_settings
from django.urls import reverse
from django.utils import translation

from accounts.models import AuditEvent
from core.api_v1 import read
from core.models import Share, Transcription
from core.tests.sharing_base import SECRET
from core.tests.test_api_v1_read import ApiV1ReadTestCase

URL = '/api/v1/transcriptions'


def make_segments(n, text='word'):
    return [{'start': float(i), 'end': float(i) + 1, 'text': f'{text}{i}', 'speaker': 'S'}
            for i in range(n)]


class ContentTestBase(ApiV1ReadTestCase):
    def content(self, user, pk=None, **params):
        return self.get(user, f'{URL}/{pk or self.t.pk}/content', **params)



class ContentSegmentsTest(ContentTestBase):
    def test_default_segments_shape(self):
        data = self.content(self.owner).json()
        self.assertEqual(data['total'], 2)
        self.assertEqual(data['offset'], 0)
        self.assertEqual(data['limit'], 200)
        self.assertIsNone(data['next_offset'])
        self.assertEqual(data['revision'], self.t.revision)
        self.assertEqual(data['segments'][0], {
            'index': 0, 'start': 0.0, 'end': 1.0, 'speaker': 'SPEAKER_00', 'text': SECRET})

    def test_paging_covers_all_exactly_once(self):
        self.t.segments = make_segments(25)
        self.t.save()
        seen, offset = [], 0
        while offset is not None:
            data = self.content(self.owner, limit=10, offset=offset).json()
            seen += [s['index'] for s in data['segments']]
            offset = data['next_offset']
        self.assertEqual(seen, list(range(25)))

    def test_limit_max_and_bad_params(self):
        self.assertEqual(self.content(self.owner, limit=1001).status_code, 400)
        self.assertEqual(self.content(self.owner, limit=0).status_code, 400)
        self.assertEqual(self.content(self.owner, offset=-1).status_code, 400)
        self.assertEqual(self.content(self.owner, offset='x').status_code, 400)
        self.assertEqual(self.content(self.owner, revision='x').status_code, 400)

    def test_offset_upper_bound(self):
        self.assertEqual(self.content(self.owner, offset=read.OFFSET_MAX).status_code, 200)
        response = self.content(self.owner, offset=read.OFFSET_MAX + 1)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'bad request')
        self.assertIn('detail', response.json())

    def test_char_budget_cuts_page(self):
        self.t.segments = [
            {'start': i, 'end': i + 1, 'text': 'x' * 20000} for i in range(5)]
        self.t.save()
        data = self.content(self.owner).json()
        self.assertEqual(len(data['segments']), 3)
        self.assertEqual(data['next_offset'], 3)
        data = self.content(self.owner, offset=3).json()
        self.assertEqual(len(data['segments']), 2)
        self.assertIsNone(data['next_offset'])

    def test_single_oversized_segment_alone(self):
        self.t.segments = [{'start': 0, 'end': 1, 'text': 'y' * 70000},
                           {'start': 1, 'end': 2, 'text': 'z'}]
        self.t.save()
        data = self.content(self.owner).json()
        self.assertEqual([s['index'] for s in data['segments']], [0])
        self.assertEqual(data['next_offset'], 1)

    def test_offset_past_end_is_empty(self):
        data = self.content(self.owner, offset=50).json()
        self.assertEqual(data['segments'], [])
        self.assertIsNone(data['next_offset'])


class ContentTextTest(ContentTestBase):
    def test_text_char_paging(self):
        self.t.text = 'abcdefghij' * 10
        self.t.save()
        out, offset = '', 0
        while offset is not None:
            data = self.content(self.owner, format='text', limit=30, offset=offset).json()
            self.assertEqual(data['total'], 100)
            out += data['text']
            offset = data['next_offset']
        self.assertEqual(out, self.t.text)

    def test_text_default_and_limit_max(self):
        data = self.content(self.owner, format='text').json()
        self.assertEqual((data['text'], data['limit']), (SECRET, 60000))
        self.assertEqual(self.content(self.owner, format='text', limit=60001).status_code, 400)


class ContentGateTest(ContentTestBase):
    def test_revision_mismatch_409(self):
        response = self.content(self.owner, revision=self.t.revision + 1)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {'error': 'revision changed', 'revision': self.t.revision})
        self.assertEqual(self.content(self.owner, revision=self.t.revision).status_code, 200)

    def test_not_ready_409_with_status(self):
        for status, api in ((Transcription.Status.PROCESSING, 'processing'),
                            (Transcription.Status.FAILED, 'error')):
            self.t.status = status
            self.t.save()
            response = self.content(self.owner)
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json(), {'error': 'not ready', 'status': api})

    def test_revision_checked_before_status(self):
        self.t.status = Transcription.Status.PROCESSING
        self.t.save()
        response = self.content(self.owner, revision=self.t.revision + 5)
        self.assertEqual(response.json()['error'], 'revision changed')

    def test_404_before_format_check(self):
        self.assertEqual(self.content(self.stranger_user(), format='nope').status_code, 404)
        self.assertEqual(self.content(self.owner, pk='not-a-uuid', format='nope').status_code, 404)

    def stranger_user(self):
        from accounts.models import ApiKey
        _key, plain = ApiKey.create_key(self.stranger, 'k', scopes=['read'])
        self.keys['stranger'] = {'HTTP_AUTHORIZATION': f'Bearer {plain}'}
        return self.stranger

    def test_unknown_format_400_with_supported(self):
        response = self.content(self.owner, format='nope')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'unsupported format')
        self.assertEqual(response.json()['supported'][:2], ['segments', 'text'])


class ContentFormatPolicyTest(ContentTestBase):
    def test_shared_srt_refused_when_notice_on(self):
        self.export_share()
        self.site.ai_disclosure_transcription_enabled = True
        self.site.ai_disclosure_transcription_text = 'AI'
        self.site.save()
        response = self.content(self.viewer, format='srt')
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(body['error'], 'format disabled')
        self.assertNotIn('srt', body['supported'])
        self.assertIn('vtt', body['supported'])
        self.assertEqual(body['supported'][:2], ['segments', 'text'])
        # the owner may still have it
        self.assertEqual(self.content(self.owner, format='srt').status_code, 200)

    def test_admin_disabled_format_refused(self):
        self.site.enabled_export_formats = ['txt', 'vtt']
        self.site.save()
        response = self.content(self.owner, format='srt')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'format disabled')
        self.assertEqual(self.content(self.owner, format='vtt').status_code, 200)

    def test_ai_act_switch_refuses_txt(self):
        self.site.ai_disclosure_metadata_formats_only = True
        self.site.save()
        for fmt in ('txt', 'srt'):
            response = self.content(self.owner, format=fmt)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()['error'], 'format disabled')
        self.assertEqual(self.content(self.owner, format='vtt').status_code, 200)
        self.assertEqual(self.content(self.owner).status_code, 200)

    def test_export_payload(self):
        data = self.content(self.owner, format='vtt').json()
        self.assertEqual(sorted(data), ['format', 'revision', 'transcript'])
        self.assertEqual(data['format'], 'vtt')
        self.assertTrue(data['transcript'].startswith('WEBVTT'))


@override_settings(OIDC_RP_CLIENT_ID='')
class ContentTxtTest(ContentTestBase):
    def test_txt_matches_ui_export(self):
        api_txt = self.client.get(f'{URL}/{self.t.pk}/content', {'format': 'txt'},
                                  secure=True, **self.keys['owner']).json()['transcript']
        self.client.force_login(self.owner)
        with translation.override('en'):
            url = reverse('core:export_transcription', args=[self.t.pk, 'txt'])
        web = self.client.get(url, secure=True)
        self.assertEqual(web.status_code, 200)
        self.assertEqual(api_txt.encode('utf-8'), web.content)


class ContentAuditDisclosureTest(ContentTestBase):
    def test_audit_has_no_content(self):
        self.content(self.owner, format='text', offset=3)
        event = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ).latest('timestamp')
        self.assertEqual(event.details['endpoint'], 'content')
        self.assertEqual(event.details['format'], 'text')
        self.assertEqual(event.details['offset'], 3)
        self.assertNotIn(SECRET, str(event.details))

    def test_shared_export_read_is_logged(self):
        self.export_share()
        self.content(self.viewer, format='vtt')
        self.assertTrue(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.SHARED_EXPORT).exists())
        event = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ).latest('timestamp')
        self.assertEqual(event.details['share_ids'], [str(self.viewer_share.pk)])

    def test_shared_segments_read_is_not_export(self):
        self.export_share()
        self.content(self.viewer)
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.SHARED_EXPORT).exists())

    def test_ai_disclosure_on_every_format_when_on(self):
        self.site.ai_disclosure_transcription_enabled = True
        self.site.ai_disclosure_transcription_text = 'AI transcript'
        self.site.save()
        for fmt in ('segments', 'text', 'txt', 'vtt'):
            data = self.content(self.owner, format=fmt).json()
            self.assertEqual(data['ai_disclosure']['transcript'], 'AI transcript', fmt)

    def test_ai_disclosure_absent_when_off(self):
        self.site.ai_disclosure_transcription_enabled = False
        self.site.ai_disclosure_summary_enabled = False
        self.site.save()
        for fmt in ('segments', 'text', 'txt', 'vtt'):
            self.assertNotIn('ai_disclosure', self.content(self.owner, format=fmt).json(), fmt)

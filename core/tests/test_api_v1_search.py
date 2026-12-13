import json
from unittest import skipUnless

from django.db import connection

from accounts.models import AuditEvent
from core.models import Tag, Transcription
from core.tests.sharing_base import SECRET, SUMMARY_SECRET
from core.tests.test_api_v1_read import ApiV1ReadTestCase

URL = '/api/v1/search'


class SearchTestBase(ApiV1ReadTestCase):
    def search(self, user, **body):
        return self.client.post(
            URL, json.dumps(body), content_type='application/json', **self.keys[user.username])

    def new(self, **fields):
        defaults = dict(owner=self.owner, status=Transcription.Status.COMPLETED, text='', segments=[])
        defaults.update(fields)
        if 'text' not in fields:
            # As in the app (core/revisions.py), text is the joined segment text.
            defaults['text'] = ' '.join(seg.get('text', '') for seg in defaults['segments'])
        return Transcription.objects.create(**defaults)


class SearchTest(SearchTestBase):
    def test_finds_word_in_segment_with_time_and_speaker(self):
        data = self.search(self.owner, q='confidential').json()
        self.assertEqual(data['total'], 1)
        item = data['items'][0]
        self.assertEqual(item['id'], str(self.t.pk))
        self.assertIn('revision', item)
        seg = [m for m in item['matches'] if m['field'] == 'segment'][0]
        self.assertEqual(seg['segment_index'], 0)
        self.assertEqual(seg['start'], 0.0)
        self.assertEqual(seg['end'], 1.0)
        self.assertEqual(seg['speaker'], 'SPEAKER_00')
        self.assertIn('confidential', seg['snippet'])
        self.assertEqual(item['match_count'], len(item['matches']))
        self.assertEqual(data['page'], 1)
        self.assertEqual(data['limit'], 10)
        self.assertIsNone(data['next_page'])

    def test_finds_renamed_speaker(self):
        self.t.rename_speaker('SPEAKER_01', 'Karel Novak')
        self.t.save()
        item = self.search(self.owner, q='novak').json()['items'][0]
        fields = [m['field'] for m in item['matches']]
        self.assertEqual(fields.count('speaker'), 1)
        self.assertIn({'field': 'speaker', 'speaker': 'Karel Novak'}, item['matches'])

    def test_finds_by_snapshot_filename_after_media_delete(self):
        t = self.new(title='', media_file=None, original_filename_snapshot='zebra-call.mp3')
        data = self.search(self.owner, q='zebra-call').json()
        self.assertEqual([i['id'] for i in data['items']], [str(t.pk)])
        self.assertEqual(data['items'][0]['matches'][0]['field'], 'title')

    def test_filename_found_with_custom_title(self):
        snap = self.new(title='Weekly sync', media_file=None, original_filename_snapshot='quokka-rec.mp3')
        data = self.search(self.owner, q='quokka-rec').json()
        self.assertEqual([i['id'] for i in data['items']], [str(snap.pk)])
        self.assertEqual(data['items'][0]['matches'][0]['field'], 'title')
        self.assertEqual(self.search(self.owner, q='owner.mp3').json()['items'][0]['id'], str(self.t.pk))
        self.t.title = 'Weekly sync'
        self.t.save()
        item = self.search(self.owner, q='owner.mp3').json()['items'][0]
        self.assertEqual(item['match_count'], 1)

    def test_text_only_hit(self):
        t = self.new(title='x1', text='the walrus appeared', segments=[])
        item = self.search(self.owner, q='walrus').json()['items'][0]
        self.assertEqual(item['id'], str(t.pk))
        self.assertEqual(item['match_count'], 1)
        self.assertEqual(item['matches'][0]['field'], 'text')
        self.assertIn('walrus', item['matches'][0]['snippet'])

    def test_phrase_spanning_segments(self):
        t = self.new(title='x2', text='alpha beta gamma delta', segments=[
            {'start': 0, 'end': 1, 'text': 'alpha beta', 'speaker': 'A'},
            {'start': 1, 'end': 2, 'text': 'gamma delta', 'speaker': 'A'}])
        item = self.search(self.owner, q='beta gamma').json()['items'][0]
        self.assertEqual(item['id'], str(t.pk))
        self.assertEqual(item['matches'][0]['field'], 'text')

    def test_status_ignored_in_body(self):
        self.assertEqual(self.search(self.owner, q='board', status='bogus').status_code, 200)

    def test_case_insensitive_ascii(self):
        self.assertEqual(self.search(self.owner, q='BOARD').json()['total'], 1)

    @skipUnless(connection.vendor == 'postgresql', 'SQLite LIKE folds ASCII only')
    def test_case_insensitive_czech_postgres(self):
        self.t.segments = [{'start': 0, 'end': 1, 'text': 'Slovo o představenstvo.', 'speaker': 'Řehoř'}]
        self.t.text = 'Slovo o představenstvo.'
        self.t.save()
        self.assertEqual(self.search(self.owner, q='PŘEDSTAVENSTVO').json()['total'], 1)
        # speaker values are prefiltered with a regex over the jsonb text
        self.assertEqual(self.search(self.owner, q='ŘEHOŘ').json()['total'], 1)

    def test_accent_sensitive(self):
        self.t.segments = [{'start': 0, 'end': 1, 'text': 'Slovo o představenstvo.', 'speaker': 'A'}]
        self.t.text = 'Slovo o představenstvo.'
        self.t.save()
        self.assertEqual(self.search(self.owner, q='predstavenstvo').json()['total'], 0)

    def test_no_export_share_invisible_in_total_and_ranking(self):
        self.assertEqual(self.search(self.viewer, q='confidential').json()['total'], 0)
        self.export_share()
        data = self.search(self.viewer, q='confidential').json()
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['items'][0]['access'], 'shared')

    def test_hidden_summary_not_matched(self):
        self.export_share(include_summary=False)
        data = self.search(self.viewer, q='confidential summary').json()
        self.assertEqual(data['total'], 0)
        self.assertNotIn(SUMMARY_SECRET, json.dumps(data))
        own = self.search(self.owner, q='confidential summary').json()
        self.assertEqual(own['total'], 1)
        self.assertEqual(own['items'][0]['matches'][0]['field'], 'summary')
        self.export_share(include_summary=True)
        self.assertEqual(self.search(self.viewer, q='confidential summary').json()['total'], 1)

    def test_tag_filter_owned_only(self):
        self.export_share()
        self.assertEqual(self.search(self.owner, q='confidential', tag='owner-tag').json()['total'], 1)
        Tag.objects.create(name='owner-tag', owner=self.viewer)
        self.assertEqual(self.search(self.viewer, q='confidential', tag='owner-tag').json()['total'], 0)

    def test_query_never_logged(self):
        query = 'quux-secret-query'
        self.t.segments = [{'start': 0, 'end': 1, 'text': f'has {query} inside', 'speaker': 'A'}]
        self.t.text = f'has {query} inside'
        self.t.save()
        with self.assertLogs(level='DEBUG') as logs:
            import logging
            logging.getLogger('probe').debug('probe')
            self.assertEqual(self.search(self.owner, q=query).json()['total'], 1)
        self.assertNotIn(query, '\n'.join(logs.output))
        event = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_SEARCH).latest('pk')
        self.assertNotIn(query, json.dumps(event.details))
        self.assertEqual(event.details['query_length'], len(query))
        self.assertEqual(event.details['results'], 1)
        self.assertIn('api_key_prefix', event.details)
        self.assertEqual(event.details['shared_transcription_ids'], [])

    def test_audit_lists_shared_ids(self):
        self.export_share()
        self.search(self.viewer, q='confidential')
        event = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_SEARCH).latest('pk')
        self.assertEqual(event.details['shared_transcription_ids'], [str(self.t.pk)])

    def test_get_method_405(self):
        response = self.client.get(URL, {'q': 'board'}, **self.keys['owner'])
        self.assertEqual(response.status_code, 405)

    def test_bad_requests(self):
        for body in ({}, {'q': 'a'}, {'q': 'x' * 201}, {'q': 5}, {'q': 'board', 'limit': 0},
                     {'q': 'board', 'limit': 51}, {'q': 'board', 'page': 10001},
                     {'q': 'board', 'scope': 'x'}, {'q': 'board', 'from': 'nope'},
                     {'q': 'board', 'from': 5}, {'q': 'board', 'tag': 5}, {'q': 'board', 'limit': 'a'}):
            self.assertEqual(self.search(self.owner, **body).status_code, 400, body)
        raw = self.client.post(URL, 'not json', content_type='application/json', **self.keys['owner'])
        self.assertEqual(raw.status_code, 400)
        arr = self.client.post(URL, '[1]', content_type='application/json', **self.keys['owner'])
        self.assertEqual(arr.status_code, 400)

    def test_pagination_deterministic(self):
        made = [self.new(title=f'zzfind {i}') for i in range(5)]
        seen = []
        page = 1
        while page:
            data = self.search(self.owner, q='zzfind', limit=2, page=page).json()
            self.assertEqual(data['total'], 5)
            seen += [i['id'] for i in data['items']]
            page = data['next_page']
        self.assertEqual(len(seen), 5)
        self.assertEqual(set(seen), {str(t.pk) for t in made})
        again = []
        for page in (1, 2, 3):
            again += [i['id'] for i in self.search(self.owner, q='zzfind', limit=2, page=page).json()['items']]
        self.assertEqual(seen, again)

    def test_ranking_by_match_count(self):
        many = self.new(title='many', segments=[
            {'start': i, 'end': i + 1, 'text': 'lorem needle', 'speaker': 'A'} for i in range(3)])
        one = self.new(title='one', segments=[{'start': 0, 'end': 1, 'text': 'needle', 'speaker': 'A'}])
        ids = [i['id'] for i in self.search(self.owner, q='needle').json()['items']]
        self.assertEqual(ids, [str(many.pk), str(one.pk)])
        self.assertEqual(len(self.search(self.owner, q='needle').json()['items'][0]['matches']), 3)

    def test_snippet_ellipsis_and_length(self):
        text = 'a' * 300 + ' needle ' + 'b' * 300
        self.t.segments = [{'start': 0, 'end': 1, 'text': text, 'speaker': 'A'}]
        self.t.text = text
        self.t.save()
        snip = self.search(self.owner, q='needle').json()['items'][0]['matches'][0]['snippet']
        self.assertTrue(snip.startswith('…') and snip.endswith('…'))
        self.assertIn('needle', snip)
        self.assertLessEqual(len(snip), 202)

    def test_ai_disclosure(self):
        self.site.ai_disclosure_transcription_enabled = True
        self.site.ai_disclosure_transcription_text = 'AI transcript'
        self.site.ai_disclosure_summary_enabled = True
        self.site.ai_disclosure_summary_text = 'AI summary'
        self.site.save()
        data = self.search(self.owner, q='transcript').json()
        self.assertEqual(data['ai_disclosure'], {'transcript': 'AI transcript'})
        data = self.search(self.owner, q='confidential summary').json()
        self.assertEqual(data['ai_disclosure'], {'transcript': 'AI transcript', 'summary': 'AI summary'})
        self.site.ai_disclosure_transcription_enabled = False
        self.site.ai_disclosure_summary_enabled = False
        self.site.save()
        self.assertNotIn('ai_disclosure', self.search(self.owner, q='transcript').json())


class SearchCandidateBoundsTest(SearchTestBase):
    def test_speaker_only_match_found(self):
        t = self.new(title='x9', text='nothing here', segments=[
            {'start': 0, 'end': 1, 'text': 'nothing here', 'speaker': 'Ludmila Ostra'}])
        data = self.search(self.owner, q='ludmila').json()
        self.assertEqual([i['id'] for i in data['items']], [str(t.pk)])
        self.assertIn({'field': 'speaker', 'speaker': 'Ludmila Ostra'}, data['items'][0]['matches'])

    def test_json_key_names_do_not_match(self):
        t = self.new(title='x10', text='plain words', segments=[
            {'start': 0, 'end': 1, 'text': 'plain words', 'speaker': 'A'}])
        from unittest import mock
        from core.api_v1 import search as search_module
        for q in ('speaker', 'start', 'end', 'text'):
            with self.subTest(q=q), mock.patch.object(
                    search_module, '_matches', wraps=search_module._matches) as spy:
                ids = [i['id'] for i in self.search(self.owner, q=q).json()['items']]
                self.assertNotIn(str(t.pk), ids)
                # not even loaded as a candidate
                self.assertNotIn(t.pk, [c.args[0].pk for c in spy.call_args_list])

    def test_numbers_in_segments_do_not_match(self):
        t = self.new(title='x11', text='plain words', segments=[
            {'start': 12345.5, 'end': 12346.5, 'text': 'plain words', 'speaker': 'A'}])
        from unittest import mock
        from core.api_v1 import search as search_module
        with mock.patch.object(search_module, '_matches', wraps=search_module._matches) as spy:
            ids = [i['id'] for i in self.search(self.owner, q='12345').json()['items']]
        self.assertNotIn(str(t.pk), ids)
        self.assertNotIn(t.pk, [c.args[0].pk for c in spy.call_args_list])

    def test_truncated_flag(self):
        from unittest import mock
        self.new(title='x12', text='okapi one')
        self.new(title='x13', text='okapi two')
        data = self.search(self.owner, q='okapi').json()
        self.assertIs(data['truncated'], False)
        self.assertEqual(data['total'], 2)
        with mock.patch('core.api_v1.search.SEARCH_CANDIDATE_CAP', 1):
            data = self.search(self.owner, q='okapi').json()
        self.assertIs(data['truncated'], True)
        self.assertEqual(data['total'], 1)

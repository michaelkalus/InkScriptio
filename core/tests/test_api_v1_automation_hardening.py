"""Hardening of the `automation` scope (fixes after the whole-branch review).

- A key row whose scope list holds `automation` next to another scope (written
  past validation) fails closed: it acts as an `automation` key only.
- The read window is compared with the database clock.
- A `read` key keeps the order of work of the base commit.
"""
import datetime
import uuid
from unittest import mock

from django.db import connection
from django.db.models import DateTimeField, Value
from django.db.models.functions import Now
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.models import ApiKey, AuditEvent
from core import access
from core.models import WebhookDelivery
from core.tests.sharing_base import SECRET
from core.tests.test_api_v1_automation_scope import NOT_FOUND, AutomationScopeTestCase
from core.tests.test_api_v1_read import URL

INSUFFICIENT_READ = {'error': 'insufficient scope', 'required': 'read'}
INSUFFICIENT_UPLOAD = {'error': 'insufficient scope', 'required': 'upload'}
NO_READ_TOOL = ('This API key lacks the "read" permission. '
                'Create a key with it in Settings, API keys.')


class MalformedScopeListTest(AutomationScopeTestCase):
    """Rows saved with ['automation', 'read'] / ['automation', 'upload'] past validation."""

    def forged_key(self, other):
        key, plain = ApiKey.create_key(self.owner, 'forged', scopes=['automation'])
        ApiKey.objects.filter(pk=key.pk).update(scopes=['automation', other])
        key.refresh_from_db()
        self.assertEqual(key.scopes, ['automation', other])
        return key, {'HTTP_AUTHORIZATION': f'Bearer {plain}'}

    def test_model_fails_closed(self):
        for other in ('read', 'upload'):
            key, _auth = self.forged_key(other)
            self.assertTrue(key.has_scope('automation'))
            self.assertFalse(key.has_scope(other))
            self.assertEqual(key.effective_scope((other,)), None)
            self.assertEqual(key.effective_scope(('read', 'automation')), 'automation')
            self.assertEqual(key.effective_scope(('upload', 'automation')), 'automation')

    def test_read_forged_key_gets_no_list_or_search(self):
        self.announce()
        _key, auth = self.forged_key('read')
        resp = self.client.get(URL, **auth)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), INSUFFICIENT_READ)
        resp = self.client.post('/api/v1/search', data='{"q": "confidential"}',
                                content_type='application/json', **auth)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), INSUFFICIENT_READ)

    def test_read_forged_key_reads_only_announced(self):
        _key, auth = self.forged_key('read')
        for path in (f'{URL}/{self.t.pk}', f'{URL}/{self.t.pk}/content'):
            resp = self.client.get(path, **auth)
            self.assertEqual(resp.status_code, 404, path)
            self.assertEqual(resp.json(), NOT_FOUND)
            self.assertNotIn(SECRET, resp.content.decode())
        self.announce()
        for path in (f'{URL}/{self.t.pk}', f'{URL}/{self.t.pk}/content'):
            self.assertEqual(self.client.get(path, **auth).status_code, 200, path)
        rows = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ)
        self.assertEqual({r.details['scope'] for r in rows}, {'automation'})

    def test_upload_forged_key_cannot_upload_or_poll(self):
        _key, auth = self.forged_key('upload')
        resp = self.client.post('/api/v1/recordings', **auth)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), INSUFFICIENT_UPLOAD)
        resp = self.client.get(f'/api/v1/jobs/{uuid.uuid4()}', **auth)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), INSUFFICIENT_UPLOAD)

    @override_settings(SITE_URL='https://inkscriptio.example')
    def test_read_forged_key_gets_no_mcp_read_tool(self):
        self.set_site(mcp_enabled=True)
        self.announce()
        _key, auth = self.forged_key('read')
        for name, args in (('whoami', {}),
                           ('get_transcription', {'id': str(self.t.pk)}),
                           ('read_transcript', {'id': str(self.t.pk)}),
                           ('list_transcriptions', {}),
                           ('search_transcriptions', {'q': 'confidential'})):
            message = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                       'params': {'name': name, 'arguments': args}}
            resp = self.client.post('/mcp', data=message, content_type='application/json',
                                    HTTP_MCP_PROTOCOL_VERSION='2025-11-25', **auth)
            self.assertEqual(resp.status_code, 200, name)
            result = resp.json()['result']
            self.assertNotIn(SECRET, str(result), name)
            if name == 'whoami':
                self.assertEqual(result['structuredContent']['read_blocked'], 'scope')
            else:
                self.assertTrue(result['isError'], name)
                self.assertEqual(result['content'][0]['text'], NO_READ_TOOL, name)


class ReadWindowDatabaseClockTest(AutomationScopeTestCase):
    """The window is compared with the database clock (`Now()`), strictly greater."""

    def test_exact_boundary_with_fixed_database_time(self):
        # The database clock cannot be frozen, so `Now` is replaced by a fixed
        # value of the same type: the boundary itself is closed (`>`, not `>=`).
        fixed = timezone.now().replace(microsecond=500000)
        delivery = self.announce()
        fixed_now = mock.patch.object(
            access, 'Now', lambda: Value(fixed, output_field=DateTimeField()))
        with fixed_now:
            for until, visible in ((fixed, False),
                                   (fixed - datetime.timedelta(microseconds=1), False),
                                   (fixed + datetime.timedelta(microseconds=1), True)):
                WebhookDelivery.objects.filter(pk=delivery.pk).update(readable_until=until)
                found = access.api_announced(self.owner).filter(pk=self.t.pk).exists()
                self.assertEqual(found, visible, until)

    def test_queryset_uses_database_now_with_gt(self):
        qs = access.api_announced(self.owner)
        compiler = qs.query.get_compiler(connection=connection)
        compiled, params = compiler.as_sql()
        now_sql, _now_params = compiler.compile(Now())
        self.assertIn(f'"readable_until" > ({now_sql})', compiled)
        self.assertNotIn('"readable_until" >=', compiled)
        # No time bound is taken in Python when the queryset is built.
        self.assertFalse(any(isinstance(p, datetime.datetime) for p in params))


class ReadKeyOrderOfWorkTest(AutomationScopeTestCase):
    """A secure-mode refusal of a `read` key does what the base commit did."""

    def tables(self, queries):
        names = []
        for query in queries:
            sql = query['sql']
            for table in ('core_sitesettings', 'accounts_apikey', 'core_userprofile'):
                if f'"{table}"' in sql:
                    names.append(table)
                    break
            else:
                names.append(sql.split()[0])
        return names

    def test_secure_mode_read_key_queries_as_on_base(self):
        profile = self.owner.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        with CaptureQueriesContext(connection) as ctx:
            resp = self.detail(self.owner)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'secure mode'})
        # Base 539dcee3: master switch, key lookup, last_used update, profile,
        # the site setting read by is_summarization_secure; no sign-in settings lookup.
        self.assertEqual(self.tables(ctx.captured_queries), [
            'core_sitesettings', 'accounts_apikey', 'accounts_apikey',
            'core_userprofile', 'core_sitesettings',
        ])

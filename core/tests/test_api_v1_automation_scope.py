"""API v1 with an `automation` key: only what a webhook announced is readable."""
import json
import uuid
from datetime import timedelta
from pathlib import Path

from django.utils import timezone

from accounts.models import ApiKey, AuditEvent
from core.api_v1 import urls as v1_urls
from core.automations import webhooks
from core.models import (
    Automation, AutomationRun, Transcription, WebhookDelivery, WebhookEndpoint,
)
from core.tests.sharing_base import SECRET, SUMMARY_SECRET
from core.tests.test_api_v1_read import URL, ApiV1ReadTestCase

SPEC_FILE = Path(v1_urls.__file__).with_name('openapi.json')
NOT_FOUND = {'error': 'not found'}
DISABLED = {'error': 'automation disabled'}


class AutomationScopeTestCase(ApiV1ReadTestCase):
    def setUp(self):
        super().setUp()
        self.site.automations_enabled = True
        self.site.automation_external_channels = ['webhook']
        self.site.automation_webhook_allowed_hosts = ['hooks.example.com']
        self.site.save()
        self.auto_keys = {}
        for user in (self.owner, self.viewer, self.stranger):
            user.last_login = timezone.now()
            user.save(update_fields=['last_login'])
            _key, plain = ApiKey.create_key(user, 'scenario', scopes=['automation'])
            self.auto_keys[user.username] = {'HTTP_AUTHORIZATION': f'Bearer {plain}'}

    def announce(self, transcription=None, owner=None, days=7, **extra):
        return WebhookDelivery.objects.create(
            owner=owner or self.owner, transcription=transcription or self.t,
            readable_until=timezone.now() + timedelta(days=days), **extra)

    def auto_get(self, path, user=None, **params):
        return self.client.get(path, params, **self.auto_keys[(user or self.owner).username])

    def auto_detail(self, pk=None, user=None):
        return self.auto_get(f'{URL}/{pk or self.t.pk}', user)

    def auto_content(self, pk=None, user=None, **params):
        return self.auto_get(f'{URL}/{pk or self.t.pk}/content', user, **params)

    def assert_hidden(self, pk=None, user=None):
        for resp in (self.auto_detail(pk, user), self.auto_content(pk, user)):
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.json(), NOT_FOUND)
            self.assertNotIn(SECRET, resp.content.decode())

    def set_site(self, **fields):
        for name, value in fields.items():
            setattr(self.site, name, value)
        self.site.save()


class AnnouncedReadTest(AutomationScopeTestCase):
    def test_reads_announced_detail_and_content(self):
        self.announce()
        resp = self.auto_detail()
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['id'], str(self.t.pk))
        self.assertEqual(data['access'], 'owner')
        # Spec 5.7: the detail shows the current record including the latest usable summary.
        self.assertEqual(data['summary']['text'], SUMMARY_SECRET)
        resp = self.auto_content()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['segments'][0]['text'], SECRET)
        resp = self.auto_content(format='text')
        self.assertEqual(resp.json()['text'], SECRET)

    def test_unannounced_is_404(self):
        self.assert_hidden()
        # Exactly like an id that does not exist, and like a malformed id.
        self.assert_hidden(pk=uuid.uuid4())
        self.assert_hidden(pk='not-a-uuid')

    def test_expired_grant_is_404(self):
        # The window is compared with the database clock when the request runs.
        # SQLite's 'now' has millisecond precision, so one second before it is
        # clearly over and one minute after it is clearly open; the exact
        # boundary (`>`, not `>=`) is pinned in test_api_v1_automation_hardening.
        self.announce(days=-1)
        self.assert_hidden()
        WebhookDelivery.objects.update(readable_until=timezone.now() - timedelta(seconds=1))
        self.assert_hidden()
        WebhookDelivery.objects.update(readable_until=timezone.now() + timedelta(seconds=60))
        self.assertEqual(self.auto_detail().status_code, 200)
        self.assertEqual(self.auto_content().status_code, 200)

    def test_other_users_delivery_does_not_grant(self):
        # A row of another user for the owner's transcription grants the owner nothing.
        self.announce(owner=self.stranger)
        self.assert_hidden()
        self.assert_hidden(user=self.stranger)

    def test_shared_transcription_not_readable(self):
        self.export_share(include_summary=True)
        self.announce(owner=self.viewer)
        self.assert_hidden(user=self.viewer)
        # The same share with a read key still reads (behaviour of read unchanged).
        self.assertEqual(self.detail(self.viewer).status_code, 200)

    def test_ephemeral_not_readable(self):
        self.t.is_ephemeral = True
        self.t.save(update_fields=['is_ephemeral'])
        self.announce()
        self.assert_hidden()

    def test_deleted_transcription_is_404(self):
        self.announce()
        pk = self.t.pk
        self.t.delete()
        self.assert_hidden(pk=pk)

    def test_pending_failed_unknown_rows_all_grant(self):
        delivery = self.announce()
        for status in WebhookDelivery.Status.values:
            delivery.status = status
            delivery.save(update_fields=['status'])
            self.assertEqual(self.auto_detail().status_code, 200, status)
            self.assertEqual(self.auto_content().status_code, 200, status)

    def test_one_live_row_is_enough(self):
        self.announce(days=-3)
        self.announce()
        self.assertEqual(self.auto_detail().status_code, 200)

    def test_endpoint_or_automation_deleted_keeps_grant(self):
        endpoint, _secret = WebhookEndpoint.create_for(
            self.owner, 'Make', 'https://hooks.example.com/abc')
        automation = Automation.objects.create(
            owner=self.owner, name='a', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        run = AutomationRun.objects.create(automation=automation, transcription=self.t)
        self.announce(endpoint=endpoint, run=run)
        endpoint.delete()
        automation.delete()
        self.assertEqual(self.auto_detail().status_code, 200)
        self.assertEqual(self.auto_content().status_code, 200)

    def test_row_for_transferred_transcription_grants_nobody(self):
        # Row of user A; the transcription later belongs to user B.
        self.announce(owner=self.owner)
        Transcription.objects.filter(pk=self.t.pk).update(owner=self.stranger)
        self.assert_hidden(user=self.owner)
        self.assert_hidden(user=self.stranger)

    def test_deactivated_owner_key_stops(self):
        self.announce()
        self.owner.is_active = False
        self.owner.save(update_fields=['is_active'])
        self.assertEqual(self.auto_detail().status_code, 401)

    def test_paging_and_revision_do_not_bypass(self):
        for params in ({'revision': self.t.revision}, {'revision': 999},
                       {'format': 'txt'}, {'offset': 1, 'limit': 1}):
            resp = self.auto_content(**params)
            self.assertEqual(resp.status_code, 404, params)
            self.assertEqual(resp.json(), NOT_FOUND)
        self.announce()
        resp = self.auto_content(revision=999)
        self.assertEqual(resp.status_code, 409)


class AutomationGateTest(AutomationScopeTestCase):
    def test_list_and_search_are_403_insufficient_scope(self):
        self.announce()
        resp = self.auto_get(URL)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'insufficient scope', 'required': 'read'})
        resp = self.client.post('/api/v1/search', data='{"q": "confidential"}',
                                content_type='application/json',
                                **self.auto_keys['owner'])
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'insufficient scope', 'required': 'read'})

    def test_recordings_and_jobs_are_403_insufficient_scope(self):
        self.announce()
        resp = self.client.post('/api/v1/recordings', **self.auto_keys['owner'])
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'insufficient scope', 'required': 'upload'})
        resp = self.auto_get(f'/api/v1/jobs/{self.t.pk}')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'insufficient scope', 'required': 'upload'})

    def test_secure_mode_403(self):
        self.announce()
        profile = self.owner.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        for resp in (self.auto_detail(), self.auto_content()):
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(resp.json(), {'error': 'secure mode'})

    def test_stale_sign_in_403(self):
        self.announce()
        self.owner.last_login = timezone.now() - timedelta(days=31)
        self.owner.save(update_fields=['last_login'])
        for resp in (self.auto_detail(), self.auto_content()):
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(resp.json(), {'error': 'sign in again'})

    def test_lockdown(self):
        self.announce()
        switches = (
            {'automations_enabled': False},
            {'automation_external_channels': ['email']},
            {'automation_webhook_allowed_hosts': []},
        )
        for switch in switches:
            self.set_site(automations_enabled=True, automation_external_channels=['webhook'],
                          automation_webhook_allowed_hosts=['hooks.example.com'])
            self.assertEqual(self.auto_detail().status_code, 200, switch)
            self.set_site(**switch)
            for resp in (self.auto_detail(), self.auto_content(),
                         self.auto_detail(pk=uuid.uuid4())):
                self.assertEqual(resp.status_code, 403, switch)
                self.assertEqual(resp.json(), DISABLED, switch)

    def test_lockdown_leaves_me_and_openapi(self):
        # Deliberate: while locked down the scenario can still ask who it is and
        # read the description; every transcription read is refused.
        self.announce()
        self.set_site(automations_enabled=False)
        for path in (f'{URL}/{self.t.pk}', f'{URL}/{self.t.pk}/content'):
            resp = self.auto_get(path)
            self.assertEqual(resp.status_code, 403, path)
            self.assertEqual(resp.json(), DISABLED, path)
        resp = self.auto_get('/api/v1/me')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['key']['scopes'], ['automation'])
        # `me` has no field for the lock-down; the two flags keep their meaning.
        self.assertFalse(data['read_blocked_by_secure_mode'])
        self.assertFalse(data['read_blocked_by_sign_in_age'])
        self.assertNotIn(SECRET, resp.content.decode())
        resp = self.auto_get('/api/v1/openapi.json')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('paths', resp.json())

    def test_lockdown_list_and_search_still_insufficient_scope(self):
        # The scope is checked before the lock-down.
        self.announce()
        self.set_site(automations_enabled=False)
        resp = self.auto_get(URL)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'insufficient scope', 'required': 'read'})
        resp = self.client.post('/api/v1/search', data='{"q": "confidential"}',
                                content_type='application/json',
                                **self.auto_keys['owner'])
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'insufficient scope', 'required': 'read'})

    def test_lockdown_before_secure_mode_and_sign_in_age(self):
        # As the code has it: lock-down -> secure mode -> sign-in age.
        self.announce()
        profile = self.owner.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        self.owner.last_login = timezone.now() - timedelta(days=31)
        self.owner.save(update_fields=['last_login'])
        self.set_site(automations_enabled=False)
        self.assertEqual(self.auto_detail().json(), DISABLED)
        self.set_site(automations_enabled=True)
        self.assertEqual(self.auto_detail().json(), {'error': 'secure mode'})
        profile.secure_mode_summarization_user = False
        profile.save()
        self.assertEqual(self.auto_detail().json(), {'error': 'sign in again'})

    def test_lockdown_does_not_touch_read_keys(self):
        self.set_site(automations_enabled=False, automation_external_channels=[],
                      automation_webhook_allowed_hosts=[])
        self.assertEqual(self.detail(self.owner).status_code, 200)

    def test_api_disabled_is_403_for_automation_keys(self):
        self.announce()
        self.set_site(api_enabled=False)
        resp = self.auto_detail()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'api disabled'})

    def test_read_key_behaviour_unchanged(self):
        resp = self.detail(self.owner)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['summary']['text'], SUMMARY_SECRET)
        # Read keys need no announcement.
        self.assertFalse(WebhookDelivery.objects.exists())
        _key, plain = ApiKey.create_key(self.owner, 'w', scopes=['upload'])
        resp = self.client.get(f'{URL}/{self.t.pk}', HTTP_AUTHORIZATION=f'Bearer {plain}')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json(), {'error': 'insufficient scope', 'required': 'read'})
        # Stale web sign-in: exact body, on detail, content and list.
        self.owner.last_login = timezone.now() - timedelta(days=31)
        self.owner.save(update_fields=['last_login'])
        for path in (f'{URL}/{self.t.pk}', f'{URL}/{self.t.pk}/content', URL):
            resp = self.get(self.owner, path)
            self.assertEqual(resp.status_code, 403, path)
            self.assertEqual(resp.json(), {'error': 'sign in again'}, path)
        # Secure mode wins over the stale sign-in (checked first), exact body.
        profile = self.owner.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        for path in (f'{URL}/{self.t.pk}', f'{URL}/{self.t.pk}/content', URL):
            resp = self.get(self.owner, path)
            self.assertEqual(resp.status_code, 403, path)
            self.assertEqual(resp.json(), {'error': 'secure mode'}, path)
        # Neither depends on the automation switches.
        self.set_site(automations_enabled=False)
        self.assertEqual(self.detail(self.owner).json(), {'error': 'secure mode'})

    def test_audit_row_carries_scope(self):
        self.announce()
        self.auto_detail()
        self.auto_content()
        rows = AuditEvent.objects.filter(event_type=AuditEvent.EventType.API_READ)
        self.assertEqual(sorted(r.details['endpoint'] for r in rows), ['content', 'detail'])
        for row in rows:
            self.assertEqual(row.details['scope'], 'automation')
            self.assertNotIn(SECRET, json.dumps(row.details))
            self.assertNotIn(SUMMARY_SECRET, json.dumps(row.details))
        rows.delete()
        self.detail(self.owner)
        row = AuditEvent.objects.get(event_type=AuditEvent.EventType.API_READ)
        self.assertEqual(row.details['scope'], 'read')

    def test_me_works_and_reports_blocked_flags(self):
        resp = self.auto_get('/api/v1/me')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['key']['scopes'], ['automation'])
        self.assertFalse(data['read_blocked_by_secure_mode'])
        self.assertFalse(data['read_blocked_by_sign_in_age'])
        self.assertNotIn('@', resp.content.decode())
        profile = self.owner.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        self.owner.last_login = timezone.now() - timedelta(days=31)
        self.owner.save(update_fields=['last_login'])
        data = self.auto_get('/api/v1/me').json()
        self.assertTrue(data['read_blocked_by_secure_mode'])
        self.assertTrue(data['read_blocked_by_sign_in_age'])


class AutomationOpenApiTest(AutomationScopeTestCase):
    def spec(self):
        return json.loads(SPEC_FILE.read_text())

    def test_openapi_lists_scope_and_errors(self):
        spec = self.spec()
        self.assertIn('`automation`',
                      spec['components']['securitySchemes']['bearerAuth']['description'])
        self.assertIn('`automation disabled`', spec['components']['responses']['Forbidden']['description'])
        expected = {
            ('/api/v1/me', 'get'): [],
            ('/api/v1/openapi.json', 'get'): [],
            ('/api/v1/transcriptions', 'get'): ['read'],
            ('/api/v1/search', 'post'): ['read'],
            ('/api/v1/transcriptions/{pk}', 'get'): ['read', 'automation'],
            ('/api/v1/transcriptions/{pk}/content', 'get'): ['read', 'automation'],
            ('/api/v1/recordings', 'post'): ['upload'],
            ('/api/v1/jobs/{job_id}', 'get'): ['upload'],
        }
        seen = {}
        for path, operations in spec['paths'].items():
            for method, operation in operations.items():
                seen[(path, method)] = operation['x-scopes']
        self.assertEqual(seen, expected)
        me_scopes = spec['paths']['/api/v1/me']['get']['responses']['200']['content'][
            'application/json']['schema']['properties']['key']['properties']['scopes']
        self.assertEqual(me_scopes['items']['enum'], list(ApiKey.SCOPES))

    def test_openapi_has_webhook_signal_schema(self):
        schema = self.spec()['components']['schemas']['WebhookSignal']
        delivery = self.announce()
        signal = webhooks.build_signal(delivery, uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), False)
        self.assertEqual(set(schema['properties']), set(signal))
        self.assertEqual(set(schema['required']), set(signal))
        self.assertEqual(set(schema['properties']['transcription']['properties']),
                         set(signal['transcription']))
        self.assertEqual(set(schema['properties']['summary']['properties']),
                         set(signal['summary']))
        self.assertFalse(schema['additionalProperties'])

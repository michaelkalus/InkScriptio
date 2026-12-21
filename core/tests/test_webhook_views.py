"""Settings -> Automations -> Webhook endpoints, and the webhook step in the editor."""
import json
import logging
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override as translation_override

from accounts.models import AuditEvent
from auditlog.models import LogEntry
from core.automations import engine
from core.automations.webhooks import PostResult
from core.tests.ratelimit_clock import frozen_ratelimit_clock
from core.models import (
    Automation, AutomationStep, SiteSettings, Transcription, WebhookDelivery, WebhookEndpoint,
)

HOST = 'hook.example.com'
PATH = '/scenario/abc123'
QUERY = '?sig=QUERYSECRET'
URL = f'https://{HOST}{PATH}{QUERY}'
POST = 'core.automations.webhooks.post'
OK = PostResult(200, '200', False)


@contextmanager
def captured_logs():
    """Every record of every logger at any level, whatever its handlers and propagate.

    The project config sets propagate=False on 'core' and 'django.request', so a
    handler on the root logger would see nothing; Logger.handle is patched instead.
    """
    records = []

    def handle(logger_self, record):
        records.append(record)

    with patch.object(logging.Logger, 'isEnabledFor', lambda self, level: True), \
            patch.object(logging.Logger, 'handle', handle):
        yield records


def rendered(records):
    """Message, args and exception text of the records, as one string."""
    out = []
    for record in records:
        out.append(record.getMessage())
        out.append(repr(record.args))
        if record.exc_info:
            out.append(logging.Formatter().formatException(record.exc_info))
        if record.exc_text:
            out.append(record.exc_text)
    return '\n'.join(out)


class WebhookViewBase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('owner', 'owner@example.com', 'pw')
        self.other = User.objects.create_user('other', 'other@example.com', 'pw')
        self.site = SiteSettings.get()
        self.site.automations_enabled = True
        self.site.automation_external_channels = ['webhook']
        self.site.automation_webhook_allowed_hosts = [HOST]
        self.site.save()
        self.client.login(username='owner', password='pw')
        self.url = reverse('core:webhook_endpoints')

    def endpoint(self, owner=None, name='Make', url=URL):
        endpoint, _secret = WebhookEndpoint.create_for(owner or self.user, name, url)
        return endpoint

    def ping_url(self, endpoint):
        return reverse('core:webhook_endpoint_test', args=[endpoint.pk])

    def delete_url(self, endpoint):
        return reverse('core:webhook_endpoint_delete', args=[endpoint.pk])

    def webhook_automation(self, endpoint, enabled=True, name='Hook'):
        automation = Automation.objects.create(
            owner=endpoint.owner, name=name, enabled=enabled,
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        AutomationStep.objects.create(automation=automation, order=0,
                                      action_type='send_webhook', webhook_endpoint=endpoint)
        return automation


class CreateTest(WebhookViewBase):
    def test_create_shows_secret_once_in_the_response_not_in_session(self):
        resp = self.client.post(self.url, {'name': 'Make', 'url': URL})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('no-store', resp['Cache-Control'])
        endpoint = WebhookEndpoint.objects.get()
        self.assertEqual(endpoint.owner, self.user)
        self.assertEqual(endpoint.host, HOST)
        self.assertEqual(endpoint.get_url(), URL)
        secret = endpoint.get_secret()
        self.assertContains(resp, secret)
        self.assertContains(resp, 'shown only once')
        self.assertNotIn(secret, json.dumps(dict(self.client.session)))
        # The full URL is not shown back, not even on the create response.
        self.assertNotContains(resp, PATH)
        self.assertNotContains(resp, 'QUERYSECRET')
        reload = self.client.get(self.url)
        self.assertNotContains(reload, secret)
        self.assertNotContains(reload, PATH)
        # No message carries it into a later page either.
        self.assertNotContains(self.client.get(reverse('core:automation_list')), secret)

    def test_create_audited_with_host_only(self):
        self.client.post(self.url, {'name': 'Make', 'url': URL})
        endpoint = WebhookEndpoint.objects.get()
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_CREATED)
        self.assertEqual(event.details, {'endpoint_id': str(endpoint.id), 'name': 'Make',
                                         'destination': HOST})
        dump = json.dumps([e.details for e in AuditEvent.objects.all()])
        dump += json.dumps([e.changes for e in LogEntry.objects.all()], default=str)
        self.assertNotIn(PATH, dump)
        self.assertNotIn('QUERYSECRET', dump)
        self.assertNotIn(endpoint.get_secret(), dump)

    def test_list_shows_host_never_path(self):
        self.endpoint(name='Make scenario')
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Make scenario')
        self.assertContains(resp, HOST)
        self.assertNotContains(resp, PATH)
        self.assertNotContains(resp, 'QUERYSECRET')

    def test_create_rejects_url_outside_the_list_with_translated_reason(self):
        bad = 'https://evil.example.org/collect?token=LEAKME'
        resp = self.client.post(self.url, {'name': 'Evil', 'url': bad})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This host is not on the list your administrator allows.')
        self.assertNotContains(resp, 'LEAKME')
        self.assertNotContains(resp, 'evil.example.org')
        self.assertFalse(WebhookEndpoint.objects.exists())
        self.user.profile.language = 'cs'
        self.user.profile.save()
        with translation_override('cs'):
            resp = self.client.post(reverse('core:webhook_endpoints'), {'name': 'Evil', 'url': bad},
                                    HTTP_ACCEPT_LANGUAGE='cs')
        self.assertContains(resp, 'Tento hostitel')
        self.assertNotContains(resp, 'LEAKME')

    def test_each_url_error_code_has_a_fixed_message(self):
        cases = {
            'http://hook.example.com/x': 'The address must start with https://.',
            'https://user:pw@hook.example.com/x': 'The address must not contain a user name or password.',
            'https://hook.example.com:8443/x': 'The address must not name a port other than 443.',
            'https://hook.example.com/x#frag': 'The address must not contain a fragment (a part after #).',
            'https://10.0.0.1/x': 'The address has no valid host name.',
            'https://hook.example.com/' + 'a' * 2001: 'The address is too long (at most 2000 characters).',
            '': 'Enter the webhook address.',
        }
        for url, message in cases.items():
            with self.subTest(url=url[:40]):
                resp = self.client.post(self.url, {'name': 'N', 'url': url})
                self.assertContains(resp, message)
                if url:
                    self.assertNotContains(resp, url)
        self.assertFalse(WebhookEndpoint.objects.exists())

    def test_name_required_and_at_most_100_characters(self):
        resp = self.client.post(self.url, {'name': '  ', 'url': URL})
        self.assertContains(resp, 'Please enter a name.')
        resp = self.client.post(self.url, {'name': 'x' * 101, 'url': URL})
        self.assertContains(resp, 'The name can have at most 100 characters.')
        self.assertFalse(WebhookEndpoint.objects.exists())

    def test_settings_rechecked_inside_the_owner_lock(self):
        from core import automation_views
        real_lock = automation_views._lock_owner_automations

        def lock_then_settings_change(changes):
            def lock(user):
                # Another request changed the settings while this one waited for the lock.
                SiteSettings.objects.filter(pk=1).update(**changes)
                return real_lock(user)
            return lock

        cases = [
            ({'automation_webhook_allowed_hosts': ['other.example.com']},
             'This host is not on the list your administrator allows.'),
            ({'automation_external_channels': []},
             'Webhooks of automation results are not enabled'),
            ({'automations_enabled': False}, 'Automations are disabled by your administrator'),
        ]
        for changes, message in cases:
            with self.subTest(changes=list(changes)):
                SiteSettings.objects.filter(pk=1).update(
                    automations_enabled=True, automation_external_channels=['webhook'],
                    automation_webhook_allowed_hosts=[HOST])
                with patch('core.webhook_views._lock_owner_automations',
                           side_effect=lock_then_settings_change(changes)) as lock:
                    resp = self.client.post(self.url, {'name': 'Make', 'url': URL})
                lock.assert_called_once()
                self.assertContains(resp, message, status_code=resp.status_code)
                self.assertNotContains(resp, 'shown only once', status_code=resp.status_code)
                self.assertFalse(WebhookEndpoint.objects.exists())
                self.assertFalse(AuditEvent.objects.filter(
                    event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_CREATED).exists())

    def test_name_that_is_or_carries_a_url_refused(self):
        message = 'The name must not be a web address or contain one.'
        schemeless = 'hook.example.com/scenario/abc123?sig=QUERYSECRET'
        cases = [(URL, URL), (f'  {URL}  ', URL), ('My hook https://x.example.org/p', URL),
                 ('ftp://a', URL),
                 # Equal to the submitted address after stripping, even without a scheme.
                 (f' {schemeless} ', f'{schemeless}  ')]
        for name, url in cases:
            with self.subTest(name=name[:30]):
                resp = self.client.post(self.url, {'name': name, 'url': url})
                self.assertContains(resp, message)
                self.assertNotContains(resp, 'QUERYSECRET')
                self.assertFalse(WebhookEndpoint.objects.exists())
        # An ordinary name with a host-like word stays allowed.
        resp = self.client.post(self.url, {'name': 'Make (hook.example.com)', 'url': URL})
        self.assertContains(resp, 'shown only once')
        self.user.profile.language = 'cs'
        self.user.profile.save()
        WebhookEndpoint.objects.all().delete()
        with translation_override('cs'):
            resp = self.client.post(reverse('core:webhook_endpoints'), {'name': URL, 'url': URL},
                                    HTTP_ACCEPT_LANGUAGE='cs')
        self.assertContains(resp, 'webovou adresou')
        self.assertFalse(WebhookEndpoint.objects.exists())

    def test_limit_of_ten(self):
        for index in range(WebhookEndpoint.MAX_PER_USER):
            self.endpoint(name=f'E{index}')
        resp = self.client.post(self.url, {'name': 'Eleventh', 'url': URL})
        self.assertContains(resp, 'You can have at most 10 webhook endpoints.')
        self.assertEqual(WebhookEndpoint.objects.filter(owner=self.user).count(), 10)
        # Another user's endpoints do not count.
        self.client.login(username='other', password='pw')
        self.client.post(self.url, {'name': 'Theirs', 'url': URL})
        self.assertEqual(WebhookEndpoint.objects.filter(owner=self.other).count(), 1)

    def test_secret_and_url_absent_from_logs_on_create_and_ping(self):
        with captured_logs() as records:
            self.client.post(self.url, {'name': 'Make', 'url': URL})               # success
            endpoint = WebhookEndpoint.objects.get()
            self.client.post(self.url, {'name': 'Bad',                             # refused
                                        'url': 'https://other.example.org' + PATH + QUERY})
            with patch(POST, return_value=OK):                                     # delivered
                self.client.post(self.ping_url(endpoint))
            with patch(POST, return_value=PostResult(503, '503', True)):           # failing
                self.client.post(self.ping_url(endpoint))
            with patch(POST, side_effect=RuntimeError(f'boom {URL}')):             # raises
                self.client.post(self.ping_url(endpoint))
        messages = [record.getMessage() for record in records]
        # The expected lines were captured (the capture works) ...
        self.assertTrue(any(m.startswith(f'Webhook endpoint {endpoint.id} created') for m in messages),
                        messages)
        self.assertTrue(any(f'host {HOST}' in m for m in messages))
        tests = [m for m in messages if m.startswith(f'Webhook test for endpoint {endpoint.id}')]
        self.assertEqual(len([m for m in tests if m.endswith('-> 200')]), 1, tests)
        self.assertEqual(len([m for m in tests if m.endswith('-> 503')]), 1, tests)
        self.assertEqual(len([m for m in tests if 'raised (RuntimeError)' in m]), 1, tests)
        # ... and none of them carries the path, the query or the secret.
        text = rendered(records)
        self.assertNotIn(PATH, text)
        self.assertNotIn('QUERYSECRET', text)
        self.assertNotIn(endpoint.get_secret(), text)
        self.assertNotIn('boom', text)

    def test_page_says_unavailable_when_webhooks_disabled(self):
        for change, text in (
                ({'automation_external_channels': []}, 'Webhooks of automation results are not enabled'),
                ({'automation_webhook_allowed_hosts': []}, 'No webhook hosts are allowed'),
                ({'automations_enabled': False}, 'Automations are disabled')):
            with self.subTest(change=change):
                SiteSettings.objects.filter(pk=1).update(
                    automations_enabled=True, automation_external_channels=['webhook'],
                    automation_webhook_allowed_hosts=[HOST])
                SiteSettings.objects.filter(pk=1).update(**change)
                resp = self.client.get(self.url)
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, text)
                self.assertNotContains(resp, 'name="url"')
                resp = self.client.post(self.url, {'name': 'Make', 'url': URL})
                self.assertEqual(resp.status_code, 403)
                self.assertFalse(WebhookEndpoint.objects.exists())

    def test_list_renders_when_secret_key_changed(self):
        self.endpoint(name='Old one')
        with override_settings(SECRET_KEY='a-rotated-secret-key'):
            self.client.force_login(self.user)   # the session hash changes with the key
            resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Old one')
        self.assertContains(resp, HOST)

    def test_placeholder_secret_key_refuses_create(self):
        with override_settings(SECRET_KEY='django-insecure-xyz'):
            self.client.force_login(self.user)
            resp = self.client.post(self.url, {'name': 'Make', 'url': URL})
        self.assertContains(resp, 'The server cannot store webhook endpoints')
        self.assertFalse(WebhookEndpoint.objects.exists())

    def test_login_required_and_get_only_lists(self):
        self.client.logout()
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp['Location'])

    def test_nav_link_under_automations(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.context['settings_section'], 'webhooks')
        keys = [item['key'] for group in resp.context['settings_nav'] for item in group['items']]
        self.assertEqual(keys[keys.index('automations') + 1], 'webhooks')
        SiteSettings.objects.filter(pk=1).update(automation_external_channels=[])
        resp = self.client.get(reverse('core:automation_list'))
        keys = [item['key'] for group in resp.context['settings_nav'] for item in group['items']]
        self.assertNotIn('webhooks', keys)
        self.endpoint()
        resp = self.client.get(reverse('core:automation_list'))
        keys = [item['key'] for group in resp.context['settings_nav'] for item in group['items']]
        self.assertIn('webhooks', keys)


class PingTest(WebhookViewBase):
    def test_ping_sends_ping_body_and_creates_no_delivery(self):
        endpoint = self.endpoint()
        with patch(POST, return_value=OK) as post:
            resp = self.client.post(self.ping_url(endpoint))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('no-store', resp['Cache-Control'])
        self.assertContains(resp, 'Test signal delivered (HTTP 200).')
        self.assertEqual(post.call_count, 1)
        target, body, headers, allow_private = post.call_args.args
        self.assertEqual(target.host, HOST)
        self.assertEqual(target.request_target, PATH + QUERY)
        self.assertFalse(allow_private)
        payload = json.loads(body)
        self.assertEqual(set(payload), {'event', 'delivery_id', 'sent_at'})
        self.assertEqual(payload['event'], 'ping')
        self.assertEqual(headers['X-Inkscriptio-Event'], 'ping')
        self.assertEqual(headers['X-Inkscriptio-Delivery'], payload['delivery_id'])
        self.assertTrue(headers['X-Inkscriptio-Signature'].startswith('t='))
        self.assertFalse(WebhookDelivery.objects.exists())
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_TESTED)
        self.assertEqual(event.details, {'endpoint_id': str(endpoint.id), 'destination': HOST,
                                         'success': True, 'status': '200'})

    def test_ping_passes_allow_private_switch(self):
        SiteSettings.objects.filter(pk=1).update(automation_webhook_allow_private=True)
        endpoint = self.endpoint()
        with patch(POST, return_value=OK) as post:
            self.client.post(self.ping_url(endpoint))
        self.assertTrue(post.call_args.args[3])

    def test_ping_reports_fixed_outcomes(self):
        endpoint = self.endpoint()
        for result, text in (
                (PostResult(404, '404', False), 'Test signal not delivered: the receiver answered HTTP 404.'),
                (PostResult(None, 'timeout', True), 'Test signal not delivered: the receiver did not answer in time.'),
                (PostResult(None, 'private_address', False),
                 'Test signal not delivered: the host resolves to an internal address.')):
            with self.subTest(code=result.code):
                cache.clear()
                with patch(POST, return_value=result):
                    resp = self.client.post(self.ping_url(endpoint))
                self.assertContains(resp, text)

    def test_ping_result_without_a_write_reported_the_same(self):
        endpoint = self.endpoint()
        with patch(POST, return_value=PostResult(None, 'dns', True, False)):
            resp = self.client.post(self.ping_url(endpoint))
        self.assertContains(resp, 'Test signal not delivered: the host name could not be resolved.')
        self.assertFalse(WebhookDelivery.objects.exists())
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_TESTED)
        self.assertEqual((event.details['success'], event.details['status']), (False, 'dns'))

    def test_ping_refused_when_stale_sign_in_or_channel_off(self):
        endpoint = self.endpoint()
        SiteSettings.objects.filter(pk=1).update(api_read_sign_in_max_age_days=30)
        User.objects.filter(pk=self.user.pk).update(last_login=timezone.now() - timedelta(days=60))
        with patch(POST) as post:
            resp = self.client.post(self.ping_url(endpoint))
        post.assert_not_called()
        self.assertContains(resp, 'sign in to the web application')
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_TESTED)
        self.assertEqual(event.details['status'], 'refused')
        self.assertFalse(event.details['success'])
        User.objects.filter(pk=self.user.pk).update(last_login=timezone.now())
        for change, text in (
                ({'automation_external_channels': []}, 'Webhooks of automation results are not enabled'),
                ({'automation_webhook_allowed_hosts': ['other.example.com']},
                 'The webhook address is not allowed.'),
                ({'automations_enabled': False}, 'Automations are disabled')):
            with self.subTest(change=change):
                cache.clear()
                SiteSettings.objects.filter(pk=1).update(
                    automations_enabled=True, automation_external_channels=['webhook'],
                    automation_webhook_allowed_hosts=[HOST])
                SiteSettings.objects.filter(pk=1).update(**change)
                with patch(POST) as post:
                    resp = self.client.post(self.ping_url(endpoint))
                post.assert_not_called()
                self.assertContains(resp, text)

    def test_ping_after_secret_key_rotation_gives_fixed_reason(self):
        endpoint = self.endpoint()
        with override_settings(SECRET_KEY='a-rotated-secret-key'):
            self.client.force_login(self.user)
            with patch(POST) as post:
                resp = self.client.post(self.ping_url(endpoint))
        post.assert_not_called()
        self.assertContains(resp, 'The endpoint must be created again.')

    @frozen_ratelimit_clock()
    def test_ping_rate_limited(self):
        endpoint = self.endpoint()
        with patch(POST, return_value=OK) as post:
            codes = [self.client.post(self.ping_url(endpoint)).status_code for _ in range(6)]
        self.assertEqual(codes[:5], [200] * 5)
        self.assertIn(codes[5], (403, 429))
        self.assertEqual(post.call_count, 5)

    def test_ping_is_post_only(self):
        endpoint = self.endpoint()
        with patch(POST) as post:
            resp = self.client.get(self.ping_url(endpoint))
        self.assertEqual(resp.status_code, 405)
        post.assert_not_called()


class DeleteTest(WebhookViewBase):
    def test_delete_disables_automations_using_it_and_blocks_enable(self):
        endpoint = self.endpoint()
        using = self.webhook_automation(endpoint)
        other_endpoint = self.endpoint(name='Other')
        unaffected = self.webhook_automation(other_endpoint, name='Unaffected')
        resp = self.client.post(self.delete_url(endpoint))
        self.assertRedirects(resp, self.url, fetch_redirect_response=False)
        self.assertFalse(WebhookEndpoint.objects.filter(pk=endpoint.pk).exists())
        using.refresh_from_db()
        unaffected.refresh_from_db()
        self.assertFalse(using.enabled)
        self.assertTrue(unaffected.enabled)
        self.assertIn('webhook endpoint was deleted', using.get_invalid_reason())
        self.client.post(reverse('core:automation_toggle', args=[using.pk]))
        using.refresh_from_db()
        self.assertFalse(using.enabled)
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_DELETED)
        self.assertEqual(event.details, {'endpoint_id': str(endpoint.id), 'name': 'Make',
                                         'destination': HOST, 'disabled_automations': 1})
        page = self.client.get(self.url)
        self.assertContains(page, '1 automation using it was disabled')

    def test_delete_keeps_delivery_rows_without_endpoint(self):
        endpoint = self.endpoint()
        t = Transcription.objects.create(owner=self.user, status=Transcription.Status.COMPLETED)
        delivery = WebhookDelivery.objects.create(
            owner=self.user, transcription=t, endpoint=endpoint,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        self.client.post(self.delete_url(endpoint))
        delivery.refresh_from_db()
        self.assertIsNone(delivery.endpoint_id)

    def test_delete_is_post_only(self):
        endpoint = self.endpoint()
        self.assertEqual(self.client.get(self.delete_url(endpoint)).status_code, 405)
        self.assertTrue(WebhookEndpoint.objects.filter(pk=endpoint.pk).exists())

    def test_other_users_endpoint_is_404(self):
        theirs = self.endpoint(owner=self.other)
        with patch(POST) as post:
            self.assertEqual(self.client.post(self.ping_url(theirs)).status_code, 404)
        post.assert_not_called()
        self.assertEqual(self.client.post(self.delete_url(theirs)).status_code, 404)
        self.assertTrue(WebhookEndpoint.objects.filter(pk=theirs.pk).exists())
        self.assertNotContains(self.client.get(self.url), theirs.name + '</')


class ToggleRaceTest(WebhookViewBase):
    def test_endpoint_deleted_before_the_locked_toggle_leaves_it_disabled(self):
        from core import automation_views
        endpoint = self.endpoint()
        automation = self.webhook_automation(endpoint, enabled=False)
        real_lock = automation_views._lock_owner_automations

        def lock_after_concurrent_delete(user):
            # The endpoint is deleted between the first read and the locked block.
            WebhookEndpoint.objects.filter(pk=endpoint.pk).delete()
            return real_lock(user)

        with patch('core.automation_views._lock_owner_automations',
                   side_effect=lock_after_concurrent_delete) as lock:
            resp = self.client.post(reverse('core:automation_toggle', args=[automation.pk]),
                                    follow=True)
        lock.assert_called_once()
        automation.refresh_from_db()
        self.assertFalse(automation.enabled)
        self.assertContains(resp, 'cannot be enabled')
        self.assertContains(resp, 'Step 1: the webhook endpoint was deleted.')
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.AUTOMATION_UPDATED).exists())

    def test_toggle_with_intact_endpoint_enables_and_disables(self):
        automation = self.webhook_automation(self.endpoint(), enabled=False)
        toggle = reverse('core:automation_toggle', args=[automation.pk])
        self.client.post(toggle)
        automation.refresh_from_db()
        self.assertTrue(automation.enabled)
        self.client.post(toggle)
        automation.refresh_from_db()
        self.assertFalse(automation.enabled)


class ListStatusTest(WebhookViewBase):
    def test_latest_delivery_status_shown_and_ping_not_counted(self):
        endpoint = self.endpoint()
        page = self.client.get(self.url)
        self.assertContains(page, 'No signal sent yet')
        with patch(POST, return_value=OK):
            self.client.post(self.ping_url(endpoint))
        page = self.client.get(self.url)
        self.assertContains(page, 'No signal sent yet')
        t = Transcription.objects.create(owner=self.user, status=Transcription.Status.COMPLETED)
        old = WebhookDelivery.objects.create(
            owner=self.user, transcription=t, endpoint=endpoint, status='delivered',
            last_status='200', tries=1,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        WebhookDelivery.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=1))
        WebhookDelivery.objects.create(
            owner=self.user, transcription=t, endpoint=endpoint, status='failed',
            last_status='503', tries=3,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        page = self.client.get(self.url)
        self.assertNotContains(page, 'No signal sent yet')
        rows = page.context['endpoint_rows']
        self.assertEqual(rows[0]['latest_status'], 'failed')
        self.assertContains(page, 'Failed')
        self.assertContains(page, '503')


class EditorTest(WebhookViewBase):
    def post_data(self, endpoint, **overrides):
        data = {
            'name': 'Signal Make',
            'trigger_type': 'transcription_completed',
            'tags': '', 'tag_mode': 'any',
            'enabled': 'on',
            'steps-0-action_type': 'send_webhook',
            'steps-0-webhook_endpoint': str(endpoint.pk),
        }
        data.update(overrides)
        return data

    def test_editor_saves_and_reloads_webhook_step(self):
        endpoint = self.endpoint()
        resp = self.client.post(reverse('core:automation_create'), self.post_data(endpoint))
        self.assertEqual(resp.status_code, 302)
        automation = Automation.objects.get(name='Signal Make')
        self.assertTrue(automation.enabled)
        step = automation.steps.get()
        self.assertEqual(step.action_type, 'send_webhook')
        self.assertEqual(step.webhook_endpoint, endpoint)
        page = self.client.get(reverse('core:automation_edit', args=[automation.pk]))
        self.assertEqual(page.context['editor_data']['steps'][0]['webhook_endpoint'],
                         str(endpoint.pk))
        self.assertContains(page, 'Make')
        self.assertContains(page, HOST)
        self.assertNotContains(page, PATH)
        t = Transcription.objects.create(owner=self.user, status=Transcription.Status.COMPLETED)
        run = engine.start_run(automation, t)
        self.assertEqual(run.steps_snapshot[0]['webhook_endpoint_id'], str(endpoint.pk))
        listing = self.client.get(reverse('core:automation_list'))
        self.assertContains(listing, f'Webhook ({HOST})')

    def test_editor_rejects_foreign_endpoint(self):
        self.endpoint()   # the step is available: the owner has an endpoint of their own
        theirs = self.endpoint(owner=self.other)
        resp = self.client.post(reverse('core:automation_create'), self.post_data(theirs))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Choose a webhook endpoint.')
        self.assertFalse(Automation.objects.filter(name='Signal Make').exists())

    def test_editor_offers_own_endpoints_only(self):
        mine = self.endpoint(name='Mine')
        theirs = self.endpoint(owner=self.other, name='Theirs')
        page = self.client.get(reverse('core:automation_create'))
        self.assertContains(page, str(mine.pk))
        self.assertNotContains(page, str(theirs.pk))
        self.assertFalse(page.context['editor_data']['webhook_locked'])

    def test_webhook_option_locked_without_endpoint(self):
        page = self.client.get(reverse('core:automation_create'))
        self.assertTrue(page.context['editor_data']['webhook_locked'])
        self.assertContains(page, 'You have no webhook endpoint')

    def test_secure_mode_note_shown_in_editor(self):
        self.endpoint()
        page = self.client.get(reverse('core:automation_create'))
        self.assertNotContains(page, 'In secure mode the content cannot be fetched')
        profile = self.user.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        page = self.client.get(reverse('core:automation_create'))
        self.assertContains(page, 'In secure mode the content cannot be fetched')

    def test_run_history_names_a_delivered_webhook(self):
        endpoint = self.endpoint()
        automation = self.webhook_automation(endpoint)
        t = Transcription.objects.create(owner=self.user, status=Transcription.Status.COMPLETED)
        run = engine.start_run(automation, t)
        with patch(POST, return_value=OK):
            engine.advance(run.id)
        page = self.client.get(reverse('core:automation_edit', args=[automation.pk]))
        self.assertContains(page, 'Webhook signal delivered')


@override_settings(DEBUG=False)
class ErrorReportTest(WebhookViewBase):
    """An unexpected 500 must not carry the URL or the secret into the admin e-mail."""

    @staticmethod
    def raised(call):
        """Run call, return the exception with its traceback (assertRaises drops it)."""
        try:
            call()
        except RuntimeError as exc:
            return exc
        raise AssertionError('RuntimeError not raised')

    def report(self, request, exc):
        """(full text report incl. POST, {function: {var: rendered value}} of the frames)."""
        from django.views.debug import ExceptionReporter
        reporter = ExceptionReporter(request, type(exc), exc, exc.__traceback__)
        frames = {}
        for frame in reporter.get_traceback_frames():
            values = dict(reporter.filter.get_traceback_frame_variables(request, frame['tb'].tb_frame))
            frames.setdefault(frame['function'], {}).update(
                {key: repr(value) for key, value in values.items()})
        return reporter.get_traceback_text() + repr(frames), frames

    def request(self, path, data=None):
        from django.contrib.sessions.backends.db import SessionStore
        from django.test import RequestFactory
        request = RequestFactory().post(path, data or {})
        request.user = User.objects.get(pk=self.user.pk)   # with the last_login of the sign-in
        request.session = SessionStore()
        request.csp_nonce = 'n'
        return request

    def assert_clean(self, text, secret=None):
        self.assertIn('Traceback', text)
        self.assertNotIn(PATH, text)
        self.assertNotIn('QUERYSECRET', text)
        if secret:
            self.assertNotIn(secret, text)

    def test_create_500_masks_posted_url_and_locals(self):
        from core import webhook_views
        request = self.request(self.url, {'name': 'Make', 'url': URL})
        with patch('core.automations.secretbox.encrypt', side_effect=[
                'token-url', RuntimeError('boom')]):
            exc = self.raised(lambda: webhook_views.webhook_endpoints(request))
        text, frames = self.report(request, exc)
        self.assert_clean(text)
        self.assertIn("url = '********************'", text)          # the posted field, masked
        self.assertEqual(frames['_create']['url'], repr('********************'))
        self.assertEqual(frames['create_for']['url'], repr('********************'))
        self.assertEqual(frames['create_for']['secret'], repr('********************'))
        self.assertEqual(frames['create_for']['target'], repr('********************'))

    def test_test_signal_500_masks_decrypted_url_and_secret(self):
        from core import webhook_views
        endpoint = self.endpoint()
        secret = endpoint.get_secret()
        request = self.request(self.ping_url(endpoint))
        with patch('core.automations.webhooks.build_ping', side_effect=RuntimeError('boom')):
            exc = self.raised(lambda: webhook_views.webhook_endpoint_test(request, pk=endpoint.pk))
        text, frames = self.report(request, exc)
        self.assert_clean(text, secret)
        for name in ('url', 'secret', 'target'):
            self.assertEqual(frames['_ping'][name], repr('********************'))

    def test_failed_secret_response_leaks_nothing_and_leaves_no_endpoint(self):
        from core import webhook_views
        request = self.request(self.url, {'name': 'Make', 'url': URL})
        seen = {}
        real_render = webhook_views.render

        def failing_render(req, template, context=None, *args, **kwargs):
            if context and context.get('new_secret'):
                seen['secret'] = context['new_secret']
                # Render for real so the template engine frames hold the context...
                real_render(req, template, context, *args, **kwargs)
                raise RuntimeError('render failed ' + context['new_secret'])   # ...then fail
            return real_render(req, template, context, *args, **kwargs)

        with patch('core.webhook_views.render', side_effect=failing_render):
            exc = self.raised(lambda: webhook_views.webhook_endpoints(request))
        secret = seen['secret']
        self.assertIsNone(exc.__cause__)
        self.assertTrue(exc.__suppress_context__)
        text, frames = self.report(request, exc)
        self.assert_clean(text, secret)
        from django.views.debug import ExceptionReporter
        html = ExceptionReporter(request, type(exc), exc, exc.__traceback__).get_traceback_html()
        self.assertNotIn(secret, html)
        self.assertNotIn(PATH, html)
        self.assertNotIn('QUERYSECRET', html)
        self.assertEqual(str(exc), 'The page with the new webhook secret could not be rendered.')
        # No template engine frame and no _render frame in the report.
        self.assertNotIn('_render', frames)
        self.assertFalse([name for name in frames if name in ('render', 'render_to_string')])
        # The endpoint whose secret was never shown is gone, audited with ids only.
        self.assertFalse(WebhookEndpoint.objects.exists())
        created = AuditEvent.objects.get(event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_CREATED)
        deleted = AuditEvent.objects.get(event_type=AuditEvent.EventType.WEBHOOK_ENDPOINT_DELETED)
        self.assertEqual(deleted.details, {'endpoint_id': created.details['endpoint_id'],
                                           'reason': 'secret_not_shown'})
        dump = json.dumps([e.details for e in AuditEvent.objects.all()])
        self.assertNotIn(secret, dump)
        self.assertNotIn(PATH, dump)

    def test_render_frames_mask_the_secret(self):
        from core import webhook_views
        request = self.request(self.url, {'name': 'Make', 'url': URL})
        with patch('core.webhook_views.settings_context', side_effect=RuntimeError('boom')):
            exc = self.raised(lambda: webhook_views._render(
                request, SiteSettings.get(), new_secret='ONE-TIME-SECRET-VALUE'))
        text, frames = self.report(request, exc)
        self.assertNotIn('ONE-TIME-SECRET-VALUE', text)
        for name in ('extra', 'context'):
            self.assertEqual(frames['_render'][name], repr('********************'))

    def test_filter_masks_create_post_parameter(self):
        from django.views.debug import SafeExceptionReporterFilter
        from core import webhook_views
        request = self.request(self.url, {'name': 'Make', 'url': URL})
        with patch('core.webhook_views._create', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                webhook_views.webhook_endpoints(request)
        params = SafeExceptionReporterFilter().get_post_parameters(request)
        self.assertEqual(params['name'], 'Make')
        self.assertNotEqual(params['url'], URL)
        self.assertNotIn('QUERYSECRET', params['url'])

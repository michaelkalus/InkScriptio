"""Automation step "Call webhook": at-most-once execution, guarded retries, expiry."""
import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import call, patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import AuditEvent
from core.automations import actions, engine
from core.automations.actions import REGISTRY, SIGN_IN_REASON, SendWebhookAction
from core.automations.validation import validate_automation
from core.automations.webhooks import PostResult
from core.models import (
    AIToolResult, Automation, AutomationRun, AutomationStep, SiteSettings, SummaryTemplate,
    Transcription, WebhookDelivery, WebhookEndpoint,
)

HOST = 'hook.example.com'
PATH = '/scenario/abc123'
QUERY = '?sig=QUERYSECRET'
URL = f'https://{HOST}{PATH}{QUERY}'
MAIL = dict(EMAIL_HOST='smtp.test',
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')

POST = 'core.automations.webhooks.post'
SLEEP = 'core.automations.actions.time.sleep'

OK = PostResult(200, '200', False)
UNAVAILABLE = PostResult(503, '503', True)
NOT_FOUND = PostResult(404, '404', False)


class WebhookBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('hooker', 'hooker@example.com', 'pw')
        self.user.last_login = timezone.now()
        self.user.save(update_fields=['last_login'])
        self.site = SiteSettings.get()
        self.site.automations_enabled = True
        self.site.automation_external_channels = ['webhook']
        self.site.automation_webhook_allowed_hosts = [HOST]
        self.site.save()
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='Secret transcript.')
        self.endpoint, self.secret = WebhookEndpoint.create_for(self.user, 'Make', URL)
        self.template = SummaryTemplate.objects.create(name='tpl', prompt='x', is_global=True)

    # -- builders ------------------------------------------------------------

    def make_automation(self, steps=('send_webhook',), endpoint='default'):
        automation = Automation.objects.create(
            owner=self.user, name='Hook auto', enabled=True,
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        for order, kind in enumerate(steps, start=1):
            kwargs = {}
            if kind == 'send_webhook':
                kwargs['webhook_endpoint'] = self.endpoint if endpoint == 'default' else endpoint
            if kind == 'create_summary':
                kwargs['summary_template'] = self.template
            AutomationStep.objects.create(
                automation=automation, order=order, action_type=kind, **kwargs)
        return automation

    def start(self, automation=None):
        run = engine.start_run(automation or self.make_automation(), self.t)
        self.assertIsNotNone(run)
        return run

    def refresh(self, run):
        return AutomationRun.objects.get(pk=run.pk)

    def entry(self, run, order=1):
        return engine._find_entry(self.refresh(run).step_results, order)

    def events(self, phase=None):
        items = list(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND))
        if phase:
            items = [e for e in items if e.details.get('phase') == phase]
        return items

    def advance(self, run, results=(OK,), side_effect=None):
        """Drive the run through the engine with webhooks.post and time.sleep patched."""
        with patch(POST) as post, patch(SLEEP) as sleep:
            if side_effect is not None:
                post.side_effect = side_effect
            else:
                post.side_effect = list(results)
            engine.advance(run.id)
        return post, sleep

    @staticmethod
    def sent(post, index=0):
        target, body, headers, allow_private = post.call_args_list[index].args
        return target, body, headers, allow_private


class DeliveryTest(WebhookBase):
    def test_registered(self):
        action = REGISTRY['send_webhook']
        self.assertIsInstance(action, SendWebhookAction)
        self.assertEqual(action.key, 'send_webhook')
        self.assertEqual(str(action.label), 'Call webhook')
        self.assertEqual(action.external_channel, 'webhook')
        self.assertEqual(actions.MAX_TRIES, 3)
        self.assertEqual(actions.RETRY_WAITS, (2, 10))

    def test_snapshot_carries_endpoint_id_only(self):
        run = self.start()
        step = run.steps_snapshot[0]
        self.assertEqual(step['webhook_endpoint_id'], str(self.endpoint.id))
        summary_run = self.start(self.make_automation(('create_summary',)))
        self.assertIsNone(summary_run.steps_snapshot[0]['webhook_endpoint_id'])

    def test_delivered_on_2xx(self):
        run = self.start()
        post, sleep = self.advance(run)
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.COMPLETED)
        delivery = WebhookDelivery.objects.get()
        self.assertEqual(delivery.status, WebhookDelivery.Status.DELIVERED)
        self.assertEqual(delivery.tries, 1)
        self.assertEqual(delivery.last_status, '200')
        self.assertEqual(delivery.owner, self.user)
        self.assertEqual(delivery.transcription, self.t)
        self.assertEqual(delivery.endpoint, self.endpoint)
        self.assertEqual(delivery.run_id, run.id)
        entry = self.entry(run)
        self.assertEqual(entry['status'], 'done')
        self.assertEqual(entry['output_ref']['delivery_id'], str(delivery.id))
        self.assertIsNone(entry['output_ref']['ai_tool_result_id'])
        self.assertEqual(entry['attempt_id'], str(delivery.id))
        target, body, headers, allow_private = self.sent(post)
        self.assertEqual(target.host, HOST)
        self.assertEqual(target.request_target, PATH + QUERY)
        self.assertFalse(allow_private)
        self.assertAlmostEqual(delivery.readable_until - delivery.created_at,
                               WebhookDelivery.READ_WINDOW, delta=timedelta(seconds=5))

    def test_allow_private_switch_passed_to_transport(self):
        self.site.automation_webhook_allow_private = True
        self.site.save()
        post, _sleep = self.advance(self.start())
        self.assertTrue(self.sent(post)[3])

    def test_announces_preceding_summary_id_else_null(self):
        # Without a summary step: null.
        post, _sleep = self.advance(self.start())
        body = json.loads(self.sent(post)[1])
        self.assertIsNone(body['summary'])
        self.assertEqual(body['transcription']['id'], str(self.t.id))
        self.assertFalse(body['transcript_incomplete'])

        # With a finished summary before the step: its id.
        automation = self.make_automation(('create_summary', 'send_webhook'))
        run = self.start(automation)
        result = AIToolResult.objects.create(
            transcription=self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama',
            result={'status': 'completed', 'text': 'Summary text.'}, automation_run=run)
        AutomationRun.objects.filter(pk=run.pk).update(current_step=1, step_results=[{
            'order': 1, 'action_type': 'create_summary', 'status': 'done',
            'output_ref': {'ai_tool_result_id': str(result.id)}}])
        post, _sleep = self.advance(run)
        body = json.loads(self.sent(post)[1])
        self.assertEqual(body['summary'], {'id': str(result.id)})
        self.assertEqual(self.entry(run, 2)['output_ref']['ai_tool_result_id'], str(result.id))
        self.assertNotIn(b'Summary text', self.sent(post)[1])

    def test_headers(self):
        post, _sleep = self.advance(self.start())
        _target, body, headers, _private = self.sent(post)
        parsed = json.loads(body)
        self.assertEqual(headers['Content-Type'], 'application/json')
        self.assertEqual(headers['User-Agent'], 'Inkscriptio-Webhook')
        self.assertEqual(headers['X-Inkscriptio-Event'], 'transcription.ready')
        self.assertEqual(headers['X-Inkscriptio-Delivery'], parsed['delivery_id'])
        self.assertEqual(parsed['delivery_id'], str(WebhookDelivery.objects.get().id))
        sig = dict(part.split('=', 1) for part in headers['X-Inkscriptio-Signature'].split(','))
        expected = hmac.new(self.secret.encode(), f"{sig['t']}.".encode() + body,
                            hashlib.sha256).hexdigest()
        self.assertTrue(hmac.compare_digest(sig['v1'], expected))
        self.assertLess(abs(int(sig['t']) - timezone.now().timestamp()), 60)

    def test_retries_then_fails(self):
        run = self.start()
        post, sleep = self.advance(run, results=(UNAVAILABLE, UNAVAILABLE, UNAVAILABLE))
        self.assertEqual(post.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(2), call(10)])
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'], 'The webhook could not be delivered.')
        delivery = WebhookDelivery.objects.get()
        self.assertEqual(delivery.status, WebhookDelivery.Status.FAILED)
        self.assertEqual(delivery.tries, 3)
        self.assertEqual(delivery.last_status, '503')
        ids = {self.sent(post, i)[2]['X-Inkscriptio-Delivery'] for i in range(3)}
        bodies = {json.loads(self.sent(post, i)[1])['delivery_id'] for i in range(3)}
        self.assertEqual(ids, {str(delivery.id)})
        self.assertEqual(bodies, {str(delivery.id)})

    def test_retry_then_delivered(self):
        run = self.start()
        post, sleep = self.advance(run, results=(PostResult(None, 'timeout', True), OK))
        self.assertEqual(post.call_count, 2)
        self.assertEqual(sleep.call_args_list, [call(2)])
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.tries, delivery.last_status),
                         (WebhookDelivery.Status.DELIVERED, 2, '200'))
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.COMPLETED)

    def test_404_is_final_after_one_try(self):
        run = self.start()
        post, sleep = self.advance(run, results=(NOT_FOUND,))
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.tries, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, 1, '404'))
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.FAILED)

    def test_final_transport_code_is_not_retried(self):
        post, sleep = self.advance(self.start(), results=(PostResult(None, 'tls', False),))
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()
        self.assertEqual(WebhookDelivery.objects.get().last_status, 'tls')

    def test_secure_mode_owner_may_send(self):
        self.user.profile.secure_mode_summarization_user = True
        self.user.profile.save()
        run = self.start()
        post, _sleep = self.advance(run)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.COMPLETED)


class AuditTest(WebhookBase):
    def test_audit_attempt_before_post_and_outcome_after(self):
        seen = {}

        def fake_post(target, body, headers, allow_private):
            seen['attempt'] = len(self.events('attempt'))
            seen['outcome'] = len(self.events('outcome'))
            seen['delivery'] = WebhookDelivery.objects.filter(
                status=WebhookDelivery.Status.PENDING).count()
            return OK

        run = self.start()
        self.advance(run, side_effect=fake_post)
        self.assertEqual(seen, {'attempt': 1, 'outcome': 0, 'delivery': 1})
        delivery = WebhookDelivery.objects.get()
        attempt = self.events('attempt')[0].details
        outcome = self.events('outcome')[0].details
        self.assertEqual(attempt['channel'], 'webhook')
        self.assertEqual(attempt['destination'], HOST)
        self.assertEqual(attempt['content_type'], 'signal')
        self.assertEqual(attempt['attempt_id'], str(delivery.id))
        self.assertEqual(attempt['delivery_id'], str(delivery.id))
        self.assertEqual(attempt['transcription_id'], str(self.t.id))
        self.assertEqual(attempt['run_id'], str(run.id))
        self.assertEqual(attempt['endpoint_id'], str(self.endpoint.id))
        self.assertEqual(outcome['success'], True)
        self.assertEqual(outcome['status'], '200')
        self.assertEqual(outcome['tries'], 1)
        self.assertEqual(outcome['destination'], HOST)
        dumped = json.dumps([attempt, outcome])
        for secret in (PATH, 'sig=', 'QUERYSECRET', self.secret):
            self.assertNotIn(secret, dumped)

    def test_outcome_audit_failure_keeps_done(self):
        original = AuditEvent.log

        def flaky(event_type, **kwargs):
            if (kwargs.get('details') or {}).get('phase') == 'outcome':
                raise RuntimeError('db down')
            return original(event_type, **kwargs)

        run = self.start()
        with patch.object(AuditEvent, 'log', side_effect=flaky):
            post, _sleep = self.advance(run)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.COMPLETED)
        self.assertEqual(WebhookDelivery.objects.get().status, WebhookDelivery.Status.DELIVERED)

    def test_attempt_record_failure_sends_nothing_and_leaves_no_delivery(self):
        original = AuditEvent.log

        def flaky(event_type, **kwargs):
            if (kwargs.get('details') or {}).get('phase') == 'attempt':
                raise RuntimeError('db down')
            return original(event_type, **kwargs)

        run = self.start()
        with patch.object(AuditEvent, 'log', side_effect=flaky):
            post, _sleep = self.advance(run)
        post.assert_not_called()
        self.assertEqual(WebhookDelivery.objects.count(), 0)
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        entry = self.entry(run)
        self.assertNotIn('attempt_id', entry)
        self.assertEqual(entry['error'],
                         'The delivery could not be recorded, the webhook was not sent.')

    def test_step_results_and_snapshot_hold_no_url(self):
        run = self.start()
        with self.assertLogs('core', level='INFO') as logs:
            self.advance(run, results=(UNAVAILABLE, OK))
        run = self.refresh(run)
        dumped = json.dumps([run.steps_snapshot, run.step_results,
                             WebhookDelivery.objects.get().last_status]) + '\n'.join(logs.output)
        for secret in (PATH, 'sig=', 'QUERYSECRET', self.secret):
            self.assertNotIn(secret, dumped)
        self.assertIn(str(self.endpoint.id), json.dumps(run.steps_snapshot))


class RefusalTest(WebhookBase):
    def test_repeat_refused_when_attempt_stored(self):
        run = self.start()
        self.assertTrue(engine.record_step_data(str(run.id), 1, attempt_id='prev-attempt'))
        post, _sleep = self.advance(run)
        post.assert_not_called()
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'],
                         'Delivery state unknown, the webhook was not sent again.')
        self.assertEqual(WebhookDelivery.objects.count(), 0)
        self.assertEqual(self.events('attempt'), [])

    @override_settings(**MAIL)
    def test_refused_when_stale_sign_in_and_notice_sent(self):
        self.site.email_notifications_enabled = True
        self.site.api_read_sign_in_max_age_days = 30
        self.site.save()
        self.user.last_login = timezone.now() - timedelta(days=60)
        self.user.save(update_fields=['last_login'])
        run = self.start()
        post, _sleep = self.advance(run)
        post.assert_not_called()
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'], str(SIGN_IN_REASON))
        self.assertEqual(WebhookDelivery.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['hooker@example.com'])

    def test_unavailable_when_channel_off_or_list_empty(self):
        for change, expected in (
                ({'automation_external_channels': []},
                 'Webhooks of automation results are not enabled'),
                ({'automation_webhook_allowed_hosts': []}, 'No webhook hosts are allowed')):
            with self.subTest(change=change):
                WebhookDelivery.objects.all().delete()
                AutomationRun.objects.all().delete()
                SiteSettings.objects.filter(pk=1).update(
                    automation_external_channels=['webhook'],
                    automation_webhook_allowed_hosts=[HOST])
                run = self.start()
                SiteSettings.objects.filter(pk=1).update(**change)
                post, _sleep = self.advance(run)
                post.assert_not_called()
                run = self.refresh(run)
                self.assertEqual(run.status, AutomationRun.Status.FAILED)
                self.assertEqual(self.entry(run)['error'], expected)
                self.assertEqual(WebhookDelivery.objects.count(), 0)
        action = SendWebhookAction()
        site = SiteSettings.get()
        self.assertTrue(action.availability(self.user, site))
        site.automation_webhook_allowed_hosts = [HOST]
        site.automation_external_channels = ['webhook']
        self.assertEqual(action.availability(self.user, site), '')
        other = User.objects.create_user('noendpoint', 'n@example.com', 'pw')
        self.assertTrue(action.availability(other, site))

    def test_host_no_longer_allowed_at_send_time(self):
        run = self.start()
        SiteSettings.objects.filter(pk=1).update(
            automation_webhook_allowed_hosts=['other.example.com'])
        post, _sleep = self.advance(run)
        post.assert_not_called()
        self.assertEqual(self.entry(run)['error'], 'The webhook address is not allowed.')

    def test_foreign_endpoint_id_in_snapshot_refused(self):
        stranger = User.objects.create_user('stranger', 's@example.com', 'pw')
        foreign, _secret = WebhookEndpoint.create_for(stranger, 'Theirs', URL)
        run = self.start()
        snapshot = run.steps_snapshot
        snapshot[0]['webhook_endpoint_id'] = str(foreign.id)
        AutomationRun.objects.filter(pk=run.pk).update(steps_snapshot=snapshot)
        post, _sleep = self.advance(run)
        post.assert_not_called()
        self.assertEqual(self.entry(run)['error'], 'The webhook endpoint no longer exists.')
        self.assertEqual(WebhookDelivery.objects.count(), 0)

    def test_secret_unavailable_gives_fixed_reason(self):
        run = self.start()
        with override_settings(SECRET_KEY='a-rotated-secret-key'):
            post, _sleep = self.advance(run)
        post.assert_not_called()
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'], 'The endpoint must be created again.')
        self.assertEqual(WebhookDelivery.objects.count(), 0)

    def test_webhook_step_without_endpoint_reports_its_own_reason(self):
        automation = self.make_automation(endpoint=None)
        reason = automation.get_invalid_reason()
        self.assertIn('webhook endpoint', reason)
        self.assertNotIn('unknown step type', reason)
        self.assertIsNone(engine.start_run(automation, self.t))

    def test_owner_deleted_endpoint_after_run_started(self):
        run = self.start()
        self.endpoint.delete()
        self.assertFalse(Automation.objects.get(pk=run.automation_id).enabled)
        post, _sleep = self.advance(run)
        post.assert_not_called()
        self.assertEqual(self.entry(run)['error'], 'The automation is disabled')
        self.assertEqual(WebhookDelivery.objects.count(), 0)


class RecheckTest(WebhookBase):
    def run_with_change(self, change):
        calls = []

        def fake_post(target, body, headers, allow_private):
            calls.append(1)
            if len(calls) == 1:
                change()
            return UNAVAILABLE

        run = self.start()
        post, sleep = self.advance(run, side_effect=fake_post)
        return run, post, sleep

    def assert_stopped(self, run, post, sleep, reason):
        self.assertEqual(post.call_count, 1)
        self.assertEqual(sleep.call_args_list, [call(2)])
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'], reason)
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.tries, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, 1, '503'))

    def test_recheck_before_each_try(self):
        run, post, sleep = self.run_with_change(lambda: SiteSettings.objects.filter(pk=1).update(
            automation_webhook_allowed_hosts=['other.example.com']))
        self.assert_stopped(run, post, sleep, 'The webhook address is not allowed.')

    def test_channel_switched_off_between_tries_stops(self):
        run, post, sleep = self.run_with_change(lambda: SiteSettings.objects.filter(pk=1).update(
            automation_external_channels=[]))
        self.assert_stopped(run, post, sleep,
                            'Webhooks of automation results are not enabled')

    def test_endpoint_deleted_between_tries_stops(self):
        run, post, sleep = self.run_with_change(lambda: WebhookEndpoint.objects.all().delete())
        self.assertEqual(post.call_count, 1)
        # Deleting the endpoint disables the automation, which the engine re-check sees first.
        self.assertEqual(self.entry(run)['error'], 'The automation is disabled')
        delivery = WebhookDelivery.objects.get()
        self.assertIsNone(delivery.endpoint_id)
        self.assertEqual(delivery.status, WebhookDelivery.Status.FAILED)

    def test_automation_disabled_between_tries_stops(self):
        run, post, sleep = self.run_with_change(
            lambda: Automation.objects.update(enabled=False))
        self.assert_stopped(run, post, sleep, 'The automation is disabled')

    def test_automations_switched_off_between_tries_stops(self):
        run, post, sleep = self.run_with_change(
            lambda: SiteSettings.objects.filter(pk=1).update(automations_enabled=False))
        self.assert_stopped(run, post, sleep, 'Automations are disabled')

    @override_settings(**MAIL)
    def test_sign_in_expired_between_tries_stops(self):
        SiteSettings.objects.filter(pk=1).update(email_notifications_enabled=True)

        def expire():
            SiteSettings.objects.filter(pk=1).update(api_read_sign_in_max_age_days=30)
            User.objects.filter(pk=self.user.pk).update(
                last_login=timezone.now() - timedelta(days=60))
        run, post, sleep = self.run_with_change(expire)
        self.assert_stopped(run, post, sleep, str(SIGN_IN_REASON))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.AUTOMATION_SKIP_NOTICE).count(), 1)

    def test_endpoint_replaced_and_deleted_between_tries_stops(self):
        """The automation now uses another endpoint (so it stays enabled) and the one the
        run snapshot names is deleted: the next try finds no endpoint."""
        def replace_and_delete():
            other, _secret = WebhookEndpoint.create_for(self.user, 'Other', URL)
            AutomationStep.objects.filter(webhook_endpoint=self.endpoint).update(
                webhook_endpoint=other)
            self.endpoint.delete()
        run, post, sleep = self.run_with_change(replace_and_delete)
        self.assertTrue(Automation.objects.get(pk=run.automation_id).enabled)
        self.assert_stopped(run, post, sleep, 'The webhook endpoint no longer exists.')
        self.assertIsNone(WebhookDelivery.objects.get().endpoint_id)

    def test_transcription_deleted_between_tries_fails_cleanly(self):
        run, post, sleep = self.run_with_change(lambda: Transcription.objects.all().delete())
        self.assertEqual(post.call_count, 1)
        self.assertFalse(AutomationRun.objects.filter(pk=run.pk).exists())
        self.assertEqual(WebhookDelivery.objects.count(), 0)

    def test_second_advance_while_in_flight_executes_nothing(self):
        """Two workers advancing the same run: the 'started' claim stops the second."""
        calls = []
        run = self.start()

        def fake_post(target, body, headers, allow_private):
            calls.append(1)
            if len(calls) == 1:
                engine.advance(run.id)     # a second worker picks up the same run
            return OK

        post, _sleep = self.advance(run, side_effect=fake_post)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(WebhookDelivery.objects.count(), 1)
        self.assertEqual(len(self.events('attempt')), 1)
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.COMPLETED)

    def test_begin_delivery_refuses_unless_current_started_without_attempt(self):
        run = self.start()
        kwargs = dict(owner=self.user, transcription=self.t, endpoint=self.endpoint,
                      readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        details = {'channel': 'webhook'}
        # Not started yet.
        self.assertIsNone(engine.begin_delivery(str(run.id), 1, kwargs, details))
        engine._claim_step(str(run.id))
        # Wrong order.
        self.assertIsNone(engine.begin_delivery(str(run.id), 2, kwargs, details))
        first = engine.begin_delivery(str(run.id), 1, kwargs, details)
        self.assertIsNotNone(first)
        # attempt_id now stored: a second call is refused.
        self.assertIsNone(engine.begin_delivery(str(run.id), 1, kwargs, details))
        self.assertEqual(WebhookDelivery.objects.count(), 1)
        self.assertEqual(self.entry(run)['attempt_id'], str(first.id))
        self.assertTrue(engine.may_continue(str(run.id), 1))
        self.assertFalse(engine.may_continue(str(run.id), 2))
        engine.finish_run(self.refresh(run), AutomationRun.Status.FAILED, 'x')
        self.assertFalse(engine.may_continue(str(run.id), 1))


class SendPhaseFailureTest(WebhookBase):
    """Follow-ups: no read window without a try; unexpected errors after the row."""

    def test_signal_never_attempted_grants_no_read_window(self):
        from core.automations import webhooks
        real_build = webhooks.build_signal

        def build_then_remove_host(*args, **kwargs):
            # Host removed between the pre-check and the first try of the loop.
            SiteSettings.objects.filter(pk=1).update(
                automation_webhook_allowed_hosts=['other.example.com'])
            return real_build(*args, **kwargs)

        run = self.start()
        with patch('core.automations.webhooks.build_signal', side_effect=build_then_remove_host):
            post, _sleep = self.advance(run)
        post.assert_not_called()
        self.assertEqual(self.entry(run)['error'], 'The webhook address is not allowed.')
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.tries, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, 0, 'not_sent'))
        self.assertLessEqual(delivery.readable_until, timezone.now())

    def assert_no_exception_text(self, logs, text):
        self.assertTrue(logs.records)
        for record in logs.records:
            self.assertNotIn(text, record.getMessage())
            self.assertIsNone(record.exc_info)

    def test_build_signal_raising_closes_row_and_writes_outcome(self):
        run = self.start()
        with self.assertLogs('core', level='INFO') as logs:
            with patch('core.automations.webhooks.build_signal',
                       side_effect=RuntimeError('LEAKED-DETAIL')):
                post, _sleep = self.advance(run)
        post.assert_not_called()
        self.assert_no_exception_text(logs, 'LEAKED-DETAIL')
        self.assertTrue(any('RuntimeError' in r.getMessage() for r in logs.records))
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'], 'The webhook could not be delivered.')
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.tries, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, 0, 'error'))
        self.assertLessEqual(delivery.readable_until, timezone.now())
        outcome = self.events('outcome')
        self.assertEqual(len(outcome), 1)
        self.assertFalse(outcome[0].details['success'])
        self.assertEqual(outcome[0].details['status'], 'error')
        self.assertNotIn('LEAKED-DETAIL', json.dumps(outcome[0].details))

    def test_post_raising_is_failed_with_class_name_only(self):
        run = self.start()
        with self.assertLogs('core', level='INFO') as logs:
            post, _sleep = self.advance(run, side_effect=RuntimeError('LEAKED-DETAIL'))
        self.assertEqual(post.call_count, 1)
        self.assert_no_exception_text(logs, 'LEAKED-DETAIL')
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'], 'The webhook could not be delivered.')
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.tries, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, 1, 'error'))
        self.assertEqual(len(self.events('outcome')), 1)

    def test_error_after_a_post_marks_the_row_unknown_and_keeps_the_window(self):
        run = self.start()
        real_filter = WebhookDelivery.objects.filter
        calls = []

        def flaky_filter(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:   # the row update right after the first POST
                raise RuntimeError('LEAKED-DETAIL')
            return real_filter(*args, **kwargs)

        with self.assertLogs('core', level='INFO') as logs:
            with patch.object(WebhookDelivery.objects, 'filter', side_effect=flaky_filter):
                post, _sleep = self.advance(run)
        self.assertEqual(post.call_count, 1)
        self.assert_no_exception_text(logs, 'LEAKED-DETAIL')
        self.assertEqual(self.entry(run)['error'], 'The webhook could not be delivered.')
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.last_status),
                         (WebhookDelivery.Status.UNKNOWN, 'error'))
        self.assertGreater(delivery.readable_until, timezone.now())
        self.assertEqual(len(self.events('outcome')), 1)


class ReadWindowWithoutWriteTest(WebhookBase):
    """A series in which no request byte was written grants no read window."""

    DNS = PostResult(None, 'dns', True, False)

    def test_three_dns_failures_close_the_window(self):
        run = self.start()
        post, _sleep = self.advance(run, results=(self.DNS, self.DNS, self.DNS))
        self.assertEqual(post.call_count, 3)
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.tries, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, 3, 'dns'))
        self.assertLessEqual(delivery.readable_until, timezone.now())
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.FAILED)

    def test_tls_certificate_failure_closes_the_window(self):
        run = self.start()
        post, _sleep = self.advance(run, results=(PostResult(None, 'tls', False, False),))
        self.assertEqual(post.call_count, 1)
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, 'tls'))
        self.assertLessEqual(delivery.readable_until, timezone.now())

    def test_500_after_the_write_keeps_the_window(self):
        run = self.start()
        error = PostResult(500, '500', True, True)
        post, _sleep = self.advance(run, results=(error, error, error))
        self.assertEqual(post.call_count, 3)
        delivery = WebhookDelivery.objects.get()
        self.assertEqual((delivery.status, delivery.last_status),
                         (WebhookDelivery.Status.FAILED, '500'))
        self.assertGreater(delivery.readable_until, timezone.now())

    def test_one_written_try_among_unwritten_ones_keeps_the_window(self):
        run = self.start()
        written = PostResult(None, 'timeout', True, True)
        self.advance(run, results=(self.DNS, written, self.DNS))
        delivery = WebhookDelivery.objects.get()
        self.assertEqual(delivery.status, WebhookDelivery.Status.FAILED)
        self.assertGreater(delivery.readable_until, timezone.now())

    def test_error_after_an_unwritten_try_fails_and_closes_the_window(self):
        # Catch-all path: the only POST wrote nothing, so the receiver cannot have it.
        run = self.start()
        real_filter = WebhookDelivery.objects.filter
        calls = []

        def flaky_filter(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:   # the row update right after the first POST
                raise RuntimeError('boom')
            return real_filter(*args, **kwargs)

        with patch.object(WebhookDelivery.objects, 'filter', side_effect=flaky_filter):
            post, _sleep = self.advance(run, results=(self.DNS,))
        self.assertEqual(post.call_count, 1)
        delivery = WebhookDelivery.objects.get()
        self.assertEqual(delivery.status, WebhookDelivery.Status.FAILED)
        self.assertLessEqual(delivery.readable_until, timezone.now())


class InterruptionTest(WebhookBase):
    def age(self, run, minutes):
        old = timezone.now() - timedelta(minutes=minutes)
        results = self.refresh(run).step_results
        for entry in results:
            entry['started_at'] = old.isoformat()
        AutomationRun.objects.filter(pk=run.pk).update(step_results=results)
        WebhookDelivery.objects.update(created_at=old)

    def test_worker_death_leaves_started_and_reconcile_closes_it(self):
        run = self.start()
        with self.assertRaises(SystemExit):
            self.advance(run, side_effect=SystemExit())
        run = self.refresh(run)
        entry = self.entry(run)
        delivery = WebhookDelivery.objects.get()
        # Left behind: step started with its attempt id, delivery pending.
        self.assertEqual(run.status, AutomationRun.Status.RUNNING)
        self.assertEqual(entry['status'], 'started')
        self.assertEqual(entry['attempt_id'], str(delivery.id))
        self.assertEqual(delivery.status, WebhookDelivery.Status.PENDING)
        # A redelivered advance never executes the step again.
        post, _sleep = self.advance(run)
        post.assert_not_called()
        # Reconcile inside the timeout changes nothing.
        engine.reconcile_runs()
        self.assertEqual(WebhookDelivery.objects.get().status, WebhookDelivery.Status.PENDING)
        self.assertEqual(self.refresh(run).status, AutomationRun.Status.RUNNING)
        # After the step timeout: run failed, delivery unknown, nothing sent.
        self.age(run, 16)
        with patch(POST) as post:
            engine.reconcile_runs()
        post.assert_not_called()
        run = self.refresh(run)
        self.assertEqual(run.status, AutomationRun.Status.FAILED)
        self.assertEqual(self.entry(run)['error'], 'Step interrupted')
        self.assertEqual(WebhookDelivery.objects.get().status, WebhookDelivery.Status.UNKNOWN)

    def test_stale_pending_delivery_becomes_unknown_without_post(self):
        run = self.start()
        stale = WebhookDelivery.objects.create(
            owner=self.user, transcription=self.t, endpoint=self.endpoint, run=run,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        WebhookDelivery.objects.filter(pk=stale.pk).update(
            created_at=timezone.now() - timedelta(minutes=16))
        fresh = WebhookDelivery.objects.create(
            owner=self.user, transcription=self.t, endpoint=self.endpoint, run=run,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        done = WebhookDelivery.objects.create(
            owner=self.user, transcription=self.t, status=WebhookDelivery.Status.DELIVERED,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        WebhookDelivery.objects.filter(pk=done.pk).update(
            created_at=timezone.now() - timedelta(days=1))
        with patch(POST) as post:
            self.assertEqual(engine.expire_pending_deliveries(), 1)
            engine.reconcile_runs()
        post.assert_not_called()
        statuses = dict(WebhookDelivery.objects.values_list('pk', 'status'))
        self.assertEqual(statuses[stale.pk], WebhookDelivery.Status.UNKNOWN)
        self.assertEqual(statuses[fresh.pk], WebhookDelivery.Status.PENDING)
        self.assertEqual(statuses[done.pk], WebhookDelivery.Status.DELIVERED)
        # The read grant of an unknown row stays.
        self.assertGreater(WebhookDelivery.objects.get(pk=stale.pk).readable_until, timezone.now())


class CleanupTest(WebhookBase):
    def make(self, days_past):
        return WebhookDelivery.objects.create(
            owner=self.user, transcription=self.t, endpoint=self.endpoint,
            readable_until=timezone.now() - timedelta(days=days_past))

    def test_cleanup_deletes_only_rows_30_days_past_readable_until(self):
        from core.tasks import cleanup_expired_files
        old = self.make(31)
        recent = self.make(29)
        future = self.make(-3)
        cleanup_expired_files()
        left = set(WebhookDelivery.objects.values_list('pk', flat=True))
        self.assertEqual(left, {recent.pk, future.pk})
        self.assertNotIn(old.pk, left)

    def test_cleanup_dry_run_deletes_no_delivery_rows(self):
        from core.tasks import cleanup_expired_files
        self.make(31)
        self.make(29)
        result = cleanup_expired_files(dry_run=True)
        self.assertTrue(result.startswith('Would delete'))
        self.assertEqual(WebhookDelivery.objects.count(), 2)


class RecordStepDataGuardTest(WebhookBase):
    def test_refused_on_finished_run(self):
        run = self.start()
        engine.finish_run(run, AutomationRun.Status.FAILED, 'x')
        self.assertFalse(engine.record_step_data(str(run.id), 1, attempt_id='late'))
        self.assertNotIn('attempt_id', self.entry(run))

    def test_stored_attempt_id_is_never_overwritten(self):
        run = self.start()
        self.assertTrue(engine.record_step_data(str(run.id), 1, attempt_id='first'))
        self.assertFalse(engine.record_step_data(str(run.id), 1, attempt_id='second'))
        self.assertEqual(self.entry(run)['attempt_id'], 'first')


class ValidationTest(WebhookBase):
    def data(self, **step):
        return {'name': 'Hook', 'trigger_type': Automation.Trigger.TRANSCRIPTION_COMPLETED,
                'steps': [{'action_type': 'send_webhook', **step}]}

    def test_own_endpoint_resolved(self):
        cleaned = validate_automation(
            self.user, self.data(webhook_endpoint_id=str(self.endpoint.id)))
        self.assertEqual(cleaned['steps'][0]['webhook_endpoint'], self.endpoint)

    def test_missing_malformed_or_foreign_endpoint_refused(self):
        stranger = User.objects.create_user('stranger2', 's2@example.com', 'pw')
        foreign, _secret = WebhookEndpoint.create_for(stranger, 'Theirs', URL)
        for value in (None, '', 'not-a-uuid', str(foreign.id)):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError) as ctx:
                    validate_automation(self.user, self.data(webhook_endpoint_id=value))
                self.assertIn('steps-0', ctx.exception.message_dict)

    def test_new_webhook_step_refused_while_channel_off_existing_one_saved(self):
        automation = self.make_automation()
        SiteSettings.objects.filter(pk=1).update(automation_external_channels=[])
        data = self.data(webhook_endpoint_id=str(self.endpoint.id))
        # The existing step is kept: saving the unchanged automation works.
        validate_automation(self.user, data, instance=automation)
        # A new automation with the step, or a second step, is refused.
        with self.assertRaises(ValidationError) as ctx:
            validate_automation(self.user, data)
        self.assertIn('Webhooks of automation results are not enabled',
                      ctx.exception.message_dict['steps-0'][0])
        data['steps'].append(dict(data['steps'][0]))
        with self.assertRaises(ValidationError) as ctx:
            validate_automation(self.user, data, instance=automation)
        self.assertIn('steps-1', ctx.exception.message_dict)
        self.assertNotIn('steps-0', ctx.exception.message_dict)

    def test_other_steps_carry_no_endpoint(self):
        cleaned = validate_automation(self.user, {
            'name': 'Sum', 'trigger_type': Automation.Trigger.TRANSCRIPTION_COMPLETED,
            'steps': [{'action_type': 'create_summary',
                       'summary_template_id': str(self.template.id),
                       'webhook_endpoint_id': str(self.endpoint.id)}]})
        self.assertIsNone(cleaned['steps'][0]['webhook_endpoint'])


class HelpTextTest(TestCase):
    def test_sign_in_age_help_mentions_webhook_steps(self):
        field = SiteSettings._meta.get_field('api_read_sign_in_max_age_days')
        self.assertIn('webhook steps', str(field.help_text))


@override_settings(DEBUG=False)
class ErrorReportTest(WebhookBase):
    """Plain URL and secret never reach a Django error report from the step's frames."""

    MASK = repr('********************')

    def frames(self, exc):
        from django.views.debug import ExceptionReporter
        reporter = ExceptionReporter(None, type(exc), exc, exc.__traceback__)
        out = {}
        for frame in reporter.get_traceback_frames():
            # Application frames only: the test's own locals and unittest.mock's record of
            # the patched call are artefacts of the test, not of a real failure.
            if '/core/tests/' in frame['filename'] or frame['filename'].endswith('mock.py'):
                continue
            values = dict(reporter.filter.get_traceback_frame_variables(None, frame['tb'].tb_frame))
            out.setdefault(frame['function'], {}).update(
                {key: repr(value) for key, value in values.items()})
        return out

    def assert_clean(self, frames):
        text = repr(frames)
        self.assertNotIn(PATH, text)
        self.assertNotIn('QUERYSECRET', text)
        self.assertNotIn(self.secret, text)

    def test_checks_frame_masks_url_and_secret(self):
        action = SendWebhookAction()
        try:
            with patch('core.automations.hosts.check_webhook_url', side_effect=RuntimeError('x')):
                action._checks(self.user.pk, str(self.endpoint.id))
        except RuntimeError as exc:
            frames = self.frames(exc)
        self.assertEqual(frames['_checks']['url'], self.MASK)
        self.assertEqual(frames['_checks']['secret'], self.MASK)
        self.assert_clean(frames)

    def test_send_series_frame_masks_ctx(self):
        action = SendWebhookAction()
        run = self.start()
        reason, ctx = action._checks(self.user.pk, str(self.endpoint.id))
        self.assertEqual(reason, '')
        delivery = WebhookDelivery.objects.create(
            owner=self.user, transcription=self.t, endpoint=self.endpoint, run=run,
            readable_until=timezone.now() + WebhookDelivery.READ_WINDOW)
        try:
            with patch('core.automations.engine.continue_reason', side_effect=RuntimeError('x')):
                action._send_series(run, 1, self.user.pk, str(self.endpoint.id), ctx, delivery,
                                    None, False, {'tries': 0, 'posted': False})
        except RuntimeError as exc:
            frames = self.frames(exc)
        self.assertEqual(frames['_send_series']['ctx'], self.MASK)
        self.assert_clean(frames)

    def test_create_for_frame_masks_url_secret_target(self):
        try:
            with patch('core.automations.secretbox.encrypt', side_effect=['t', RuntimeError('x')]):
                WebhookEndpoint.create_for(self.user, 'N', URL)
        except RuntimeError as exc:
            frames = self.frames(exc)
        for name in ('url', 'secret', 'target'):
            self.assertEqual(frames['create_for'][name], self.MASK)
        self.assertNotIn(PATH, repr(frames))
        self.assertNotIn('QUERYSECRET', repr(frames))

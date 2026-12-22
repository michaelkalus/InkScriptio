"""Action registry and the create-summary action."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from accounts.models import AuditEvent
from core.automations.actions import (
    REGISTRY, CreateSummaryAction, find_summary_result, get_action, resolve_provider,
)
from core.models import (
    AIToolResult, Automation, AutomationRun, AutomationStep, SiteSettings,
    SummaryTemplate, Transcription,
)


class ActionBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('act', 'act@example.com', 'pw')
        self.user.last_login = timezone.now()
        self.user.save(update_fields=['last_login'])
        self.site = SiteSettings.get()
        self.t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='Secret transcript text.')
        self.template = SummaryTemplate.objects.create(name='tpl', prompt='x', is_global=True)
        self.automation = Automation.objects.create(
            owner=self.user, name='a', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        self.run = AutomationRun.objects.create(automation=self.automation, transcription=self.t)
        self.action = CreateSummaryAction()

    def step(self, mode='auto', template_id='default', order=0):
        if template_id == 'default':
            template_id = self.template.id
        return {'order': order, 'action_type': 'create_summary',
                'config': {'mode': mode}, 'summary_template_id': template_id}

    def set_secure(self):
        self.user.profile.secure_mode_summarization_user = True
        self.user.profile.save()

    def make_result(self, transcription=None, status='completed', run=None):
        return AIToolResult.objects.create(
            transcription=transcription or self.t, tool_type=AIToolResult.ToolType.SUMMARY,
            template=self.template, llm_provider='ollama', result={'status': status},
            automation_run=run if run is not None else self.run)


class ResolveProviderTest(ActionBase):
    def test_auto_is_local_in_secure_mode(self):
        self.set_secure()
        self.assertEqual(resolve_provider('auto', self.user, self.site), 'ollama')

    def test_auto_is_local_when_cloud_disabled(self):
        self.site.cloud_summarization_enabled = False
        self.site.save()
        self.assertEqual(resolve_provider('auto', self.user, self.site), 'ollama')

    @patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'k'})
    def test_auto_is_cloud_when_allowed(self):
        self.site.cloud_summarization_enabled = True
        self.site.save()
        self.assertEqual(resolve_provider('auto', self.user, self.site), 'anthropic')

    def test_explicit_modes(self):
        self.assertEqual(resolve_provider('local', self.user, self.site), 'ollama')
        self.assertEqual(resolve_provider('cloud', self.user, self.site), 'anthropic')


@patch('core.summary_service.generate_summary_task')
@patch('core.summary_service.check_celery_worker_available', return_value=True)
@patch('core.summary_service.check_ollama_available', return_value=True)
class ExecuteTest(ActionBase):
    def test_explicit_cloud_fails_in_secure_mode_no_fallback(self, *_):
        self.set_secure()
        out = self.action.execute(self.run, self.step('cloud'))
        self.assertEqual(out.status, 'failed')
        self.assertTrue(out.error)
        self.assertEqual(AIToolResult.objects.count(), 0)

    def test_execute_returns_waiting_with_result_ref(self, *_):
        out = self.action.execute(self.run, self.step('local'))
        self.assertEqual(out.status, 'waiting')
        result = AIToolResult.objects.get()
        self.assertEqual(out.output_ref, {'ai_tool_result_id': str(result.id)})
        self.assertEqual(result.automation_run, self.run)

    def _log_auto_events(self, n):
        for _i in range(n):
            AuditEvent.log(AuditEvent.EventType.GENERATE_SUMMARY, user=self.user,
                           details={'automation_id': str(self.automation.id)})

    def test_empty_text_fails_before_queue_and_audit(self, *_):
        self.t.text = '  \n'
        self.t.save()
        outcome = self.action.execute(self.run, self.step())
        self.assertEqual(outcome.status, 'failed')
        self.assertIn('no text', outcome.error)
        self.assertFalse(AIToolResult.objects.filter(transcription=self.t).exists())
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.GENERATE_SUMMARY).exists())

    def test_hourly_cap(self, *_):
        self.site.automation_summaries_per_hour = 2
        self.site.save()
        self._log_auto_events(2)
        out = self.action.execute(self.run, self.step('local'))
        self.assertEqual(out.status, 'failed')
        self.assertEqual(AIToolResult.objects.count(), 0)

    def test_old_events_do_not_count(self, *_):
        self.site.automation_summaries_per_hour = 2
        self.site.save()
        self._log_auto_events(2)
        AuditEvent.objects.update(timestamp=timezone.now() - timedelta(hours=2))
        out = self.action.execute(self.run, self.step('local'))
        self.assertEqual(out.status, 'waiting')

    def test_manual_summaries_do_not_count_towards_cap(self, *_):
        self.site.automation_summaries_per_hour = 2
        self.site.save()
        for _i in range(3):
            AuditEvent.log(AuditEvent.EventType.GENERATE_SUMMARY, user=self.user,
                           details={'transcription_id': str(self.t.id)})
        out = self.action.execute(self.run, self.step('local'))
        self.assertEqual(out.status, 'waiting')

    def test_deleting_summaries_does_not_free_cap(self, *_):
        self.site.automation_summaries_per_hour = 1
        self.site.save()
        self.assertEqual(self.action.execute(self.run, self.step('local')).status, 'waiting')
        AIToolResult.objects.all().delete()
        out = self.action.execute(self.run, self.step('local'))
        self.assertEqual(out.status, 'failed')

    def test_deleted_template_fails(self, *_):
        out = self.action.execute(self.run, self.step('local', template_id=None))
        self.assertEqual(out.status, 'failed')
        self.assertTrue(out.error)
        gone = self.step('local', template_id='00000000-0000-0000-0000-000000000000')
        self.assertEqual(self.action.execute(self.run, gone).status, 'failed')

    def test_audit_event_has_automation_id_and_no_text(self, *_):
        self.action.execute(self.run, self.step('local'))
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.GENERATE_SUMMARY)
        self.assertEqual(event.user, self.user)
        self.assertEqual(event.details['automation_id'], str(self.automation.id))
        self.assertEqual(event.details['run_id'], str(self.run.id))
        self.assertEqual(event.details['provider'], 'ollama')
        self.assertEqual(event.details['transcription_id'], str(self.t.id))
        self.assertNotIn('Secret transcript', str(event.details))


class FindSummaryResultTest(ActionBase):
    def results(self, *entries):
        self.run.step_results = list(entries)
        self.run.save()

    def entry(self, order, result, action_type='create_summary'):
        return {'order': order, 'action_type': action_type, 'status': 'done',
                'output_ref': {'ai_tool_result_id': str(result.id)}}

    def test_finds_completed_result(self):
        r = self.make_result()
        self.results(self.entry(0, r))
        self.assertEqual(find_summary_result(self.run), r)
        self.assertEqual(find_summary_result(self.run, before_order=1), r)
        self.assertIsNone(find_summary_result(self.run, before_order=0))

    def test_nearest_preceding_wins(self):
        r1, r2 = self.make_result(), self.make_result()
        self.results(self.entry(0, r1), self.entry(1, r2))
        self.assertEqual(find_summary_result(self.run, before_order=2), r2)
        self.assertEqual(find_summary_result(self.run, before_order=1), r1)

    def test_rejects_foreign_or_unfinished_result(self):
        other_t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED)
        foreign = self.make_result(transcription=other_t)
        self.results(self.entry(0, foreign))
        self.assertIsNone(find_summary_result(self.run))
        failed = self.make_result(status='failed')
        self.results(self.entry(0, failed))
        self.assertIsNone(find_summary_result(self.run))

    def test_rejects_result_of_unrelated_run(self):
        other_auto = Automation.objects.create(
            owner=self.user, name='o', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        other_run = AutomationRun.objects.create(automation=other_auto, transcription=self.t)
        r = self.make_result(run=other_run)
        self.results(self.entry(0, r))
        self.assertIsNone(find_summary_result(self.run))

    def test_walks_parent_chain(self):
        r = self.make_result()
        self.results(self.entry(0, r))
        child_auto = Automation.objects.create(
            owner=self.user, name='c', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        child = AutomationRun.objects.create(
            automation=child_auto, transcription=self.t, parent_run=self.run, depth=1)
        self.assertEqual(find_summary_result(child), r)

    def test_parent_run_cycle_terminates(self):
        auto_b = Automation.objects.create(
            owner=self.user, name='b', trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        run_b = AutomationRun.objects.create(
            automation=auto_b, transcription=self.t, parent_run=self.run, depth=1)
        AutomationRun.objects.filter(pk=self.run.pk).update(parent_run=run_b)
        self.run.refresh_from_db()
        self.assertEqual(self.run.parent_run_id, run_b.pk)
        self.assertIsNone(find_summary_result(self.run))


class RegistryTest(ActionBase):
    def test_registry(self):
        self.assertIsInstance(get_action('create_summary'), CreateSummaryAction)
        self.assertIsNone(get_action('nope'))
        self.assertIn('create_summary', REGISTRY)

    def test_validate_config(self):
        self.assertEqual(self.action.validate_config({}), {'mode': 'auto'})
        self.assertEqual(self.action.validate_config({'config': {'mode': 'cloud'}}), {'mode': 'cloud'})
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.action.validate_config({'config': {'mode': 'bogus'}})

    def test_availability_and_cloud_reason(self):
        self.assertEqual(self.action.availability(self.user, self.site), '')
        self.site.cloud_summarization_enabled = False
        self.assertTrue(self.action.cloud_unavailable_reason(self.user, self.site))
        self.set_secure()
        self.assertTrue(self.action.cloud_unavailable_reason(self.user, self.site))

    def test_unknown_action_makes_automation_invalid(self):
        AutomationStep.objects.create(
            automation=self.automation, order=0, action_type='bogus')
        self.assertTrue(self.automation.get_invalid_reason())
        self.automation.steps.all().delete()
        AutomationStep.objects.create(
            automation=self.automation, order=0, action_type='create_summary',
            summary_template=self.template)
        self.assertEqual(self.automation.get_invalid_reason(), '')

"""Settings -> Automations: validation, access control and editor views."""
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import AuditEvent
from core.automations.validation import (
    has_reachable_summary, validate_automation, would_create_loop,
)
from core.models import (
    Automation, AutomationRun, AutomationStep, MediaFile, SiteSettings,
    SummaryTemplate, Tag, Transcription,
)

MAIL = dict(EMAIL_HOST='smtp.test',
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


@override_settings(**MAIL)
class AutomationViewBase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('owner', 'owner@example.com', 'pw')
        self.other = User.objects.create_user('other', 'other@example.com', 'pw')
        self.site = SiteSettings.get()
        self.site.automations_enabled = True
        self.site.automation_external_channels = ['email', 'email_notification']
        self.site.email_notifications_enabled = True
        self.site.save()
        self.template = SummaryTemplate.objects.create(name='Quick review', prompt='x', is_global=True)
        self.client.login(username='owner', password='pw')

    def make(self, owner=None, **kw):
        kw.setdefault('name', 'auto')
        kw.setdefault('trigger_type', Automation.Trigger.TRANSCRIPTION_COMPLETED)
        return Automation.objects.create(owner=owner or self.user, **kw)

    def add_summary_step(self, automation, order=0):
        return AutomationStep.objects.create(
            automation=automation, order=order, action_type='create_summary',
            summary_template=self.template, config={'mode': 'auto'})

    def post_data(self, **overrides):
        data = {
            'name': 'Meetings',
            'trigger_type': 'transcription_completed',
            'tags': '',
            'tag_mode': 'any',
            'steps-0-action_type': 'create_summary',
            'steps-0-summary_template': str(self.template.pk),
            'steps-0-mode': 'auto',
            'steps-1-action_type': 'send_email',
        }
        data.update(overrides)
        return data

    def create_url(self):
        return reverse('core:automation_create')

    def edit_url(self, automation):
        return reverse('core:automation_edit', args=[automation.pk])


class AccessTest(AutomationViewBase):
    def test_list_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('core:automation_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_cannot_view_edit_toggle_delete_other_users_automation(self):
        foreign = self.make(owner=self.other, name='foreign')
        self.add_summary_step(foreign)
        self.assertEqual(self.client.get(self.edit_url(foreign)).status_code, 404)
        self.assertEqual(self.client.post(self.edit_url(foreign), self.post_data()).status_code, 404)
        self.assertEqual(self.client.post(
            reverse('core:automation_toggle', args=[foreign.pk])).status_code, 404)
        self.assertEqual(self.client.post(
            reverse('core:automation_delete', args=[foreign.pk])).status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.name, 'foreign')
        self.assertFalse(foreign.enabled)

    def test_pages_blocked_when_automations_disabled(self):
        self.site.automations_enabled = False
        self.site.save()
        response = self.client.get(reverse('core:automation_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'disabled by your administrator')
        self.assertEqual(self.client.post(self.create_url(), self.post_data()).status_code, 403)
        a = self.make()
        self.add_summary_step(a)
        self.assertEqual(self.client.post(self.edit_url(a), self.post_data()).status_code, 403)
        self.assertEqual(self.client.post(
            reverse('core:automation_toggle', args=[a.pk])).status_code, 403)
        self.assertFalse(Automation.objects.filter(name='Meetings').exists())


@override_settings(**MAIL)
class CreateTest(AutomationViewBase):
    def setUp(self):
        super().setUp()
        self.site.automation_external_channels = ['email']
        self.site.email_notifications_enabled = True
        self.site.save()

    def test_create_valid_automation_with_two_steps(self):
        response = self.client.post(self.create_url(), self.post_data(enabled='on'))
        self.assertEqual(response.status_code, 302)
        automation = Automation.objects.get(owner=self.user, name='Meetings')
        steps = list(automation.steps.order_by('order'))
        self.assertEqual([s.action_type for s in steps], ['create_summary', 'send_email'])
        self.assertEqual([s.order for s in steps], [0, 1])
        self.assertEqual(steps[0].summary_template, self.template)
        self.assertEqual(steps[0].config, {'mode': 'auto'})
        self.assertEqual(steps[1].config, {})
        self.assertTrue(automation.enabled)
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.AUTOMATION_CREATED)
        self.assertEqual(event.details, {'automation_id': str(automation.id), 'name': 'Meetings'})

    def test_limit_10_automations(self):
        for i in range(Automation.MAX_PER_USER):
            self.make(name=f'a{i}')
        response = self.client.post(self.create_url(), self.post_data())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Automation.objects.filter(owner=self.user).count(), 10)
        self.assertContains(response, 'at most 10 automations')

    def test_limit_5_steps(self):
        summary = {'action_type': 'create_summary',
                   'summary_template_id': str(self.template.pk), 'config': {'mode': 'auto'}}
        base = {'name': 'x', 'trigger_type': 'transcription_completed',
                'trigger_automation_id': None, 'tag_names': [], 'tag_mode': 'any', 'sources': []}
        with self.assertRaises(ValidationError) as ctx:
            validate_automation(self.user, {**base, 'steps': [summary] * 6})
        self.assertIn('steps', ctx.exception.message_dict)
        with self.assertRaises(ValidationError):
            validate_automation(self.user, {**base, 'steps': []})
        self.assertEqual(len(validate_automation(self.user, {**base, 'steps': [summary] * 5})['steps']), 5)
        # The form only reads indices 0..4, so a sixth posted card is never stored.
        data = self.post_data()
        for i in range(6):
            data[f'steps-{i}-action_type'] = 'create_summary'
            data[f'steps-{i}-summary_template'] = str(self.template.pk)
            data[f'steps-{i}-mode'] = 'auto'
        self.assertEqual(self.client.post(self.create_url(), data).status_code, 302)
        self.assertEqual(Automation.objects.get(name='Meetings').steps.count(), 5)
        response = self.client.post(self.create_url(), {
            'name': 'Empty', 'trigger_type': 'transcription_completed', 'tag_mode': 'any'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='Empty').exists())

    def test_send_email_requires_preceding_summary(self):
        data = self.post_data(**{
            'steps-0-action_type': 'send_email',
            'steps-1-action_type': 'create_summary',
            'steps-1-summary_template': str(self.template.pk),
            'steps-1-mode': 'auto',
        })
        response = self.client.post(self.create_url(), data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='Meetings').exists())
        self.assertContains(response, 'needs a summary')

    def test_send_email_allowed_alone_when_source_automation_has_summary(self):
        root = self.make(name='root')
        self.add_summary_step(root)
        middle = self.make(name='middle', trigger_type=Automation.Trigger.AUTOMATION_COMPLETED,
                           trigger_automation=root)
        AutomationStep.objects.create(automation=middle, order=0, action_type='send_email')
        data = {
            'name': 'Email only', 'trigger_type': 'automation_completed',
            'trigger_automation': str(middle.pk), 'tag_mode': 'any',
            'steps-0-action_type': 'send_email',
        }
        response = self.client.post(self.create_url(), data)
        self.assertEqual(response.status_code, 302)
        created = Automation.objects.get(name='Email only')
        self.assertEqual(created.trigger_automation, middle)
        self.assertTrue(has_reachable_summary([], middle))

    def test_send_email_alone_rejected_when_source_chain_has_no_summary(self):
        source = self.make(name='source')
        AutomationStep.objects.create(automation=source, order=0, action_type='send_email')
        data = {
            'name': 'Email only', 'trigger_type': 'automation_completed',
            'trigger_automation': str(source.pk), 'tag_mode': 'any',
            'steps-0-action_type': 'send_email',
        }
        response = self.client.post(self.create_url(), data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='Email only').exists())
        self.assertFalse(has_reachable_summary([], source))

    def test_foreign_private_template_rejected(self):
        private = SummaryTemplate.objects.create(name='secret', prompt='x', owner=self.other)
        response = self.client.post(self.create_url(), self.post_data(**{
            'steps-0-summary_template': str(private.pk)}))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='Meetings').exists())
        own = SummaryTemplate.objects.create(name='mine', prompt='x', owner=self.user)
        response = self.client.post(self.create_url(), self.post_data(**{
            'steps-0-summary_template': str(own.pk)}))
        self.assertEqual(response.status_code, 302)

    def test_loop_rejected(self):
        a = self.make(name='A')
        self.add_summary_step(a)
        b = self.make(name='B', trigger_type=Automation.Trigger.AUTOMATION_COMPLETED,
                      trigger_automation=a)
        self.add_summary_step(b)
        a.trigger_type = Automation.Trigger.AUTOMATION_COMPLETED
        self.assertTrue(would_create_loop(a, b))
        response = self.client.post(self.edit_url(a), self.post_data(**{
            'name': 'A', 'trigger_type': 'automation_completed', 'trigger_automation': str(b.pk)}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'loop')
        a.refresh_from_db()
        self.assertEqual(a.trigger_type, Automation.Trigger.TRANSCRIPTION_COMPLETED)
        self.assertIsNone(a.trigger_automation_id)

    def test_self_trigger_rejected(self):
        a = self.make(name='A')
        self.add_summary_step(a)
        response = self.client.post(self.edit_url(a), self.post_data(**{
            'name': 'A', 'trigger_type': 'automation_completed', 'trigger_automation': str(a.pk)}))
        self.assertEqual(response.status_code, 200)
        a.refresh_from_db()
        self.assertIsNone(a.trigger_automation_id)

    def test_tags_created_normalized_and_required_flag_set(self):
        Tag.objects.create(name='business', owner=self.other)
        response = self.client.post(self.create_url(), self.post_data(
            tags='  Business , Q4 ,, business', tag_mode='all', sources=['upload', 'recording']))
        self.assertEqual(response.status_code, 302)
        automation = Automation.objects.get(name='Meetings')
        self.assertEqual(sorted(automation.condition_tags.values_list('name', flat=True)),
                         ['business', 'q4'])
        self.assertTrue(all(t.owner == self.user for t in automation.condition_tags.all()))
        self.assertTrue(automation.condition_tag_required)
        self.assertEqual(automation.condition_tag_mode, 'all')
        self.assertEqual(sorted(automation.condition_sources), ['recording', 'upload'])
        response = self.client.post(self.create_url(), self.post_data(
            name='Bad source', sources=['upload', 'carrier-pigeon']))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='Bad source').exists())

    def test_posted_recipient_field_is_ignored(self):
        response = self.client.post(self.create_url(), self.post_data(**{
            'steps-1-to': 'attacker@example.com',
            'steps-1-config': '{"to": "attacker@example.com"}',
            'steps-0-to': 'attacker@example.com',
        }))
        self.assertEqual(response.status_code, 302)
        automation = Automation.objects.get(name='Meetings')
        for step in automation.steps.all():
            self.assertNotIn('attacker', str(step.config))
        self.assertEqual(automation.steps.get(order=1).config, {})

    def test_edit_replaces_steps_and_logs_update(self):
        a = self.make(name='Old', enabled=True)
        self.add_summary_step(a)
        AutomationStep.objects.create(automation=a, order=1, action_type='send_email')
        AutomationStep.objects.create(automation=a, order=2, action_type='send_email')
        response = self.client.post(self.edit_url(a), {
            'name': 'New', 'trigger_type': 'transcription_completed', 'tag_mode': 'any',
            'enabled': 'on',
            'steps-0-action_type': 'create_summary',
            'steps-0-summary_template': str(self.template.pk),
            'steps-0-mode': 'local',
        })
        self.assertEqual(response.status_code, 302)
        a.refresh_from_db()
        self.assertEqual(a.name, 'New')
        self.assertTrue(a.enabled)
        self.assertEqual(list(a.steps.values_list('order', 'action_type')), [(0, 'create_summary')])
        self.assertEqual(a.steps.get().config, {'mode': 'local'})
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.AUTOMATION_UPDATED)
        self.assertEqual(event.details, {'automation_id': str(a.id), 'name': 'New'})

    def test_gaps_in_step_indices_are_ignored(self):
        data = self.post_data()
        data.pop('steps-1-action_type')
        data['steps-3-action_type'] = 'send_email'
        response = self.client.post(self.create_url(), data)
        self.assertEqual(response.status_code, 302)
        automation = Automation.objects.get(name='Meetings')
        self.assertEqual(list(automation.steps.values_list('order', 'action_type')),
                         [(0, 'create_summary'), (1, 'send_email')])

    def test_removing_tag_from_condition_deletes_orphan_tag(self):
        a = self.make(name='A', enabled=True, condition_tag_required=True)
        self.add_summary_step(a)
        kept = Tag.objects.create(name='kept', owner=self.user)
        dropped = Tag.objects.create(name='dropped', owner=self.user)
        used = Tag.objects.create(name='used', owner=self.user)
        t = Transcription.objects.create(owner=self.user, status=Transcription.Status.COMPLETED)
        t.tags.add(used)
        a.condition_tags.set([kept, dropped, used])
        other = self.make(name='B', enabled=True, condition_tag_required=True)
        self.add_summary_step(other)
        other.condition_tags.set([kept])
        response = self.client.post(self.edit_url(a), self.post_data(
            name='A', tags='kept', enabled='on'))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Tag.objects.filter(pk=dropped.pk).exists())
        self.assertTrue(Tag.objects.filter(pk=used.pk).exists())
        self.assertTrue(Tag.objects.filter(pk=kept.pk).exists())
        a.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(a.enabled)
        self.assertTrue(other.enabled)


class ChainDepthTest(AutomationViewBase):
    def chain(self, length):
        nodes = []
        for i in range(length):
            kw = {}
            if nodes:
                kw = dict(trigger_type=Automation.Trigger.AUTOMATION_COMPLETED,
                          trigger_automation=nodes[-1])
            node = self.make(name=f'n{i}', **kw)
            self.add_summary_step(node)
            nodes.append(node)
        return nodes

    def data(self, source, name='new'):
        return {
            'name': name, 'trigger_type': 'automation_completed',
            'trigger_automation_id': str(source.pk), 'tag_mode': 'any',
            'steps': [{'action_type': 'create_summary',
                       'summary_template_id': str(self.template.pk), 'config': {}}],
        }

    def test_depth_three_allowed_four_rejected(self):
        nodes = self.chain(3)  # depths 0, 1, 2
        validate_automation(self.user, self.data(nodes[2]))  # new one is depth 3
        nodes = self.chain(4)  # depths 0..3
        with self.assertRaises(ValidationError) as ctx:
            validate_automation(self.user, self.data(nodes[3]))
        self.assertIn('trigger_automation', ctx.exception.error_dict)

    def test_editing_checks_existing_dependents(self):
        nodes = self.chain(4)  # n0 <- n1 <- n2 <- n3, depths 0..3
        other = self.make(name='other-root')
        self.add_summary_step(other)
        # Chaining the root n0 behind another root would push n3 to depth 4
        with self.assertRaises(ValidationError) as ctx:
            validate_automation(self.user, self.data(other, name='n0'), instance=nodes[0])
        self.assertIn('trigger_automation', ctx.exception.error_dict)

    def test_editing_chained_automation_within_limit_passes(self):
        nodes = self.chain(3)
        other = self.make(name='other-root')
        self.add_summary_step(other)
        validate_automation(self.user, self.data(other, name='n0'), instance=nodes[0])

    def test_view_shows_depth_error(self):
        nodes = self.chain(4)
        response = self.client.post(self.create_url(), self.post_data(**{
            'name': 'too deep', 'trigger_type': 'automation_completed',
            'trigger_automation': str(nodes[3].pk)}))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='too deep').exists())
        self.assertContains(response, 'levels')


class EmptyStepCardTest(AutomationViewBase):
    def test_actionless_card_with_template_reports_error(self):
        response = self.client.post(self.create_url(), self.post_data(**{
            'steps-1-action_type': '',
            'steps-1-summary_template': str(self.template.pk),
        }))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='Meetings').exists())
        self.assertContains(response, 'Choose a valid action.')

    def test_actionless_card_with_non_default_mode_reports_error(self):
        response = self.client.post(self.create_url(), self.post_data(**{
            'steps-1-action_type': '', 'steps-1-mode': 'manual',
        }))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Automation.objects.filter(name='Meetings').exists())

    def test_completely_empty_card_is_ignored_when_a_real_step_exists(self):
        response = self.client.post(self.create_url(), self.post_data(**{
            'steps-1-action_type': '', 'steps-1-summary_template': '',
            'steps-1-mode': 'auto', 'steps-2-action_type': 'send_email',
        }))
        self.assertEqual(response.status_code, 302)
        steps = list(Automation.objects.get(name='Meetings').steps.values_list(
            'action_type', flat=True))
        self.assertEqual(steps, ['create_summary', 'send_email'])

    def test_all_cards_empty_shows_add_action_error(self):
        response = self.client.post(self.create_url(), {
            'name': 'Empty', 'trigger_type': 'transcription_completed', 'tag_mode': 'any',
            'steps-0-action_type': '', 'steps-0-mode': 'auto',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Add at least one action')
        self.assertFalse(Automation.objects.filter(name='Empty').exists())


class ToggleDeleteTest(AutomationViewBase):
    def test_toggle_refuses_invalid_automation(self):
        a = self.make()  # no steps -> invalid
        response = self.client.post(reverse('core:automation_toggle', args=[a.pk]))
        self.assertEqual(response.status_code, 302)
        a.refresh_from_db()
        self.assertFalse(a.enabled)
        self.add_summary_step(a)
        self.client.post(reverse('core:automation_toggle', args=[a.pk]))
        a.refresh_from_db()
        self.assertTrue(a.enabled)
        self.client.post(reverse('core:automation_toggle', args=[a.pk]))
        a.refresh_from_db()
        self.assertFalse(a.enabled)

    def test_owner_lock_takes_no_key_update_locks(self):
        # FOR NO KEY UPDATE does not conflict with the FOR KEY SHARE lock that an
        # insert referencing the user row (AuditEvent, auditlog entry) takes.
        from unittest.mock import patch
        from django.db.models.query import QuerySet
        from core.automation_views import _lock_owner_automations
        self.make()
        calls = []
        real = QuerySet.select_for_update

        def recording(qs, *args, **kwargs):
            calls.append((qs.model.__name__, args, kwargs))
            return real(qs, *args, **kwargs)

        with patch.object(QuerySet, 'select_for_update', recording):
            _lock_owner_automations(self.user)
        self.assertEqual([name for name, _a, _k in calls], ['User', 'Automation'])
        for _name, args, kwargs in calls:
            self.assertEqual(args, ())
            self.assertIs(kwargs.get('no_key'), True)

    def test_toggle_takes_the_owner_lock(self):
        from unittest.mock import patch
        a = self.make()
        self.add_summary_step(a)
        with patch('core.automation_views._lock_owner_automations') as lock:
            self.client.post(reverse('core:automation_toggle', args=[a.pk]))
        lock.assert_called_once()
        self.assertEqual(lock.call_args.args[0].pk, self.user.pk)

    def test_delete_removes_automation_logs_and_cleans_orphan_tags(self):
        a = self.make(name='Gone', condition_tag_required=True)
        self.add_summary_step(a)
        lonely = Tag.objects.create(name='lonely', owner=self.user)
        shared = Tag.objects.create(name='shared', owner=self.user)
        a.condition_tags.set([lonely, shared])
        keeper = self.make(name='Keeper', enabled=True, condition_tag_required=True)
        self.add_summary_step(keeper)
        keeper.condition_tags.set([shared])
        response = self.client.post(reverse('core:automation_delete', args=[a.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Automation.objects.filter(pk=a.pk).exists())
        self.assertFalse(Tag.objects.filter(pk=lonely.pk).exists())
        self.assertTrue(Tag.objects.filter(pk=shared.pk).exists())
        keeper.refresh_from_db()
        self.assertTrue(keeper.enabled)
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.AUTOMATION_DELETED)
        self.assertEqual(event.details, {'automation_id': str(a.pk), 'name': 'Gone'})


class EditorRenderTest(AutomationViewBase):
    def test_disabled_options_show_reason(self):
        self.site.cloud_summarization_enabled = False
        self.site.automation_external_channels = []
        self.site.save()
        response = self.client.get(self.create_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cloud summarization is not enabled')
        self.assertContains(response, 'Email delivery of automation results is not enabled')
        self.assertContains(response, 'owner@example.com')

    def test_settings_page_links_to_automations(self):
        for enabled in (True, False):
            self.site.automations_enabled = enabled
            self.site.save()
            response = self.client.get(reverse('core:user_settings'))
            self.assertContains(response, reverse('core:automation_list'))

    def test_list_shows_description_and_invalid_warning(self):
        a = self.make(name='Meetings', condition_tag_required=True)
        tag = Tag.objects.create(name='business meeting', owner=self.user)
        a.condition_tags.set([tag])
        self.add_summary_step(a)
        AutomationStep.objects.create(automation=a, order=1, action_type='send_email')
        self.make(name='Broken')
        response = self.client.get(reverse('core:automation_list'))
        self.assertContains(response, 'business meeting')
        self.assertContains(response, 'Quick review')
        self.assertContains(response, 'The automation has no steps.')

    def test_runs_partial_lists_only_own_runs(self):
        a = self.make(name='Mine')
        self.add_summary_step(a)
        media = MediaFile.objects.create(
            owner=self.user, original_filename='Porada_Q4.m4a', file_size=1, mime_type='audio/mp4')
        t = Transcription.objects.create(
            owner=self.user, media_file=media, status=Transcription.Status.COMPLETED)
        AutomationRun.objects.create(
            automation=a, transcription=t, status=AutomationRun.Status.FAILED,
            step_results=[{'order': 0, 'action_type': 'create_summary', 'status': 'failed',
                           'error': 'Ollama unavailable', 'output_ref': {'secret': 'RAWDATA'}}])
        foreign = self.make(owner=self.other, name='Theirs')
        foreign_media = MediaFile.objects.create(
            owner=self.other, original_filename='Foreign_secret.m4a', file_size=1, mime_type='audio/mp4')
        ft = Transcription.objects.create(
            owner=self.other, media_file=foreign_media, status=Transcription.Status.COMPLETED)
        AutomationRun.objects.create(automation=foreign, transcription=ft)
        response = self.client.get(self.edit_url(a))
        self.assertContains(response, 'Porada_Q4.m4a')
        self.assertContains(response, 'Ollama unavailable')
        self.assertContains(response, reverse('core:transcription_detail', args=[t.pk]))
        self.assertNotContains(response, 'Foreign_secret.m4a')
        self.assertNotContains(response, 'RAWDATA')


class IncompleteTranscriptNoteTest(AutomationViewBase):
    def make_run(self, a, name, **fields):
        media = MediaFile.objects.create(
            owner=self.user, original_filename=name, file_size=1, mime_type='audio/mp4')
        t = Transcription.objects.create(
            owner=self.user, media_file=media, status=Transcription.Status.COMPLETED)
        return AutomationRun.objects.create(
            automation=a, transcription=t, status=AutomationRun.Status.COMPLETED, **fields)

    def test_history_shows_note_with_numbers(self):
        a = self.make(name='Mine')
        self.add_summary_step(a)
        self.make_run(a, 'partial.m4a', transcript_incomplete=True,
                      transcript_failed_chunks=2, transcript_total_chunks=5)
        response = self.client.get(self.edit_url(a))
        self.assertContains(response, 'Ran on an incomplete transcript (2 of 5 parts failed)')

    def test_history_note_without_total(self):
        a = self.make(name='Mine')
        self.add_summary_step(a)
        self.make_run(a, 'partial.m4a', transcript_incomplete=True)
        response = self.client.get(self.edit_url(a))
        self.assertContains(response, 'Ran on an incomplete transcript')
        self.assertNotContains(response, 'parts failed')

    def test_history_no_note_for_complete_run(self):
        a = self.make(name='Mine')
        self.add_summary_step(a)
        self.make_run(a, 'full.m4a')
        response = self.client.get(self.edit_url(a))
        self.assertContains(response, 'full.m4a')
        self.assertNotContains(response, 'incomplete transcript')


class InputHardeningTest(AutomationViewBase):
    def test_nul_stripped_from_tags_and_name(self):
        response = self.client.post(self.create_url(), self.post_data(
            name='Meet\x00ings', tags='bus\x00iness, \x00'))
        self.assertEqual(response.status_code, 302)
        automation = Automation.objects.get(owner=self.user)
        self.assertEqual(automation.name, 'Meetings')
        self.assertEqual(list(automation.condition_tags.values_list('name', flat=True)),
                         ['business'])

    def test_name_of_only_nul_characters_rejected(self):
        response = self.client.post(self.create_url(), self.post_data(name='\x00 \x00'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please enter a name.')
        self.assertFalse(Automation.objects.filter(owner=self.user).exists())

    def test_more_than_20_condition_tags_rejected(self):
        tags = ', '.join(f'tag{i}' for i in range(21))
        response = self.client.post(self.create_url(), self.post_data(tags=tags))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'at most 20 tags')
        self.assertFalse(Automation.objects.filter(owner=self.user).exists())
        self.assertFalse(Tag.objects.filter(owner=self.user).exists())

    def test_20_condition_tags_allowed(self):
        tags = ', '.join(f'tag{i}' for i in range(20))
        response = self.client.post(self.create_url(), self.post_data(tags=tags))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Automation.objects.get(owner=self.user).condition_tags.count(), 20)

    def test_shared_tag_normalization(self):
        from core.utils import normalize_tag_name
        self.assertEqual(normalize_tag_name('  Bu\x00SINESS  '), 'business')
        self.assertEqual(normalize_tag_name('x' * 60), 'x' * 50)
        self.assertEqual(normalize_tag_name(None), '')


class AuditlogTrailTest(AutomationViewBase):
    def test_edit_records_create_entries_for_new_steps(self):
        from auditlog.models import LogEntry
        from django.contrib.contenttypes.models import ContentType
        a = self.make(name='Old')
        self.add_summary_step(a)
        response = self.client.post(self.edit_url(a), self.post_data(name='Old'))
        self.assertEqual(response.status_code, 302)
        step_ct = ContentType.objects.get_for_model(AutomationStep)
        new_ids = {str(pk) for pk in a.steps.values_list('pk', flat=True)}
        self.assertEqual(len(new_ids), 2)
        created = set(LogEntry.objects.filter(
            content_type=step_ct, action=LogEntry.Action.CREATE,
            object_pk__in=new_ids).values_list('object_pk', flat=True))
        self.assertEqual(created, new_ids)

    def test_run_lifecycle_writes_no_auditlog_entry(self):
        from auditlog.models import LogEntry
        from django.contrib.contenttypes.models import ContentType
        from core.automations import engine
        a = self.make(name='A')
        self.add_summary_step(a)
        t = Transcription.objects.create(
            owner=self.user, status=Transcription.Status.COMPLETED, text='x')
        run = engine.start_run(a, t)
        engine.finish_run(run, AutomationRun.Status.COMPLETED)
        run_ct = ContentType.objects.get_for_model(AutomationRun)
        self.assertFalse(LogEntry.objects.filter(content_type=run_ct).exists())


class DisabledNoticeTest(AutomationViewBase):
    def test_notice_says_delete_still_works(self):
        self.site.automations_enabled = False
        self.site.save()
        from django.utils import translation
        with translation.override('en'):
            url = reverse('core:automation_list')
        response = self.client.get(url)
        self.assertContains(response, 'but you can still delete them')
        self.assertNotContains(response, 'cannot be changed')

    def test_notice_in_czech(self):
        self.site.automations_enabled = False
        self.site.save()
        self.user.profile.language = 'cs'
        self.user.profile.save()
        from django.utils import translation
        with translation.override('cs'):
            url = reverse('core:automation_list')
        response = self.client.get(url)
        self.assertContains(response, 'Smazat je ale m\u016f\u017eete.')


class LockedStepServerRuleTest(AutomationViewBase):
    """A posted step of an unavailable action follows the editor lock."""

    def lock(self, channel):
        self.site.automation_external_channels = [
            c for c in ('email', 'email_notification') if c != channel]
        self.site.save()

    def post(self, url, action):
        return self.client.post(url, {
            'name': 'Locked', 'trigger_type': 'transcription_completed', 'tag_mode': 'any',
            'steps-0-action_type': 'create_summary',
            'steps-0-summary_template': str(self.template.pk),
            'steps-0-mode': 'auto',
            'steps-1-action_type': action,
        })

    def test_new_locked_step_cannot_be_added(self):
        for action, channel in (('send_email', 'email'),
                                ('send_notification', 'email_notification')):
            with self.subTest(action=action):
                self.site.automation_external_channels = ['email', 'email_notification']
                self.site.save()
                self.lock(channel)
                response = self.post(self.create_url(), action)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'This action is not available')
                self.assertFalse(Automation.objects.filter(name='Locked').exists())

    def test_adding_a_locked_step_to_an_existing_automation_is_refused(self):
        a = self.make(name='Old')
        self.add_summary_step(a)
        self.lock('email_notification')
        response = self.post(self.edit_url(a), 'send_notification')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(a.steps.count(), 1)

    def test_existing_locked_step_survives_an_unchanged_save(self):
        for action, channel in (('send_email', 'email'),
                                ('send_notification', 'email_notification')):
            with self.subTest(action=action):
                a = self.make(name='Keep ' + action)
                self.add_summary_step(a)
                AutomationStep.objects.create(automation=a, order=1, action_type=action)
                self.lock(channel)
                response = self.post(self.edit_url(a), action)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    list(a.steps.order_by('order').values_list('action_type', flat=True)),
                    ['create_summary', action])

    def test_available_step_can_be_added(self):
        response = self.post(self.create_url(), 'send_notification')
        self.assertEqual(response.status_code, 302)

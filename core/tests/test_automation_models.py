"""Automation models, site settings, signals and tag orphan protection."""
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import AuditEvent
from core.models import (
    Automation, AutomationRun, AutomationStep, MediaFile, SiteSettings,
    SummaryTemplate, Tag, Transcription,
)


class AutomationBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('auto', 'auto@example.com', 'pw')
        self.media = MediaFile.objects.create(
            owner=self.user, original_filename='a.wav', file_size=10, duration_seconds=5)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=self.media,
            status=Transcription.Status.COMPLETED, language='cs')
        self.tag_a = Tag.objects.create(name='a', owner=self.user)
        self.tag_b = Tag.objects.create(name='b', owner=self.user)
        self.tag_c = Tag.objects.create(name='c', owner=self.user)

    def make(self, **kw):
        kw.setdefault('name', 'auto1')
        kw.setdefault('trigger_type', Automation.Trigger.TRANSCRIPTION_COMPLETED)
        return Automation.objects.create(owner=self.user, **kw)

    def make_template(self):
        return SummaryTemplate.objects.create(name='tpl', prompt='x')


class MatchesTest(AutomationBase):
    def test_matches_no_conditions(self):
        self.assertTrue(self.make().matches(self.t, 'upload'))

    def test_matches_tag_any(self):
        a = self.make(condition_tag_required=True, condition_tag_mode='any')
        a.condition_tags.set([self.tag_a, self.tag_b])
        self.t.tags.add(self.tag_b)
        self.assertTrue(a.matches(self.t, 'upload'))
        self.t.tags.set([self.tag_c])
        self.assertFalse(a.matches(self.t, 'upload'))

    def test_matches_tag_all(self):
        a = self.make(condition_tag_required=True, condition_tag_mode='all')
        a.condition_tags.set([self.tag_a, self.tag_b])
        self.t.tags.set([self.tag_a])
        self.assertFalse(a.matches(self.t, 'upload'))
        self.t.tags.set([self.tag_a, self.tag_b])
        self.assertTrue(a.matches(self.t, 'upload'))

    def test_matches_source(self):
        a = self.make(condition_sources=['recording'])
        self.assertFalse(a.matches(self.t, 'upload'))
        self.assertFalse(a.matches(self.t, ''))
        self.assertTrue(a.matches(self.t, 'recording'))

    def test_matches_fails_when_required_tags_all_deleted(self):
        a = self.make(condition_tag_required=True)
        a.condition_tags.set([self.tag_a])
        self.tag_a.delete()
        self.assertFalse(a.matches(self.t, 'upload'))

    def test_all_mode_tag_delete_disables_automation_whose_condition_shrinks(self):
        a = self.make(condition_tag_required=True, condition_tag_mode='all', enabled=True)
        a.condition_tags.set([self.tag_a, self.tag_b])
        untouched = self.make(name='other', condition_tag_required=True, enabled=True)
        untouched.condition_tags.set([self.tag_c])
        self.tag_b.delete()
        a.refresh_from_db()
        untouched.refresh_from_db()
        # The condition shrank to [a]; it must not keep running silently on it.
        self.assertFalse(a.enabled)
        self.assertTrue(untouched.enabled)
        # matches() itself evaluates the remaining tags; the disable is what stops it.
        self.t.tags.set([self.tag_a])
        self.assertTrue(a.matches(self.t, 'upload'))

    def test_any_mode_tag_delete_disables_automation(self):
        a = self.make(condition_tag_required=True, condition_tag_mode='any', enabled=True)
        a.condition_tags.set([self.tag_a, self.tag_b])
        self.tag_a.delete()
        a.refresh_from_db()
        self.assertFalse(a.enabled)


class RunConstraintTest(AutomationBase):
    def test_unique_run_per_automation_and_transcription(self):
        a = self.make()
        AutomationRun.objects.create(automation=a, transcription=self.t)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AutomationRun.objects.create(automation=a, transcription=self.t)


class InvalidReasonTest(AutomationBase):
    def test_no_steps(self):
        self.assertTrue(self.make().get_invalid_reason())

    def test_valid(self):
        a = self.make()
        AutomationStep.objects.create(
            automation=a, order=0, action_type='create_summary', summary_template=self.make_template())
        self.assertEqual(a.get_invalid_reason(), '')

    def test_template_delete_makes_automation_invalid(self):
        a = self.make()
        tpl = self.make_template()
        AutomationStep.objects.create(
            automation=a, order=0, action_type='create_summary', summary_template=tpl)
        self.assertEqual(a.get_invalid_reason(), '')
        tpl.delete()
        self.assertTrue(a.get_invalid_reason())

    def test_reason_names_the_broken_step(self):
        a = self.make()
        tpl = self.make_template()
        AutomationStep.objects.create(
            automation=a, order=0, action_type='create_summary', summary_template=tpl)
        AutomationStep.objects.create(
            automation=a, order=1, action_type='create_summary', summary_template=None)
        self.assertEqual(str(a.get_invalid_reason()),
                         'Step 2: the summary template was deleted.')

    def test_unknown_step_reason_names_the_step(self):
        a = self.make()
        AutomationStep.objects.create(automation=a, order=0, action_type='noop')
        self.assertEqual(str(a.get_invalid_reason()), 'Step 1: unknown step type.')

    def test_step_reason_in_czech(self):
        from django.utils import translation
        a = self.make()
        AutomationStep.objects.create(
            automation=a, order=0, action_type='create_summary', summary_template=None)
        with translation.override('cs'):
            self.assertEqual(str(a.get_invalid_reason()),
                             'Krok 1: \u0161ablona sumarizace byla smaz\u00e1na.')

    def test_non_step_reason_unchanged(self):
        self.assertEqual(str(self.make().get_invalid_reason()), 'The automation has no steps.')

    def test_chained_without_source_is_invalid(self):
        a = self.make(trigger_type=Automation.Trigger.AUTOMATION_COMPLETED)
        AutomationStep.objects.create(automation=a, order=0, action_type='noop')
        self.assertTrue(a.get_invalid_reason())


class SignalsTest(AutomationBase):
    def test_deleting_template_disables_automation(self):
        a = self.make(enabled=True)
        tpl = self.make_template()
        AutomationStep.objects.create(
            automation=a, order=0, action_type='create_summary', summary_template=tpl)
        tpl.delete()
        a.refresh_from_db()
        self.assertFalse(a.enabled)

    def test_deleting_source_automation_disables_chained_one(self):
        src = self.make(name='src')
        chained = self.make(
            name='chained', enabled=True,
            trigger_type=Automation.Trigger.AUTOMATION_COMPLETED, trigger_automation=src)
        src.delete()
        chained.refresh_from_db()
        self.assertFalse(chained.enabled)

    def test_unrelated_automation_stays_enabled(self):
        a = self.make(enabled=True)
        AutomationStep.objects.create(automation=a, order=0, action_type='noop')
        self.make_template().delete()
        a.refresh_from_db()
        self.assertTrue(a.enabled)


class TagOrphanTest(AutomationBase):
    def _remove(self, tag):
        self.client.force_login(self.user)
        return self.client.post(
            reverse('core:transcription_remove_tag', args=[self.t.pk]), {'tag_id': str(tag.pk)})

    def test_tag_used_by_automation_survives_orphan_cleanup(self):
        a = self.make(condition_tag_required=True)
        a.condition_tags.set([self.tag_a])
        self.t.tags.add(self.tag_a)
        self._remove(self.tag_a)
        self.assertTrue(Tag.objects.filter(pk=self.tag_a.pk).exists())

    def test_unused_tag_is_deleted(self):
        self.t.tags.add(self.tag_c)
        self._remove(self.tag_c)
        self.assertFalse(Tag.objects.filter(pk=self.tag_c.pk).exists())

    def test_is_orphan(self):
        self.assertTrue(self.tag_a.is_orphan())
        self.t.tags.add(self.tag_a)
        self.assertFalse(self.tag_a.is_orphan())


class SiteSettingsTest(TestCase):
    def test_site_settings_defaults(self):
        s = SiteSettings.get()
        self.assertIs(s.automations_enabled, False)
        self.assertEqual(s.automation_external_channels, [])
        self.assertEqual(s.automation_summaries_per_hour, 20)

    def test_channel_enabled(self):
        s = SiteSettings.get()
        s.automation_external_channels = ['email']
        self.assertTrue(s.is_automation_channel_enabled('email'))
        self.assertFalse(s.is_automation_channel_enabled('webhook'))

    def test_audit_event_types(self):
        self.assertEqual(AuditEvent.EventType.AUTOMATION_EXTERNAL_SEND.value,
                         'automation_external_send')
        self.assertLessEqual(len('automation_external_send'),
                             AuditEvent._meta.get_field('event_type').max_length)

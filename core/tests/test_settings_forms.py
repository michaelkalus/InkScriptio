"""One form per settings section: saving a section never touches another section's fields."""
from django.contrib.auth.models import User
from django.test import TestCase

from core.forms import GeneralSettingsForm, PrivacySettingsForm, TranscriptionSettingsForm
from core.models import SiteSettings, Transcription, UserProfile


class SettingsFormTestBase(TestCase):
    def setUp(self):
        self.site = SiteSettings.get()
        self.site.max_retention_files_days = 60
        self.site.save()
        self.user = User.objects.create_user('formuser', 'form@example.com', 'pw')
        self.profile = self.user.profile

    def _fresh(self):
        return UserProfile.objects.get(pk=self.profile.pk)

    def _save(self, form_class, data, instance=None):
        form = form_class(data=data, instance=instance or self._fresh(), site_settings=self.site)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        return self._fresh()


class GeneralSettingsFormTest(SettingsFormTestBase):
    def test_general_form_has_notifications_when_enabled(self):
        self.site.email_notifications_enabled = True
        self.site.save()
        form = GeneralSettingsForm(instance=self.profile, site_settings=self.site)
        self.assertEqual(set(form.fields), {'language', 'email_notifications'})

    def test_general_form_drops_notifications_when_disabled_globally(self):
        self.site.email_notifications_enabled = False
        self.site.save()
        UserProfile.objects.filter(pk=self.profile.pk).update(email_notifications=True)
        form = GeneralSettingsForm(instance=self._fresh(), site_settings=self.site)
        self.assertNotIn('email_notifications', form.fields)
        profile = self._save(GeneralSettingsForm, {'language': ''})
        self.assertTrue(profile.email_notifications)


class TranscriptionSettingsFormTest(SettingsFormTestBase):
    def test_transcription_save_keeps_other_sections(self):
        UserProfile.objects.filter(pk=self.profile.pk).update(
            email_notifications=True, secure_mode_summarization_user=True,
            retention_files_days=10, delete_file_after_transcription=True,
        )
        profile = self._save(TranscriptionSettingsForm, {'default_strategy': '', 'default_model': ''})
        self.assertTrue(profile.email_notifications)
        self.assertTrue(profile.secure_mode_summarization_user)
        self.assertEqual(profile.retention_files_days, 10)
        self.assertFalse(profile.delete_file_after_transcription)

    def test_transcription_strategy_removed_under_global_secure_mode(self):
        self.site.secure_mode_transcription = True
        self.site.save()
        UserProfile.objects.filter(pk=self.profile.pk).update(
            default_strategy=Transcription.Strategy.CLOUD)
        form = TranscriptionSettingsForm(instance=self._fresh(), site_settings=self.site)
        self.assertNotIn('default_strategy', form.fields)
        profile = self._save(TranscriptionSettingsForm, {'default_model': ''})
        self.assertEqual(profile.default_strategy, Transcription.Strategy.CLOUD)


class PrivacySettingsFormTest(SettingsFormTestBase):
    def test_privacy_enforced_checkbox_not_flipped(self):
        UserProfile.objects.filter(pk=self.profile.pk).update(
            secure_mode_summarization_enforced=True, secure_mode_summarization_user=True)
        profile = self._save(PrivacySettingsForm, {})
        self.assertTrue(profile.secure_mode_summarization_user)

    def test_privacy_retention_above_cap_invalid(self):
        form = PrivacySettingsForm(data={'retention_files_days': 90}, instance=self._fresh(),
                                   site_settings=self.site)
        self.assertFalse(form.is_valid())
        self.assertIn('retention_files_days', form.errors)

    def test_stale_instance_does_not_overwrite_other_section(self):
        stale_a = self._fresh()
        stale_b = self._fresh()
        self._save(PrivacySettingsForm, {'retention_files_days': 5}, instance=stale_a)
        profile = self._save(GeneralSettingsForm, {'language': 'cs'}, instance=stale_b)
        self.assertEqual(profile.retention_files_days, 5)
        self.assertEqual(profile.language, 'cs')

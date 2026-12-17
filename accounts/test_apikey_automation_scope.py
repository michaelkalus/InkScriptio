from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import ApiKey
from core.forms import ApiKeyCreateForm
from core.models import SiteSettings


class AutomationScopeModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('au', 'au@example.com', 'pw')

    def test_create_key_automation_alone(self):
        key, _plain = ApiKey.create_key(self.user, 'hook', scopes=('automation',))
        self.assertEqual(key.scopes, ['automation'])
        self.assertTrue(key.has_scope('automation'))

    def test_automation_with_anything_else_raises(self):
        for other in ('upload', 'read'):
            with self.assertRaises(ValidationError):
                ApiKey.create_key(self.user, 'x', scopes=('automation', other))
        self.assertEqual(ApiKey.objects.count(), 0)

    def test_validate_scopes(self):
        self.assertEqual(ApiKey.validate_scopes(['read', 'upload']), ['read', 'upload'])
        for bad in ([], ['bogus'], ['automation', 'read']):
            with self.assertRaises(ValidationError):
                ApiKey.validate_scopes(bad)

    def test_validate_scopes_drops_duplicates(self):
        self.assertEqual(ApiKey.validate_scopes(['read', 'read']), ['read'])
        self.assertEqual(ApiKey.validate_scopes(['automation', 'automation']), ['automation'])
        self.assertEqual(ApiKey.validate_scopes(['upload', 'read', 'upload']), ['upload', 'read'])
        key, _plain = ApiKey.create_key(self.user, 'd', scopes=('automation', 'automation'))
        key.refresh_from_db()
        self.assertEqual(key.scopes, ['automation'])

    def test_clean_uses_validation(self):
        key = ApiKey(owner=self.user, name='k', key_prefix='ink_x', key_hash='h',
                     scopes=['automation', 'upload'])
        with self.assertRaises(ValidationError):
            key.clean()
        key.scopes = ['automation']
        key.clean()

    def test_effective_scope(self):
        accepted = ('read', 'automation')
        auto, _p = ApiKey.create_key(self.user, 'a', scopes=('automation',))
        read, _p = ApiKey.create_key(self.user, 'r', scopes=('read',))
        up, _p = ApiKey.create_key(self.user, 'u', scopes=('upload',))
        self.assertEqual(auto.effective_scope(accepted), 'automation')
        self.assertEqual(read.effective_scope(accepted), 'read')
        self.assertIsNone(up.effective_scope(accepted))


class AutomationScopeUserFormTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.api_enabled = True
        site.save()
        self.user = User.objects.create_user('uf', 'uf@example.com', 'pw')

    def test_form_does_not_offer_automation(self):
        form = ApiKeyCreateForm(user=self.user)
        values = [c[0] for c in form.fields['scopes'].choices]
        self.assertNotIn('automation', values)
        self.assertIn('upload', values)

    def test_hand_posted_automation_is_form_error(self):
        form = ApiKeyCreateForm({'name': 'k', 'scopes': ['automation']}, user=self.user)
        self.assertFalse(form.is_valid())

    def test_hand_posted_automation_creates_no_key(self):
        self.client.login(username='uf', password='pw')
        self.client.post(reverse('core:api_key_create'),
                         {'name': 'k', 'scopes': ['automation']})
        self.assertEqual(ApiKey.objects.count(), 0)
        # positive control: the same POST with an allowed scope does create a key,
        # so the refusal above comes from the scope rule
        self.client.post(reverse('core:api_key_create'),
                         {'name': 'k', 'scopes': ['upload']})
        self.assertEqual(ApiKey.objects.filter(owner=self.user, scopes=['upload']).count(), 1)


class AutomationScopeAdminFormTest(TestCase):
    def test_admin_form_offers_and_enforces(self):
        from accounts.admin import ApiKeyAdminForm
        user = User.objects.create_user('ad', 'ad@example.com', 'pw')
        values = [c[0] for c in ApiKeyAdminForm().fields['scopes'].choices]
        self.assertIn('automation', values)
        base = {'owner': user.pk, 'name': 'k', 'is_active': 'on',
                'key_prefix': 'ink_x', 'key_hash': 'h'}
        bad = ApiKeyAdminForm({**base, 'scopes': ['automation', 'read']})
        self.assertFalse(bad.is_valid())
        good = ApiKeyAdminForm({**base, 'scopes': ['automation']})
        self.assertTrue(good.is_valid(), good.errors)

import os
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase

from accounts.models import ApiKey
from core.models import SiteSettings

User = get_user_model()


class ApiV1ModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('u', password='x')

    def test_new_key_defaults_to_upload_scope(self):
        self.assertEqual(ApiKey.create_key(self.user, 'x')[0].scopes, ['upload'])

    def test_create_key_with_scopes(self):
        key = ApiKey.create_key(self.user, 'x', scopes=['read'])[0]
        self.assertTrue(key.has_scope('read'))
        self.assertFalse(key.has_scope('upload'))

    def test_api_enabled_default_false(self):
        self.assertIs(SiteSettings.get().api_enabled, False)


class ApiV1MigrationTests(TransactionTestCase):
    before = [('accounts', '0017_ownership_transfer'), ('core', '0067_sharing_groups')]
    after = [('accounts', '0018_apikey_scopes_auditevent_types'), ('core', '0068_api_v1')]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def tearDown(self):
        MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def _user_key(self, apps, active_owner=True, key_active=True):
        U = apps.get_model('auth', 'User')
        K = apps.get_model('accounts', 'ApiKey')
        u = U.objects.create(username='mig', is_active=active_owner)
        return K.objects.create(owner=u, name='k', key_prefix='ink_abcdefgh', key_hash='h' * 64,
                                is_active=key_active)

    def test_backfill_enables_api_when_active_key_with_active_owner(self):
        apps = self.migrate(self.before)
        self._user_key(apps)
        apps = self.migrate(self.after)
        self.assertTrue(apps.get_model('core', 'SiteSettings').objects.get(pk=1).api_enabled)

    def test_backfill_ignores_key_of_inactive_owner(self):
        apps = self.migrate(self.before)
        self._user_key(apps, active_owner=False)
        apps = self.migrate(self.after)
        site = apps.get_model('core', 'SiteSettings').objects.filter(pk=1).first()
        self.assertFalse(site is not None and site.api_enabled)

    def test_backfill_creates_singleton_when_missing(self):
        apps = self.migrate(self.before)
        apps.get_model('core', 'SiteSettings').objects.all().delete()
        self._user_key(apps)
        env = {'OLLAMA_BASE_URL': 'http://ollama.test:11434/v1',
               'OLLAMA_MODEL': 'env-model', 'OLLAMA_MODEL_LARGE': 'env-model-large'}
        with mock.patch.dict(os.environ, env):
            apps = self.migrate(self.after)
        site = apps.get_model('core', 'SiteSettings').objects.get(pk=1)
        self.assertTrue(site.api_enabled)
        self.assertEqual(site.ollama_base_url, 'http://ollama.test:11434/v1')
        self.assertEqual(site.ollama_model, 'env-model')
        self.assertEqual(site.ollama_model_large, 'env-model-large')

    def test_backfill_creates_no_singleton_without_eligible_key(self):
        apps = self.migrate(self.before)
        apps.get_model('core', 'SiteSettings').objects.all().delete()
        self._user_key(apps, key_active=False)
        apps = self.migrate(self.after)
        self.assertFalse(apps.get_model('core', 'SiteSettings').objects.exists())

    def test_backfill_keeps_existing_singleton_fields(self):
        apps = self.migrate(self.before)
        S = apps.get_model('core', 'SiteSettings')
        S.objects.all().delete()
        S.objects.create(pk=1, ollama_model='kept')
        self._user_key(apps)
        apps = self.migrate(self.after)
        site = apps.get_model('core', 'SiteSettings').objects.get(pk=1)
        self.assertTrue(site.api_enabled)
        self.assertEqual(site.ollama_model, 'kept')

    def test_existing_keys_get_upload_scope_and_keep_hash(self):
        apps = self.migrate(self.before)
        self._user_key(apps)
        apps = self.migrate(self.after)
        k = apps.get_model('accounts', 'ApiKey').objects.get()
        self.assertEqual(k.scopes, ['upload'])
        self.assertEqual(k.key_hash, 'h' * 64)

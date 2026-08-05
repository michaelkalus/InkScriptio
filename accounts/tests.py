import hashlib

from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import ApiKey, AuditEvent


class ApiKeyModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('apiuser', 'api@example.com', 'pw')

    def test_create_key_returns_instance_and_plaintext(self):
        key, plaintext = ApiKey.create_key(self.user, 'AI Noter')
        self.assertTrue(plaintext.startswith('ink_'))
        self.assertGreater(len(plaintext), 30)
        self.assertEqual(key.owner, self.user)
        self.assertEqual(key.name, 'AI Noter')
        self.assertTrue(key.is_active)
        self.assertIsNone(key.last_used_at)

    def test_plaintext_is_never_stored(self):
        key, plaintext = ApiKey.create_key(self.user, 'k')
        self.assertNotEqual(key.key_hash, plaintext)
        self.assertNotIn(plaintext, key.key_hash)
        self.assertEqual(key.key_hash, hashlib.sha256(plaintext.encode()).hexdigest())
        self.assertEqual(key.key_prefix, plaintext[:12])

    def test_hash_lookup_finds_key(self):
        key, plaintext = ApiKey.create_key(self.user, 'k')
        found = ApiKey.objects.get(key_hash=ApiKey.hash_key(plaintext))
        self.assertEqual(found.pk, key.pk)

    def test_keys_are_unique(self):
        _, p1 = ApiKey.create_key(self.user, 'a')
        _, p2 = ApiKey.create_key(self.user, 'b')
        self.assertNotEqual(p1, p2)

    def test_new_audit_event_types_exist(self):
        self.assertEqual(AuditEvent.EventType.API_KEY_CREATED, 'api_key_created')
        self.assertEqual(AuditEvent.EventType.API_KEY_REVOKED, 'api_key_revoked')
        self.assertEqual(AuditEvent.EventType.API_UPLOAD, 'api_upload')
        self.assertEqual(AuditEvent.EventType.API_AUTH_FAILED, 'api_auth_failed')

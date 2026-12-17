"""Who may create an `automation` API key (spec 5.9).

The administrator always may; a user only while the site switch
`automation_keys_self_service` is on and the user is not in summarization
secure mode. The switch is checked on the server when the form is validated.
"""
import re
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from accounts.admin import ApiKeyAdminForm
from accounts.models import ApiKey, AuditEvent
from core.forms import ApiKeyCreateForm
from core.models import Automation, AutomationStep, SiteSettings, WebhookEndpoint
from core.tests.test_api_v1_automation_scope import AutomationScopeTestCase

ADD_URL = '/en/admin/accounts/apikey/add/'
LIST_URL = '/en/admin/accounts/apikey/'
TOKEN_RE = re.compile(r'ink_[A-Za-z0-9_-]{30,}')


def _offered(form):
    return [value for value, _label in form.fields['scopes'].choices]


class UserKeyRulesTest(TestCase):
    def setUp(self):
        self.site = SiteSettings.get()
        self.site.api_enabled = True
        self.site.save()
        self.user = User.objects.create_user('ku', 'ku@example.com', 'pw')
        self.client.login(username='ku', password='pw')

    def set_self_service(self, value):
        self.site.automation_keys_self_service = value
        self.site.save()

    def create(self, scopes, name='scenario'):
        return self.client.post(reverse('core:api_key_create'),
                                {'name': name, 'scopes': scopes})

    def page(self):
        return self.client.get(reverse('core:settings_api_keys'))

    def test_form_hides_scope_when_self_service_off(self):
        self.assertFalse(SiteSettings.get().automation_keys_self_service)
        self.assertNotIn('automation', _offered(ApiKeyCreateForm(user=self.user)))
        resp = self.page()
        self.assertNotContains(resp, 'value="automation"')
        self.assertContains(resp, 'value="upload"')

    def test_hand_posted_scope_refused_when_off(self):
        self.create(['automation'])
        self.assertEqual(ApiKey.objects.count(), 0)
        self.assertNotIn('new_api_key', self.client.session)
        # positive control: the same request with an allowed scope creates a key
        self.create(['upload'])
        self.assertEqual(ApiKey.objects.count(), 1)
        # the form itself refuses it, not only the rendered page
        form = ApiKeyCreateForm({'name': 'k', 'scopes': ['automation']}, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn('scopes', form.errors)

    def test_user_creates_automation_key_when_on(self):
        self.set_self_service(True)
        self.assertIn('automation', _offered(ApiKeyCreateForm(user=self.user)))
        self.assertContains(self.page(), 'value="automation"')
        self.create(['automation'])
        key = ApiKey.objects.get(owner=self.user)
        self.assertEqual(key.scopes, ['automation'])
        self.assertTrue(key.is_active)
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.API_KEY_CREATED)
        self.assertEqual(event.details['scopes'], ['automation'])
        self.assertNotIn('created_by_admin', event.details)
        # the plaintext is shown once on the page
        plaintext = self.client.session['new_api_key']
        self.assertContains(self.page(), plaintext)
        self.assertNotContains(self.page(), plaintext)

    def test_secure_mode_user_never_offered_scope(self):
        self.set_self_service(True)
        profile = self.user.profile
        profile.secure_mode_summarization_user = True
        profile.save()
        self.user.refresh_from_db()
        self.assertTrue(self.user.profile.is_summarization_secure)
        self.assertNotIn('automation', _offered(ApiKeyCreateForm(user=self.user)))
        self.assertNotContains(self.page(), 'value="automation"')
        self.create(['automation'])
        self.assertEqual(ApiKey.objects.count(), 0)
        # site-wide secure mode for summaries counts as well
        profile.secure_mode_summarization_user = False
        profile.save()
        self.site.secure_mode_summarization = True
        self.site.save()
        self.user.refresh_from_db()
        self.assertNotIn('automation', _offered(ApiKeyCreateForm(user=self.user)))
        self.create(['automation'])
        self.assertEqual(ApiKey.objects.count(), 0)

    def test_combination_refused_in_user_form_and_admin_form(self):
        self.set_self_service(True)
        for other in ('read', 'upload'):
            form = ApiKeyCreateForm({'name': 'k', 'scopes': ['automation', other]},
                                    user=self.user)
            self.assertFalse(form.is_valid())
            self.create(['automation', other])
        self.assertEqual(ApiKey.objects.count(), 0)
        base = {'owner': self.user.pk, 'name': 'k', 'is_active': 'on'}
        for other in ('read', 'upload'):
            self.assertFalse(ApiKeyAdminForm({**base, 'scopes': ['automation', other]}).is_valid())
        admin_user = User.objects.create_superuser('kadm', 'kadm@example.com', 'pw')
        self.client.force_login(admin_user)
        resp = self.client.post(ADD_URL, {**base, 'scopes': ['automation', 'read']})
        self.assertEqual(resp.status_code, 200)  # form shown again with the error
        self.assertEqual(ApiKey.objects.count(), 0)
        self.assertFalse(AuditEvent.objects.filter(
            event_type=AuditEvent.EventType.API_KEY_CREATED).exists())

    def test_hint_ask_admin_when_webhook_step_but_no_key(self):
        hint = 'ask your administrator'
        self.assertNotContains(self.page(), hint)  # no webhook step yet
        endpoint, _secret = WebhookEndpoint.create_for(
            self.user, 'Make', 'https://hooks.example.com/abc')
        automation = Automation.objects.create(
            owner=self.user, name='Hook',
            trigger_type=Automation.Trigger.TRANSCRIPTION_COMPLETED)
        AutomationStep.objects.create(automation=automation, order=0,
                                      action_type='send_webhook', webhook_endpoint=endpoint)
        self.assertContains(self.page(), hint)
        # self-service on: the scope is offered instead of the hint
        self.set_self_service(True)
        self.assertNotContains(self.page(), hint)
        self.set_self_service(False)
        # an active automation key (made by the admin) ends the hint
        key, _plain = ApiKey.create_key(self.user, 'scenario', scopes=['automation'])
        self.assertNotContains(self.page(), hint)
        # a revoked one does not count
        key.is_active = False
        key.save()
        self.assertContains(self.page(), hint)

    def test_user_sees_and_revokes_admin_made_key(self):
        admin_user = User.objects.create_superuser('kadm', 'kadm@example.com', 'pw')
        self.client.force_login(admin_user)
        self.client.post(ADD_URL, {'owner': self.user.pk, 'name': 'From admin',
                                   'scopes': ['automation'], 'is_active': 'on'})
        key = ApiKey.objects.get(owner=self.user)
        self.client.force_login(self.user)
        resp = self.page()
        self.assertContains(resp, 'From admin')
        self.assertContains(resp, key.key_prefix)
        self.assertContains(resp, reverse('core:api_key_revoke', args=[key.pk]))
        self.client.post(reverse('core:api_key_revoke', args=[key.pk]))
        key.refresh_from_db()
        self.assertFalse(key.is_active)


class SwitchOffKeepsKeysTest(AutomationScopeTestCase):
    def test_switching_off_keeps_existing_keys_working(self):
        self.site.automation_keys_self_service = True
        self.site.save()
        self.client.force_login(self.owner)
        self.client.post(reverse('core:api_key_create'),
                         {'name': 'mine', 'scopes': ['automation']})
        key = ApiKey.objects.get(owner=self.owner, name='mine')
        plaintext = self.client.session['new_api_key']
        self.client.logout()
        self.site.automation_keys_self_service = False
        self.site.save()
        self.announce()
        resp = self.client.get(f'/api/v1/transcriptions/{self.t.pk}',
                               HTTP_AUTHORIZATION=f'Bearer {plaintext}')
        self.assertEqual(resp.status_code, 200)
        key.refresh_from_db()
        self.assertTrue(key.is_active)


class AdminKeyRulesTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('kadm', 'kadm@example.com', 'pw')
        self.owner = User.objects.create_user('kown', 'kown@example.com', 'pw')
        self.client.force_login(self.admin)

    def add(self, scopes=('automation',), owner=None, **kwargs):
        return self.client.post(ADD_URL, {'owner': (owner or self.owner).pk, 'name': 'scenario',
                                          'scopes': list(scopes), 'is_active': 'on'}, **kwargs)

    def test_admin_create_writes_audit_with_admin_and_owner(self):
        resp = self.add(follow=True)
        key = ApiKey.objects.get(owner=self.owner)
        self.assertEqual(key.scopes, ['automation'])
        event = AuditEvent.objects.get(event_type=AuditEvent.EventType.API_KEY_CREATED)
        self.assertEqual(event.user, self.admin)
        self.assertEqual(event.details, {
            'key_id': str(key.pk), 'name': 'scenario', 'key_prefix': key.key_prefix,
            'scopes': ['automation'], 'owner_id': self.owner.pk, 'created_by_admin': True,
        })
        plaintext = TOKEN_RE.search(resp.content.decode()).group(0)
        self.assertEqual(ApiKey.hash_key(plaintext), key.key_hash)
        self.assertNotIn(plaintext, str(event.details))
        self.assertNotIn(plaintext, self.client.get(LIST_URL).content.decode())

    def test_admin_audit_failure_creates_no_key_and_shows_no_plaintext(self):
        from django.contrib import admin as django_admin
        from django.db import connection
        original_save = django_admin.ModelAdmin.save_model
        seen = {}

        def recording_save(model_admin, request, obj, form, change):
            # depth of the atomic block the key row is written in
            seen['save_depth'] = len(connection.atomic_blocks)
            return original_save(model_admin, request, obj, form, change)

        def failing_audit(*args, request=None, **kwargs):
            # The audit runs inside the same atomic block as the key row (moved
            # out of it, the depth would be one less), the row exists there
            # already, and the plaintext is not in the session yet.
            seen['audit_depth'] = len(connection.atomic_blocks)
            seen['row_exists'] = ApiKey.objects.filter(owner=self.owner).exists()
            seen['flash_set'] = 'new_api_key_admin' in request.session
            raise RuntimeError('db down')

        self.client.raise_request_exception = False
        with mock.patch.object(django_admin.ModelAdmin, 'save_model', recording_save), \
                mock.patch.object(AuditEvent, 'log', side_effect=failing_audit):
            resp = self.add()
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(seen['audit_depth'], seen['save_depth'])
        self.assertTrue(seen['row_exists'])
        self.assertFalse(seen['flash_set'])
        self.assertEqual(ApiKey.objects.count(), 0)
        self.assertNotIn('new_api_key_admin', self.client.session)
        self.assertIsNone(TOKEN_RE.search(self.client.get(LIST_URL).content.decode()))

    def test_admin_cannot_change_owner_or_scopes_of_existing_key(self):
        key, _plain = ApiKey.create_key(self.owner, 'scenario', scopes=['automation'])
        other = User.objects.create_user('koth', 'koth@example.com', 'pw')
        change_url = f'/en/admin/accounts/apikey/{key.pk}/change/'
        page = self.client.get(change_url).content.decode()
        self.assertNotIn('name="owner"', page)
        self.assertNotIn('name="scopes"', page)
        resp = self.client.post(change_url, {'owner': other.pk, 'name': 'renamed',
                                             'scopes': ['read', 'upload'], 'is_active': 'on'})
        self.assertEqual(resp.status_code, 302)
        key.refresh_from_db()
        self.assertEqual(key.name, 'renamed')
        self.assertEqual(key.owner, self.owner)
        self.assertEqual(key.scopes, ['automation'])
        # the add form still offers both
        add_page = self.client.get(ADD_URL).content.decode()
        self.assertIn('name="owner"', add_page)
        self.assertIn('value="automation"', add_page)
        # no other way on the admin page re-points a key: no list editing, no
        # "save as new", no bulk action but delete
        from django.contrib import admin
        model_admin = admin.site._registry[ApiKey]
        self.assertFalse(model_admin.list_editable)
        self.assertFalse(model_admin.save_as)
        request = mock.Mock(user=self.admin, GET={})
        self.assertEqual(set(model_admin.get_actions(request)), {'delete_selected'})
        # nothing else in the admin edits keys inline
        for registered in admin.site._registry.values():
            for inline in registered.inlines:
                self.assertIsNot(inline.model, ApiKey)
        # a forced save of the model admin keeps owner and scopes as stored
        key.owner = other
        key.scopes = ['read']
        model_admin.save_model(request, key, form=None, change=True)
        key.refresh_from_db()
        self.assertEqual(key.owner, self.owner)
        self.assertEqual(key.scopes, ['automation'])


class AdminKeyHardeningTest(TestCase):
    """Fixes after the whole-branch review: concurrent revocation, "Save and
    add another", secret locals in error reports, order of audit and flash."""

    def setUp(self):
        self.admin = User.objects.create_superuser('kadm', 'kadm@example.com', 'pw')
        self.owner = User.objects.create_user('kown', 'kown@example.com', 'pw')
        self.client.force_login(self.admin)

    def add(self, **extra):
        return self.client.post(ADD_URL, {'owner': self.owner.pk, 'name': 'scenario',
                                          'scopes': ['automation'], 'is_active': 'on',
                                          **extra})

    def form_as_loaded(self, change_url):
        """What the browser posts back for the change form as it was loaded:
        the editable fields and every hidden `initial-*` input on the page."""
        page = self.client.get(change_url).content.decode()
        posted = {name: value for name, value in re.findall(
            r'<input[^>]*name="(initial-[^"]+)"[^>]*value="([^"]*)"', page)}
        posted['name'] = re.search(r'<input[^>]*name="name"[^>]*value="([^"]*)"', page).group(1)
        checkbox = re.search(r'<input[^>]*name="is_active"[^>]*>', page).group(0)
        if 'checked' in checkbox:
            posted['is_active'] = 'on'
        return posted

    def test_rename_does_not_undo_concurrent_revocation(self):
        key, _plain = ApiKey.create_key(self.owner, 'scenario', scopes=['automation'])
        change_url = f'/en/admin/accounts/apikey/{key.pk}/change/'
        posted = self.form_as_loaded(change_url)
        self.assertEqual(posted['is_active'], 'on')
        posted['name'] = 'renamed'
        # meanwhile the owner revokes the key in Settings
        self.client.force_login(self.owner)
        self.client.post(reverse('core:api_key_revoke', args=[key.pk]))
        key.refresh_from_db()
        self.assertFalse(key.is_active)
        self.client.force_login(self.admin)
        resp = self.client.post(change_url, posted)
        self.assertEqual(resp.status_code, 302)
        key.refresh_from_db()
        self.assertEqual(key.name, 'renamed')
        self.assertFalse(key.is_active)

    def test_admin_can_still_revoke_and_unchanged_save_writes_nothing(self):
        key, _plain = ApiKey.create_key(self.owner, 'scenario', scopes=['automation'])
        change_url = f'/en/admin/accounts/apikey/{key.pk}/change/'
        posted = self.form_as_loaded(change_url)
        from auditlog.models import LogEntry
        before = LogEntry.objects.get_for_object(key).count()
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.post(change_url, posted).status_code, 302)
        self.assertFalse([q for q in ctx.captured_queries
                          if q['sql'].startswith('UPDATE "accounts_apikey"')])
        self.assertEqual(LogEntry.objects.get_for_object(key).count(), before)
        # unticking "is active" is a change and is saved
        posted.pop('is_active')
        self.assertEqual(self.client.post(change_url, posted).status_code, 302)
        key.refresh_from_db()
        self.assertFalse(key.is_active)

    def test_save_and_add_another_goes_to_the_key_shown_once(self):
        for button in ('_addanother', '_continue'):
            ApiKey.objects.all().delete()
            resp = self.add(**{button: '1'})
            self.assertEqual(resp.status_code, 302, button)
            self.assertEqual(resp['Location'], LIST_URL, button)
            key = ApiKey.objects.get(owner=self.owner)
            page = self.client.get(resp['Location']).content.decode()
            plaintext = TOKEN_RE.search(page).group(0)
            self.assertEqual(ApiKey.hash_key(plaintext), key.key_hash, button)
            self.assertNotIn(plaintext, self.client.get(LIST_URL).content.decode())

    def test_add_form_says_key_is_shown_once_on_the_list(self):
        page = self.client.get(ADD_URL).content.decode()
        self.assertIn('After saving, the key list shows the new key once', page)

    def test_admin_create_error_report_hides_plaintext(self):
        from django.contrib import admin as django_admin
        from accounts.test_apikey_automation_scope import _frame_variables
        from accounts import admin as accounts_admin
        secret = 'ink_' + 'A' * 43
        self.client.raise_request_exception = True
        with mock.patch.object(ApiKey, 'generate_plaintext', return_value=secret), \
                mock.patch.object(AuditEvent, 'log', side_effect=RuntimeError('db down')):
            try:
                self.add()
            except RuntimeError as exc:
                error = exc
            else:
                self.fail('no exception')
        self.assertIsNotNone(django_admin)
        variables = _frame_variables(error, 'save_model', accounts_admin.__file__, 'plaintext')
        self.assertIn('plaintext', variables)
        self.assertNotIn(secret, str(variables))

"""Admin side of the generic OIDC login: domain input, group validation,
warnings on save and the SSO diagnostic."""
import json
from unittest import mock

from django import forms
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.oidc_discovery import DiscoveryError
from core import diagnostics
from core.admin import SiteSettingsAdminForm
from core.admin_widgets import DomainListField
from core.models import SiteSettings

ISS = 'https://idp.example.com/realms/acme'
GOOGLE = 'https://accounts.google.com'


class DomainListFieldTest(TestCase):
    def test_clean_normalizes(self):
        field = DomainListField(required=False)
        self.assertEqual(field.clean(' Example.com, @acme.cz  example.com'), ['example.com', 'acme.cz'])
        self.assertEqual(field.clean(''), [])

    def test_clean_rejects_bad_entries(self):
        field = DomainListField(required=False)
        for bad in ('localhost', 'exa mple.c*m', 'a..cz', 'ok.cz, nodot', '-a.com', 'a-.com', 'a.-com', 'a.com-'):
            with self.assertRaises(forms.ValidationError, msg=bad):
                field.clean(bad)

    def test_prepare_value(self):
        field = DomainListField(required=False)
        self.assertEqual(field.prepare_value(['a.cz', 'b.cz']), 'a.cz, b.cz')
        self.assertEqual(field.prepare_value(None), '')


@override_settings(OIDC_ISSUER=ISS, OIDC_RP_CLIENT_ID='client', OIDC_RP_CLIENT_SECRET='secret')
class SiteSettingsAdminFormTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_superuser('root', 'root@example.com', 'pw')
        cls.site = SiteSettings.get()

    def setUp(self):
        self.client.force_login(self.admin_user)
        self.url = reverse('admin:core_sitesettings_change', args=[self.site.pk])

    def _post(self, **overrides):
        """POST the change form with the values the page itself renders."""
        form = SiteSettingsAdminForm(instance=SiteSettings.get())
        data = {}
        for name, field in form.fields.items():
            value = form[name].value()
            if value is None or value is False:
                continue
            if isinstance(value, (dict, list)) and not isinstance(field, (forms.MultipleChoiceField,)) \
                    and not hasattr(field, 'known_choices'):
                value = json.dumps(value)
            data[name] = value
        data.update(overrides)
        return self.client.post(self.url, data)

    def _messages(self, response):
        return [str(m) for m in get_messages(response.wsgi_request)]

    def test_domains_are_stored_normalized(self):
        response = self._post(sso_allowed_email_domains='Example.com')
        self.assertEqual(response.status_code, 302, getattr(response, 'context', None) and
                         response.context['adminform'].form.errors)
        self.site.refresh_from_db()
        self.assertEqual(self.site.sso_allowed_email_domains, ['example.com'])

    def test_groups_must_be_a_list_of_strings(self):
        for bad in ('"abc"', '{"a": 1}', '["a", 5]', '["a", " "]', '[" a "]', '["a "]'):
            response = self._post(sso_allowed_group_ids=bad)
            self.assertEqual(response.status_code, 200, bad)
            self.assertIn('sso_allowed_group_ids', response.context['adminform'].form.errors, bad)
            self.site.refresh_from_db()
            self.assertEqual(self.site.sso_allowed_group_ids, [], bad)
        response = self._post(sso_allowed_group_ids='["a"]')
        self.assertEqual(response.status_code, 302)
        self.site.refresh_from_db()
        self.assertEqual(self.site.sso_allowed_group_ids, ['a'])

    @override_settings(OIDC_ISSUER=GOOGLE)
    def test_shared_issuer_without_domains_warns(self):
        response = self._post(sso_enabled='on', sso_allowed_email_domains='')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(any('every organisation' in m for m in self._messages(response)))

    @override_settings(OIDC_ISSUER=GOOGLE)
    def test_shared_issuer_with_domains_does_not_warn(self):
        response = self._post(sso_enabled='on', sso_allowed_email_domains='example.com')
        self.assertEqual(response.status_code, 302)
        self.assertFalse(any('every organisation' in m for m in self._messages(response)))

    @override_settings(OIDC_RP_CLIENT_SECRET='')
    def test_missing_variables_are_named(self):
        response = self._post(sso_enabled='on')
        warning = next(m for m in self._messages(response) if 'not set' in m)
        self.assertIn('OIDC_CLIENT_SECRET', warning)
        self.assertNotIn('OIDC_ISSUER', warning)
        self.assertNotIn('AZURE_SSO_TENANT_ID', warning)


def metadata():
    return {'issuer': ISS, 'authorization_endpoint': ISS + '/auth', 'token_endpoint': ISS + '/token',
            'jwks_uri': ISS + '/certs', 'userinfo_endpoint': ISS + '/userinfo'}


@override_settings(OIDC_ISSUER=ISS, OIDC_RP_CLIENT_ID='client', OIDC_RP_CLIENT_SECRET='secret')
class SsoDiagnosticTest(TestCase):
    def setUp(self):
        site = SiteSettings.get()
        site.sso_enabled = True
        site.sso_allowed_group_ids = ['g']
        site.sso_allowed_email_domains = []
        site.save()
        self.meta = self.enterContext(mock.patch('core.diagnostics.get_provider_metadata', return_value=metadata()))
        self.get = self.enterContext(mock.patch('core.diagnostics.requests.get'))
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {'keys': [{}, {}]}

    @override_settings(OIDC_ISSUER='')
    def test_unconfigured(self):
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertIn('OIDC_ISSUER', result['message'])
        self.meta.assert_not_called()

    def test_discovery_failure_names_host_and_code(self):
        self.meta.side_effect = DiscoveryError('issuer_mismatch')
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertIn('issuer_mismatch', result['message'])
        self.assertIn('idp.example.com', result['message'])

    def test_success(self):
        result = diagnostics.test_sso()
        self.assertTrue(result['ok'], result['message'])
        self.assertIn('idp.example.com', result['message'])
        self.assertIn('2', result['message'])
        self.meta.assert_called_once_with(force=True)
        self.get.assert_called_once_with(ISS + '/certs', timeout=5, allow_redirects=False)

    def test_disabled_stays_ok(self):
        site = SiteSettings.get()
        site.sso_enabled = False
        site.save()
        result = diagnostics.test_sso()
        self.assertTrue(result['ok'])
        self.assertIn('disabled', result['message'])

    def test_jwks_failure_has_no_exception_body(self):
        self.get.side_effect = RuntimeError('secret-body')
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertIn('RuntimeError', result['message'])
        self.assertNotIn('secret-body', result['message'])

    def test_jwks_bad_status(self):
        self.get.return_value.status_code = 302
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertIn('302', result['message'])

    def test_jwks_without_keys(self):
        self.get.return_value.json.return_value = {'keys': 'x'}
        self.assertFalse(diagnostics.test_sso()['ok'])
        self.get.return_value.json.side_effect = ValueError('boom')
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertNotIn('boom', result['message'])

    def test_malformed_groups_are_reported(self):
        site = SiteSettings.get()
        site.sso_allowed_group_ids = 'abc'
        site.save()
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertIn('malformed', result['message'])
        self.assertIn('groups', result['message'])

    def test_malformed_domains_are_reported(self):
        site = SiteSettings.get()
        site.sso_allowed_email_domains = ['a.cz', ' ']
        site.save()
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertIn('malformed', result['message'])
        self.assertIn('domains', result['message'])

    def test_jwks_without_usable_keys(self):
        for body in ([], {}, {'keys': []}):
            self.get.return_value.json.return_value = body
            result = diagnostics.test_sso()
            self.assertFalse(result['ok'], body)
            self.assertIn('idp.example.com', result['message'])

    @override_settings(OIDC_ISSUER=GOOGLE)
    def test_shared_issuer_without_domains_fails(self):
        result = diagnostics.test_sso()
        self.assertFalse(result['ok'])
        self.assertIn('every organisation', result['message'])

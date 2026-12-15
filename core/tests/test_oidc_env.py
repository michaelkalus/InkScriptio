from django.test import SimpleTestCase

from inkscriptio.oidc_env import resolve_oidc_env as r


class ResolveOidcEnvTests(SimpleTestCase):
    def test_empty_env_gives_defaults(self):
        s = r({})
        self.assertEqual(s['OIDC_ISSUER'], '')
        self.assertEqual(s['OIDC_RP_CLIENT_ID'], '')
        self.assertEqual(s['OIDC_RP_CLIENT_SECRET'], '')
        self.assertEqual(s['OIDC_RP_SCOPES'], 'openid email profile')
        self.assertEqual(s['OIDC_RP_SIGN_ALGO'], 'RS256')
        self.assertEqual(s['OIDC_GROUPS_CLAIM'], 'groups')
        self.assertEqual(s['OIDC_EMAIL_CLAIM'], 'email')
        self.assertIs(s['OIDC_ALLOW_INSECURE_HTTP'], False)
        self.assertEqual(s['OIDC_EXPECTED_TENANT_ID'], '')

    def test_exact_keys(self):
        self.assertEqual(set(r({})), {
            'OIDC_ISSUER', 'OIDC_RP_CLIENT_ID', 'OIDC_RP_CLIENT_SECRET', 'OIDC_RP_SCOPES',
            'OIDC_RP_SIGN_ALGO', 'OIDC_GROUPS_CLAIM', 'OIDC_EMAIL_CLAIM',
            'OIDC_ALLOW_INSECURE_HTTP', 'OIDC_EXPECTED_TENANT_ID', 'OIDC_MAX_UNCHECKED_SECONDS',
        })

    def test_max_unchecked_seconds(self):
        self.assertEqual(r({})['OIDC_MAX_UNCHECKED_SECONDS'], 28800)
        self.assertEqual(r({'OIDC_MAX_UNCHECKED_SECONDS': '7200'})['OIDC_MAX_UNCHECKED_SECONDS'], 7200)
        self.assertEqual(r({'OIDC_MAX_UNCHECKED_SECONDS': '60'})['OIDC_MAX_UNCHECKED_SECONDS'], 4500)
        self.assertEqual(r({'OIDC_MAX_UNCHECKED_SECONDS': 'abc'})['OIDC_MAX_UNCHECKED_SECONDS'], 28800)
        self.assertEqual(r({'OIDC_MAX_UNCHECKED_SECONDS': ' 9000 '})['OIDC_MAX_UNCHECKED_SECONDS'], 9000)

    def test_azure_shortcut(self):
        s = r({'AZURE_SSO_CLIENT_ID': 'c', 'AZURE_SSO_CLIENT_SECRET': 's', 'AZURE_SSO_TENANT_ID': 'tenant-1'})
        self.assertEqual(s['OIDC_ISSUER'], 'https://login.microsoftonline.com/tenant-1/v2.0')
        self.assertEqual((s['OIDC_RP_CLIENT_ID'], s['OIDC_RP_CLIENT_SECRET']), ('c', 's'))
        self.assertEqual(s['OIDC_EXPECTED_TENANT_ID'], 'tenant-1')

    def test_generic_wins_over_azure(self):
        s = r({'OIDC_ISSUER': 'https://kc.example.com/realms/acme/', 'OIDC_CLIENT_ID': 'g',
               'OIDC_CLIENT_SECRET': 'gs', 'AZURE_SSO_CLIENT_ID': 'c', 'AZURE_SSO_TENANT_ID': 'tenant-1'})
        self.assertEqual(s['OIDC_ISSUER'], 'https://kc.example.com/realms/acme')
        self.assertEqual(s['OIDC_RP_CLIENT_ID'], 'g')
        self.assertEqual(s['OIDC_RP_CLIENT_SECRET'], 'gs')
        self.assertEqual(s['OIDC_EXPECTED_TENANT_ID'], '')

    def test_values_are_trimmed_and_flag_parsed(self):
        s = r({'OIDC_ISSUER': '  http://localhost:8081/realms/t ', 'OIDC_ALLOW_INSECURE_HTTP': 'true',
               'OIDC_GROUPS_CLAIM': 'realm_access.roles', 'OIDC_EMAIL_CLAIM': 'upn', 'OIDC_SCOPES': 'openid email'})
        self.assertEqual(s['OIDC_ISSUER'], 'http://localhost:8081/realms/t')
        self.assertIs(s['OIDC_ALLOW_INSECURE_HTTP'], True)
        self.assertEqual(s['OIDC_GROUPS_CLAIM'], 'realm_access.roles')
        self.assertEqual(s['OIDC_EMAIL_CLAIM'], 'upn')
        self.assertEqual(s['OIDC_RP_SCOPES'], 'openid email')

    def test_blank_values_fall_back(self):
        s = r({'OIDC_SCOPES': '  ', 'OIDC_SIGN_ALGO': '', 'OIDC_ALLOW_INSECURE_HTTP': 'no'})
        self.assertEqual(s['OIDC_RP_SCOPES'], 'openid email profile')
        self.assertEqual(s['OIDC_RP_SIGN_ALGO'], 'RS256')
        self.assertIs(s['OIDC_ALLOW_INSECURE_HTTP'], False)

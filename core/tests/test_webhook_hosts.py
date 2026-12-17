from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from core.automations import hosts
from core.models import SiteSettings

PATTERN_OK = ['hook.eu2.make.com', '*.logic.azure.com', 'HOOK.EU2.MAKE.COM ']
PATTERN_BAD = ['https://a.com', 'a.com/x', 'a.com:443', 'u@a.com', 'a.com.', '*', '*.com',
               '10.0.0.1', '[::1]', 'bücher.de', 'a.*.com', '']
ALLOWED = [('hook.eu2.make.com', ['hook.eu2.make.com'], True),
           ('x.hook.eu2.make.com', ['hook.eu2.make.com'], False),
           ('prod-1.westeurope.logic.azure.com', ['*.logic.azure.com'], True),
           ('logic.azure.com', ['*.logic.azure.com'], False),
           ('evillogic.azure.com', ['*.logic.azure.com'], False)]
URL_PATH = ('/workflows/abc/triggers/manual/paths/invoke?api-version=2016-06-01&sig=' + 'x' * 200)
URL_OK = 'https://prod-1.westeurope.logic.azure.com:443' + URL_PATH
URL_BAD = {'http://hook.eu2.make.com/x': 'scheme', 'https://u:p@hook.eu2.make.com/x': 'userinfo',
           'https://hook.eu2.make.com:8443/x': 'port', 'https://hook.eu2.make.com/x#f': 'fragment',
           'https://hook.eu2.make.com./x': 'host', 'https://other.com/x': 'not_allowed',
           'https://bücher.de/x': 'host', 'https://hook.eu2.make.com/' + 'a' * 2000: 'too_long'}
PATTERNS = ['hook.eu2.make.com', '*.logic.azure.com']


class HostRulesTest(SimpleTestCase):
    def test_pattern_ok(self):
        for raw in PATTERN_OK:
            self.assertEqual(hosts.normalize_pattern(raw), raw.strip().lower())

    def test_pattern_bad(self):
        for raw in PATTERN_BAD:
            with self.subTest(raw=raw):
                with self.assertRaises(ValidationError):
                    hosts.normalize_pattern(raw)

    def test_host_allowed(self):
        for host, patterns, expected in ALLOWED:
            with self.subTest(host=host):
                self.assertEqual(hosts.host_allowed(host, patterns), expected)

    def test_url_ok_keeps_path_and_query_exactly(self):
        target = hosts.check_webhook_url(URL_OK, PATTERNS)
        self.assertEqual(target.host, 'prod-1.westeurope.logic.azure.com')
        self.assertEqual(target.request_target, URL_PATH)

    def test_url_empty_path_is_slash_and_host_lowercased(self):
        target = hosts.check_webhook_url('https://HOOK.eu2.make.com', PATTERNS)
        self.assertEqual(target, ('hook.eu2.make.com', '/'))
        target = hosts.check_webhook_url('https://hook.eu2.make.com?a=B', PATTERNS)
        self.assertEqual(target.request_target, '/?a=B')

    def test_url_bad(self):
        for url, code in URL_BAD.items():
            with self.subTest(url=url[:40]):
                with self.assertRaises(hosts.WebhookUrlError) as ctx:
                    hosts.check_webhook_url(url, PATTERNS)
                self.assertEqual(ctx.exception.code, code)

    def test_ip_literal_rejected(self):
        for url in ('https://10.0.0.1/x', 'https://[::1]/x'):
            with self.assertRaises(hosts.WebhookUrlError) as ctx:
                hosts.check_webhook_url(url, PATTERNS)
            self.assertEqual(ctx.exception.code, 'host')


HOSTILE_URLS = {
    'https://hook.eu2.make.com\\@evil.com/x': 'userinfo',
    'https://evil.com\\.hook.eu2.make.com/x': 'host',
    'https://hook%2eeu2.make.com/x': 'host',
    'https://hook.eu2\t.make.com/x': 'host',
    'https:///hook.eu2.make.com/x': 'host',
    'https:/hook.eu2.make.com/x': 'scheme',
    'https://hook.eu2.make.com:443@evil.com/x': 'userinfo',
    'https://hook..eu2.make.com/x': 'host',
    'https://' + 'a' * 64 + '.hook.eu2.make.com/x': 'host',
    'https://hook.eu2.make.com:0443/x': 'port',
    'https://hook.eu2.make.com:443:/x': 'port',
    'https://[::1]:443/x': 'host',
    'https://127.1/x': 'host',
    'https://2130706433/x': 'host',
    'https://0x7f000001/x': 'host',
    'https://0x7f.0x1/x': 'host',
    'https://1.0x7f.0x1/x': 'host',
}
HEX_PATTERNS = ['0x7f000001', '0x7f.0x1', '*.0x7f.0x1', '1.0x7f.0x1']


class HostileUrlTest(SimpleTestCase):
    def test_hostile_urls_rejected_with_code(self):
        for url, code in HOSTILE_URLS.items():
            with self.subTest(url=url):
                with self.assertRaises(hosts.WebhookUrlError) as ctx:
                    hosts.check_webhook_url(url, PATTERNS)
                self.assertEqual(ctx.exception.code, code)

    def test_hex_ip_patterns_rejected(self):
        for raw in HEX_PATTERNS:
            with self.subTest(raw=raw):
                with self.assertRaises(ValidationError):
                    hosts.normalize_pattern(raw)

    def test_hex_like_label_inside_name_is_fine(self):
        self.assertEqual(hosts.normalize_pattern('0x1.example.com'), '0x1.example.com')

    def test_at_sign_only_in_path_is_accepted(self):
        target = hosts.check_webhook_url('https://hook.eu2.make.com/x@evil.com', PATTERNS)
        self.assertEqual(target, ('hook.eu2.make.com', '/x@evil.com'))

    def test_trailing_newline_is_not_a_host_name(self):
        # `$` in a regex also matches before a final newline; the checks must not.
        self.assertFalse(hosts._valid_hostname('hook.eu2.make.com\n'))
        self.assertFalse(hosts._valid_hostname('0x7f\n'))
        self.assertFalse(hosts._valid_hostname('a.0x7f\n.com'))
        # normalize_pattern strips surrounding white space (as before) ...
        self.assertEqual(hosts.normalize_pattern('hook.eu2.make.com\n'), 'hook.eu2.make.com')
        # ... but an inner newline is still refused.
        with self.assertRaises(ValidationError):
            hosts.normalize_pattern('hook\n.eu2.make.com')
        # parse_webhook_url does not strip: any control character is rejected (as before).
        for url in ('https://hook.eu2.make.com\n', 'https://hook.eu2.make.com\n/x',
                    'https://hook.eu2.make.com/x\n'):
            with self.subTest(url=url):
                with self.assertRaises(hosts.WebhookUrlError) as ctx:
                    hosts.parse_webhook_url(url)
                self.assertEqual(ctx.exception.code, 'host')

    def test_query_only_url(self):
        target = hosts.check_webhook_url('https://hook.eu2.make.com?x', PATTERNS)
        self.assertEqual(target, ('hook.eu2.make.com', '/?x'))


class WebhookSettingsTest(TestCase):
    def test_webhooks_enabled_needs_channel_and_list(self):
        s = SiteSettings.get()
        s.automation_external_channels = []
        s.automation_webhook_allowed_hosts = []
        self.assertFalse(s.webhooks_enabled())
        s.automation_external_channels = ['webhook']
        self.assertFalse(s.webhooks_enabled())
        s.automation_webhook_allowed_hosts = ['hook.eu2.make.com']
        self.assertTrue(s.webhooks_enabled())
        s.automation_external_channels = ['email']
        self.assertFalse(s.webhooks_enabled())

    def _data(self, instance, hosts_text):
        from core.admin import SiteSettingsAdminForm
        form = SiteSettingsAdminForm(instance=instance)
        data = {}
        for name in form.fields:
            value = form[name].value()
            if value is None or value is False:
                continue
            data[name] = value
        data['automation_webhook_allowed_hosts'] = hosts_text
        return SiteSettingsAdminForm, data

    def test_admin_form_saves_one_pattern_per_line_and_rejects_bad_line(self):
        s = SiteSettings.get()
        cls, data = self._data(s, 'HOOK.eu2.make.com\n\n*.logic.azure.com \nhook.eu2.make.com\n')
        form = cls(data, instance=s)
        self.assertTrue(form.is_valid(), form.errors)
        obj = form.save()
        self.assertEqual(obj.automation_webhook_allowed_hosts,
                         ['hook.eu2.make.com', '*.logic.azure.com'])
        # Shown again one per line.
        self.assertEqual(cls(instance=obj)['automation_webhook_allowed_hosts'].value(),
                         'hook.eu2.make.com\n*.logic.azure.com')

        cls, data = self._data(obj, 'hook.eu2.make.com\nhttps://bad.example.com/x')
        form = cls(data, instance=obj)
        self.assertFalse(form.is_valid())
        self.assertIn('automation_webhook_allowed_hosts', form.errors)
        self.assertIn('Line 2', str(form.errors['automation_webhook_allowed_hosts']))

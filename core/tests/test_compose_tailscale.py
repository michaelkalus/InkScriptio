"""Static checks of the optional Tailscale compose profile.

The sidecar must stay opt-in, unprivileged and private (Serve only, no
Funnel), and the web service must never depend on it.
"""
import json
from pathlib import Path

import yaml
from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)


class TailscaleComposeProfileTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        compose = yaml.safe_load((BASE_DIR / 'docker-compose.yml').read_text())
        cls.services = compose['services']
        cls.svc = cls.services['tailscale']
        cls.web = cls.services['web']
        cls.serve = json.loads(
            (BASE_DIR / 'docker' / 'tailscale' / 'serve.json').read_text()
        )

    def test_tailscale_is_profile_only(self):
        self.assertEqual(self.svc['profiles'], ['tailscale'])

    def test_sidecar_has_its_own_namespace_and_no_privileges(self):
        # Userspace tailscaled forwards every inbound tailnet port to the
        # same port on its own loopback. Sharing a network namespace with
        # web would expose daphne directly (plain HTTP, forwarded headers
        # under the client's control), bypassing Serve.
        for key in ('network_mode', 'cap_add', 'privileged', 'devices',
                    'ports', 'networks', 'extra_hosts'):
            self.assertNotIn(key, self.svc)
        self.assertFalse(any('docker.sock' in v for v in self.svc['volumes']))

    def test_image_is_pinned(self):
        self.assertRegex(
            self.svc['image'], r'^tailscale/tailscale:v\d+\.\d+\.\d+$'
        )

    def test_environment(self):
        env = self.svc['environment']
        self.assertEqual(env['TS_AUTHKEY'], '${TAILSCALE_AUTHKEY:-}')
        self.assertEqual(env['TS_HOSTNAME'], '${TAILSCALE_HOSTNAME:-inkscriptio}')
        self.assertEqual(env['TS_AUTH_ONCE'], 'true')
        self.assertEqual(env['TS_STATE_DIR'], '/var/lib/tailscale')
        self.assertEqual(env['TS_USERSPACE'], 'true')
        self.assertEqual(env['TS_SERVE_CONFIG'], '/config/serve.json')
        # No listener inside the sidecar: it would be reachable from the tailnet
        for forbidden in ('TS_EXTRA_ARGS', 'TS_ROUTES', 'TS_SOCKS5_SERVER',
                          'TS_ENABLE_HEALTH_CHECK', 'TS_LOCAL_ADDR_PORT',
                          'TS_ENABLE_METRICS', 'TS_OUTBOUND_HTTP_PROXY_LISTEN',
                          'TS_DEST_IP'):
            self.assertNotIn(forbidden, env)

    def test_state_is_persisted_under_data_dir(self):
        self.assertIn(
            '${DATA_DIR:-./data}/tailscale:/var/lib/tailscale',
            self.svc['volumes'],
        )

    def test_sidecar_does_not_read_the_app_env_file(self):
        # .env holds the app secrets; the sidecar gets only its own variables
        self.assertNotIn('env_file', self.svc)

    def test_healthcheck_needs_no_listening_port(self):
        kind, command = self.svc['healthcheck']['test']
        self.assertEqual(kind, 'CMD-SHELL')
        self.assertIn('tailscale status', command)
        self.assertNotIn('127.0.0.1', command)

    def test_web_does_not_depend_on_sidecar(self):
        self.assertNotIn('tailscale', self.web.get('depends_on', {}))
        self.assertIn('ports', self.web)
        self.assertNotIn('network_mode', self.web)

    def test_no_other_service_depends_on_sidecar(self):
        for name, service in self.services.items():
            self.assertNotIn('tailscale', service.get('depends_on', {}), name)

    def test_serve_config_is_private_https_to_the_web_service(self):
        self.assertEqual(self.serve['TCP'], {'443': {'HTTPS': True}})
        self.assertEqual(list(self.serve['Web']), ['${TS_CERT_DOMAIN}:443'])
        handlers = self.serve['Web']['${TS_CERT_DOMAIN}:443']['Handlers']
        self.assertEqual(handlers, {'/': {'Proxy': 'http://web:8000'}})
        self.assertFalse(any(self.serve.get('AllowFunnel', {}).values()))

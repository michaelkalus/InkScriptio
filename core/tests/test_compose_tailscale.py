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

    def test_sidecar_joins_web_namespace_without_privileges(self):
        self.assertEqual(self.svc['network_mode'], 'service:web')
        for key in ('cap_add', 'privileged', 'devices', 'ports', 'networks'):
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
        self.assertEqual(env['TS_LOCAL_ADDR_PORT'], '127.0.0.1:9002')
        for forbidden in ('TS_EXTRA_ARGS', 'TS_ROUTES', 'TS_SOCKS5_SERVER'):
            self.assertNotIn(forbidden, env)

    def test_state_is_persisted_under_data_dir(self):
        self.assertIn(
            '${DATA_DIR:-./data}/tailscale:/var/lib/tailscale',
            self.svc['volumes'],
        )

    def test_sidecar_does_not_read_the_app_env_file(self):
        # .env holds the app secrets; the sidecar gets only its own variables
        self.assertNotIn('env_file', self.svc)

    def test_healthcheck_covers_tailscaled_and_the_web_backend(self):
        # A sidecar left in the namespace of a recreated web container still
        # has a tailnet IP; only the backend probe reveals it
        kind, command = self.svc['healthcheck']['test']
        self.assertEqual(kind, 'CMD-SHELL')
        self.assertIn('http://127.0.0.1:9002/healthz', command)
        self.assertIn('nc -z 127.0.0.1 8000', command)

    def test_web_does_not_depend_on_sidecar(self):
        self.assertNotIn('tailscale', self.web.get('depends_on', {}))
        self.assertIn('ports', self.web)
        self.assertNotIn('network_mode', self.web)

    def test_no_other_service_depends_on_sidecar(self):
        for name, service in self.services.items():
            self.assertNotIn('tailscale', service.get('depends_on', {}), name)

    def test_serve_config_is_private_https_to_local_daphne(self):
        self.assertEqual(self.serve['TCP'], {'443': {'HTTPS': True}})
        self.assertEqual(list(self.serve['Web']), ['${TS_CERT_DOMAIN}:443'])
        handlers = self.serve['Web']['${TS_CERT_DOMAIN}:443']['Handlers']
        self.assertEqual(handlers, {'/': {'Proxy': 'http://127.0.0.1:8000'}})
        self.assertFalse(any(self.serve.get('AllowFunnel', {}).values()))

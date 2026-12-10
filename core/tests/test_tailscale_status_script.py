"""scripts/tailscale_status.sh against a fake docker binary."""
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

SCRIPT = Path(settings.BASE_DIR) / 'scripts' / 'tailscale_status.sh'
FQDN = 'inkscriptio.tail1234.ts.net'

FAKE_DOCKER = r'''#!/bin/sh
# Fake "docker" for tests: answers "compose ... ps" and "compose ... exec".
case " $* " in
  *" ps "*)
    case " $* " in
      *" -a "*) printf '%s' "$FAKE_PS_ALL" ;;
      *) printf '%s' "$FAKE_PS" ;;
    esac
    ;;
  *" nc "*)
    exit "${FAKE_NC_RC:-0}"
    ;;
  *" exec "*)
    [ -n "$FAKE_JSON" ] && cat "$FAKE_JSON"
    exit "${FAKE_EXEC_RC:-0}"
    ;;
esac
'''


def status_json(backend_state, cert_domains=True, auth_url=''):
    certs = (
        '[\n    "%s"\n  ]' % FQDN if cert_domains else 'null'
    )
    return '''{
  "Version": "1.106.4",
  "TUN": false,
  "BackendState": "%s",
  "HaveNodeKey": true,
  "AuthURL": "%s",
  "TailscaleIPs": [
    "100.64.0.7",
    "fd7a:115c:a1e0::7"
  ],
  "Self": {
    "ID": "n1",
    "HostName": "inkscriptio",
    "DNSName": "%s.",
    "TailscaleIPs": [
      "100.64.0.7"
    ]
  },
  "MagicDNSSuffix": "tail1234.ts.net",
  "CertDomains": %s,
  "Peer": {
    "nodekey:abc": {
      "DNSName": "laptop.tail1234.ts.net."
    }
  }
}
''' % (backend_state, auth_url, FQDN, certs)


@skipUnless(shutil.which('sh'), 'needs a POSIX shell')
class TailscaleStatusScriptTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        bindir = self.tmp / 'bin'
        bindir.mkdir()
        docker = bindir / 'docker'
        docker.write_text(FAKE_DOCKER)
        docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
        self.bindir = bindir
        self.env_file = self.tmp / 'test.env'
        self.env_file.write_text(
            'ALLOWED_HOSTS=localhost,%s\n'
            'CSRF_TRUSTED_ORIGINS=https://%s\n'
            'WEB_PORT=8888\n'
            'TAILSCALE_AUTHKEY=tskey-auth-SECRETVALUE\n' % (FQDN, FQDN)
        )

    def run_script(self, ps='', ps_all=None, json_text=None, exec_rc=0,
                   nc_rc=0):
        env = {
            'PATH': '%s:/usr/bin:/bin' % self.bindir,
            'FAKE_PS': ps,
            'FAKE_PS_ALL': ps if ps_all is None else ps_all,
            'FAKE_EXEC_RC': str(exec_rc),
            'FAKE_NC_RC': str(nc_rc),
        }
        if json_text is not None:
            path = self.tmp / 'status.json'
            path.write_text(json_text)
            env['FAKE_JSON'] = str(path)
        result = subprocess.run(
            ['sh', str(SCRIPT), str(self.env_file)],
            env=env, capture_output=True, text=True, timeout=30,
        )
        return result.returncode, result.stdout + result.stderr

    def first_line(self, output):
        return output.splitlines()[0]

    def test_disabled_when_no_container(self):
        rc, out = self.run_script(ps='')
        self.assertEqual(self.first_line(out), 'Tailscale status: Disabled')
        self.assertEqual(rc, 0)
        self.assertIn('--profile tailscale', out)

    def test_disconnected_when_container_is_stopped(self):
        rc, out = self.run_script(ps='', ps_all='abc123\n')
        self.assertEqual(self.first_line(out), 'Tailscale status: Disconnected')
        self.assertEqual(rc, 1)

    def test_authentication_required(self):
        rc, out = self.run_script(
            ps='abc123\n', json_text=status_json('NeedsLogin', False),
        )
        self.assertEqual(
            self.first_line(out), 'Tailscale status: Authentication required'
        )
        self.assertEqual(rc, 1)
        self.assertIn('TAILSCALE_AUTHKEY', out)

    def test_starting(self):
        rc, out = self.run_script(
            ps='abc123\n', json_text=status_json('Starting', False),
        )
        self.assertEqual(self.first_line(out), 'Tailscale status: Starting')
        self.assertEqual(rc, 1)

    def test_connected_with_https(self):
        rc, out = self.run_script(
            ps='abc123\n', json_text=status_json('Running'),
        )
        self.assertEqual(
            self.first_line(out), 'Tailscale status: Connected (HTTPS available)'
        )
        self.assertEqual(rc, 0)
        self.assertIn('https://%s' % FQDN, out)
        self.assertIn('100.64.0.7', out)
        self.assertIn('http://localhost:8888', out)
        self.assertNotIn('laptop', out)
        self.assertNotIn('Add to', out)

    def test_connected_but_host_not_allowed_in_env_file(self):
        self.env_file.write_text('ALLOWED_HOSTS=localhost\n')
        rc, out = self.run_script(
            ps='abc123\n', json_text=status_json('Running'),
        )
        self.assertEqual(rc, 0)
        self.assertIn('Add to ALLOWED_HOSTS: %s' % FQDN, out)
        self.assertIn('Add to CSRF_TRUSTED_ORIGINS: https://%s' % FQDN, out)

    def test_connected_without_https_certificates(self):
        rc, out = self.run_script(
            ps='abc123\n', json_text=status_json('Running', False),
        )
        self.assertEqual(self.first_line(out), 'Tailscale status: Connected')
        self.assertEqual(rc, 1)
        self.assertIn('HTTPS Certificates', out)

    def test_disconnected_when_sidecar_lost_the_web_container(self):
        # web was recreated without the profile: the sidecar still runs in
        # the old network namespace and cannot reach daphne
        rc, out = self.run_script(
            ps='abc123\n', json_text=status_json('Running'), nc_rc=1,
        )
        self.assertEqual(self.first_line(out), 'Tailscale status: Disconnected')
        self.assertEqual(rc, 1)
        self.assertIn('docker compose --profile tailscale up -d', out)
        self.assertNotIn('Tailscale access', out)

    def test_configuration_error_when_exec_fails(self):
        rc, out = self.run_script(ps='abc123\n', exec_rc=1)
        self.assertEqual(
            self.first_line(out), 'Tailscale status: Configuration error'
        )
        self.assertEqual(rc, 1)
        self.assertIn('logs tailscale', out)

    def test_never_prints_the_auth_key(self):
        for state, certs in (('NeedsLogin', False), ('Running', True)):
            _, out = self.run_script(
                ps='abc123\n', json_text=status_json(state, certs),
            )
            self.assertNotIn('SECRETVALUE', out)

    def test_script_is_ascii_only(self):
        SCRIPT.read_bytes().decode('ascii')

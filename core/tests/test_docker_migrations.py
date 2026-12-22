"""Only the web container runs migrations.

Every service starts from the same image and entrypoint. When all of them ran
`migrate` at once they raced each other (duplicate table / column errors and a
container restart on upgrade). The workers set RUN_MIGRATIONS=false and wait
in scripts/wait_for_migrations.py until the web container has applied the
migrations; web sets RUN_MIGRATIONS=true itself so a value in .env cannot
leave nobody to migrate.
"""
import importlib.util
from pathlib import Path

import yaml
from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR)
MIGRATING_SERVICE = 'web'
OVERRIDES = ('docker-compose.cpu.yml', 'docker-compose.macos.yml')


class ComposeTag:
    """A Compose YAML tag such as `!reset` or `!override`, kept so tests can see it."""

    def __init__(self, tag):
        self.tag = tag

    def __repr__(self):
        return f'ComposeTag({self.tag!r})'


class _ComposeLoader(yaml.SafeLoader):
    pass


_ComposeLoader.add_multi_constructor('!', lambda loader, suffix, node: ComposeTag('!' + suffix))


def _services(name):
    return yaml.load((ROOT / name).read_text(encoding='utf-8'), Loader=_ComposeLoader)['services']


def _app_services(services):
    # services built from our image (postgres, redis, nginx, ollama use upstream images)
    return {name: svc for name, svc in services.items() if 'build' in svc}


def _load_wait_script():
    spec = importlib.util.spec_from_file_location('wait_for_migrations', ROOT / 'scripts' / 'wait_for_migrations.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OnlyWebMigratesTest(SimpleTestCase):
    def test_web_migrates_and_workers_do_not(self):
        services = _app_services(_services('docker-compose.yml'))
        self.assertIn(MIGRATING_SERVICE, services)
        self.assertGreater(len(services), 1)
        for name, svc in services.items():
            env = svc.get('environment') or {}
            expected = 'true' if name == MIGRATING_SERVICE else 'false'
            # explicit in compose, so RUN_MIGRATIONS in .env (env_file) cannot change it
            self.assertEqual(env.get('RUN_MIGRATIONS'), expected, name)

    def test_overrides_keep_the_setting(self):
        for override in OVERRIDES:
            for name, svc in _services(override).items():
                svc = svc or {}
                self.assertNotIsInstance(svc, ComposeTag, f'{override}: {name}')
                env = svc.get('environment')
                self.assertNotIsInstance(env, ComposeTag, f'{override}: {name} resets environment')
                self.assertNotIn('RUN_MIGRATIONS', env or {}, f'{override}: {name}')

    def test_loader_keeps_tags(self):
        data = yaml.load('services:\n  x:\n    environment: !reset null\n', Loader=_ComposeLoader)
        self.assertIsInstance(data['services']['x']['environment'], ComposeTag)

    def test_entrypoint_guards_migrate_and_superuser(self):
        script = (ROOT / 'docker' / 'entrypoint.sh').read_text(encoding='utf-8')
        self.assertIn('if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then', script)
        self.assertIn('python scripts/wait_for_migrations.py', script)
        self.assertEqual(script.count('python manage.py migrate --noinput'), 1)
        guard = script.index('RUN_MIGRATIONS:-true')
        self.assertLess(guard, script.index('python manage.py migrate --noinput'))
        superuser = script.index('createsuperuser --noinput')
        line_start = script.rindex('\nif ', 0, superuser)
        self.assertIn('RUN_MIGRATIONS:-true', script[line_start:superuser])

    def test_macos_worker_waits_before_celery(self):
        script = (ROOT / 'scripts' / 'macos-worker.sh').read_text(encoding='utf-8')
        self.assertLess(script.index('wait_for_migrations.py'), script.index('exec "$VENV/bin/celery"'))


class WaitForMigrationsTest(SimpleTestCase):
    def setUp(self):
        self.mod = _load_wait_script()
        self.now = 0.0
        self.timeouts = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def run_wait(self, results, limit, probe_cost=0.0):
        results = list(results)

        def probe(manage_py, timeout):
            self.timeouts.append(timeout)
            self.now += probe_cost
            return results.pop(0) if results else (False, 'pending')

        out = []
        self.mod.print = lambda *a, **k: out.append(' '.join(map(str, a)))
        try:
            code = self.mod.wait('manage.py', limit, probe=probe, clock=self.clock, sleep=self.sleep)
        finally:
            del self.mod.print
        return code, '\n'.join(out)

    def test_returns_once_applied(self):
        code, out = self.run_wait([(False, ''), (False, ''), (True, '')], limit=900)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.timeouts), 3)
        self.assertIn('are applied', out)

    def test_limit_is_wall_clock_including_slow_probes(self):
        # every probe takes 50 s; with a 100 s limit the wait must stop near 100 s
        code, out = self.run_wait([], limit=100, probe_cost=50)
        self.assertEqual(code, 1)
        self.assertLessEqual(self.now, 100 + self.mod.PROBE_TIMEOUT_SECONDS)
        self.assertIn('after 100s', out)

    def test_probe_timeout_never_exceeds_remaining_time_by_much(self):
        self.run_wait([], limit=20)
        self.assertTrue(all(t <= 21 for t in self.timeouts), self.timeouts)

    def test_last_error_is_shown_on_timeout(self):
        code, out = self.run_wait([(False, 'could not connect to server')] * 10, limit=10)
        self.assertEqual(code, 1)
        self.assertIn('could not connect to server', out)

    def test_wait_limit_parsing(self):
        self.mod.print = lambda *a, **k: None
        try:
            self.assertEqual(self.mod.wait_limit(None), 900)
            self.assertEqual(self.mod.wait_limit(''), 900)
            self.assertEqual(self.mod.wait_limit('120'), 120)
            self.assertEqual(self.mod.wait_limit('15m'), 900)
            self.assertEqual(self.mod.wait_limit('0'), 900)
            self.assertEqual(self.mod.wait_limit('-5'), 900)
        finally:
            del self.mod.print

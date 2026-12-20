"""Only the web container runs migrations.

Every service starts from the same image and entrypoint. When all of them ran
`migrate` at once they raced each other (duplicate table / column errors and a
container restart on upgrade). The workers set RUN_MIGRATIONS=false and wait
in docker/entrypoint.sh until the web container has applied the migrations.
"""
from pathlib import Path

import yaml
from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR)
MIGRATING_SERVICE = 'web'


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that accepts the Compose `!reset` / `!override` tags."""


_ComposeLoader.add_multi_constructor('!', lambda loader, suffix, node: None)


def _services(name):
    return yaml.load((ROOT / name).read_text(encoding='utf-8'), Loader=_ComposeLoader)['services']


def _app_services(services):
    # services built from our image (postgres, redis, nginx, ollama use upstream images)
    return {name: svc for name, svc in services.items() if 'build' in svc}


class OnlyWebMigratesTest(SimpleTestCase):
    def test_workers_do_not_migrate(self):
        services = _app_services(_services('docker-compose.yml'))
        self.assertIn(MIGRATING_SERVICE, services)
        self.assertGreater(len(services), 1)
        for name, svc in services.items():
            env = svc.get('environment') or {}
            if name == MIGRATING_SERVICE:
                self.assertNotEqual(str(env.get('RUN_MIGRATIONS', 'true')), 'false', name)
            else:
                self.assertEqual(env.get('RUN_MIGRATIONS'), 'false', f'{name} must not run migrations')

    def test_overrides_do_not_switch_migrations_back_on(self):
        for override in ('docker-compose.cpu.yml', 'docker-compose.macos.yml'):
            for name, svc in _services(override).items():
                env = (svc or {}).get('environment') or {}
                self.assertNotIn('RUN_MIGRATIONS', env, f'{override}: {name}')

    def test_entrypoint_guards_migrate_and_superuser(self):
        script = (ROOT / 'docker' / 'entrypoint.sh').read_text(encoding='utf-8')
        self.assertIn('if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then', script)
        self.assertIn('python manage.py migrate --check', script)
        self.assertEqual(script.count('python manage.py migrate --noinput'), 1)
        guard = script.index('RUN_MIGRATIONS:-true')
        self.assertLess(guard, script.index('python manage.py migrate --noinput'))
        superuser = script.index('createsuperuser --noinput')
        line_start = script.rindex('\nif ', 0, superuser)
        self.assertIn('RUN_MIGRATIONS:-true', script[line_start:superuser])

"""Only the web container downloads speech models (issue #61).

Every service starts from the same entrypoint. The Celery containers used to
download the models at start as well: the ones without the models volume into
their own layer (about 3 GB each on every recreate), celery-local into the
volume it shares with web, at the same time as web. Now web sets
DOWNLOAD_MODELS=true and every Celery container false.

Diarization loads pyannote from its own cache (/root/.cache/torch/pyannote,
the torch_cache volume), so every service that diarizes mounts that volume and
the download script writes there.
"""
from django.test import SimpleTestCase

from core.tests.test_docker_migrations import (
    MIGRATING_SERVICE, OVERRIDES, ROOT, ComposeTag, _app_services, _services,
)

DOWNLOADING_SERVICE = MIGRATING_SERVICE
PYANNOTE_RUNTIME_CACHE = '/root/.cache/torch'
# celery-local: local models with diarization; celery-cloud: cloud providers
# without built-in diarization (Google STT) run pyannote there
DIARIZING_SERVICES = ('celery-local', 'celery-cloud')


def _mount_target(volume):
    # "${DATA_DIR:-./data}/x:/target[:ro]" - the source may contain colons itself
    parts = volume.split(':')
    return parts[-2] if parts[-1] in ('ro', 'rw') else parts[-1]


def _mount_targets(svc):
    return {_mount_target(v) for v in svc.get('volumes') or [] if isinstance(v, str)}


class OnlyWebDownloadsModelsTest(SimpleTestCase):
    def test_web_downloads_and_workers_do_not(self):
        services = _app_services(_services('docker-compose.yml'))
        self.assertGreater(len(services), 1)
        for name, svc in services.items():
            env = svc.get('environment') or {}
            expected = 'true' if name == DOWNLOADING_SERVICE else 'false'
            # explicit in compose, so DOWNLOAD_MODELS in .env (env_file) cannot change it
            self.assertEqual(env.get('DOWNLOAD_MODELS'), expected, name)

    def test_overrides_keep_the_setting(self):
        for override in OVERRIDES:
            for name, svc in _services(override).items():
                env = (svc or {}).get('environment')
                self.assertNotIsInstance(env, ComposeTag, f'{override}: {name} resets environment')
                self.assertNotIn('DOWNLOAD_MODELS', env or {}, f'{override}: {name}')

    def test_diarizing_services_share_the_pyannote_cache_with_web(self):
        services = _services('docker-compose.yml')
        web_volumes = set(services[DOWNLOADING_SERVICE]['volumes'])
        for name in DIARIZING_SERVICES:
            self.assertIn(PYANNOTE_RUNTIME_CACHE, _mount_targets(services[name]), name)
            shared = [v for v in services[name]['volumes'] if _mount_target(v) == PYANNOTE_RUNTIME_CACHE]
            self.assertTrue(shared and shared[0] in web_volumes, f'{name} must mount the same cache as web')

    def test_entrypoint_guards_every_download(self):
        script = (ROOT / 'docker' / 'entrypoint.sh').read_text(encoding='utf-8')
        start = script.index('if [ "${DOWNLOAD_MODELS:-true}" = "true" ]; then')
        end = script.index('Model downloads skipped', start)
        downloads = [i for i in range(len(script)) if script.startswith('python scripts/download_', i)]
        self.assertGreater(len(downloads), 3)
        for index in downloads:
            self.assertTrue(start < index < end, script[index:index + 60])
        # the Whisper list must not reuse the switch's name
        self.assertNotIn('DOWNLOAD_MODELS="', script)

    def test_entrypoint_checks_the_runtime_pyannote_cache(self):
        script = (ROOT / 'docker' / 'entrypoint.sh').read_text(encoding='utf-8')
        self.assertIn('PYANNOTE_DIR="${PYANNOTE_CACHE:-/root/.cache/torch/pyannote}"', script)
        self.assertIn('models--pyannote--speaker-diarization-3.1', script)

    def test_pyannote_download_uses_the_runtime_cache_and_loads_segmentation_as_model(self):
        script = (ROOT / 'scripts' / 'download_pyannote_models.py').read_text(encoding='utf-8')
        self.assertIn("os.environ.get('PYANNOTE_CACHE') or os.path.expanduser('~/.cache/torch/pyannote')", script)
        self.assertNotIn("getattr(settings, 'PYANNOTE_MODELS_DIR'", script)
        self.assertIn('("pyannote/segmentation-3.0", "model")', script)

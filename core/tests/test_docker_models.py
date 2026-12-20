"""Only the containers that share the model volumes download models (issue #61).

Every service starts from the same entrypoint. celery-cloud, celery-summary and
celery-beat used to download the models at start into their own layer (about
3 GB each on every recreate), and celery-local downloaded into the volume it
shares with web at the same time as web. Now web and celery-local set
DOWNLOAD_MODELS=true and take turns through a lock; the others set false.

Diarization loads pyannote from its own cache (/root/.cache/torch/pyannote,
the torch_cache volume), so every service that diarizes mounts that volume and
the download script writes there.
"""
from django.test import SimpleTestCase

from core.tests.test_docker_migrations import (
    MIGRATING_SERVICE, OVERRIDES, ROOT, ComposeTag, _app_services, _services,
)

DOWNLOADING_SERVICES = (MIGRATING_SERVICE, 'celery-local')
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
            expected = 'true' if name in DOWNLOADING_SERVICES else 'false'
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
        web_volumes = set(services[MIGRATING_SERVICE]['volumes'])
        for name in DIARIZING_SERVICES:
            self.assertIn(PYANNOTE_RUNTIME_CACHE, _mount_targets(services[name]), name)
            shared = [v for v in services[name]['volumes'] if _mount_target(v) == PYANNOTE_RUNTIME_CACHE]
            self.assertTrue(shared and shared[0] in web_volumes, f'{name} must mount the same cache as web')

    def _download_branch(self):
        """Body of the top-level `if DOWNLOAD_MODELS` branch, up to its own `else`."""
        script = (ROOT / 'docker' / 'entrypoint.sh').read_text(encoding='utf-8')
        start = script.index('\nif [ "${DOWNLOAD_MODELS:-true}" = "true" ]; then\n')
        # the matching else / fi are the next lines that start in column 0
        else_at = script.index('\nelse\n', start)
        self.assertLess(else_at, script.index('\nfi\n', start))
        return script, start, else_at

    def test_entrypoint_guards_every_download(self):
        script, start, else_at = self._download_branch()
        downloads = [i for i in range(len(script)) if script.startswith('python scripts/download_', i)]
        self.assertGreater(len(downloads), 3)
        for index in downloads:
            self.assertTrue(start < index < else_at, script[index:index + 60])
        self.assertTrue(script[else_at:].startswith('\nelse\n    echo "Model downloads skipped'))
        # the Whisper list must not reuse the switch's name
        self.assertNotIn('DOWNLOAD_MODELS="', script)

    def test_downloads_run_under_the_shared_lock(self):
        script, start, else_at = self._download_branch()
        branch = script[start:else_at]
        self.assertIn('/root/.cache/torch/.inkscriptio-model-download.lock', branch)
        self.assertLess(branch.index('flock 9'), branch.index('python scripts/download_'))
        # the lock file sits on the volume web and celery-local share
        services = _services('docker-compose.yml')
        for name in DOWNLOADING_SERVICES:
            self.assertIn(PYANNOTE_RUNTIME_CACHE, _mount_targets(services[name]), name)

    def test_entrypoint_checks_the_complete_runtime_pyannote_cache(self):
        script = (ROOT / 'docker' / 'entrypoint.sh').read_text(encoding='utf-8')
        self.assertIn('PYANNOTE_DIR="${PYANNOTE_CACHE:-/root/.cache/torch/pyannote}"', script)
        self.assertIn('if ! pyannote_cache_complete "$PYANNOTE_DIR"; then', script)
        # a partial download (pipeline config without the embedding model) is not "found"
        for needed in ('models--pyannote--speaker-diarization-3.1/snapshots/*/config.yaml',
                       'models--pyannote--segmentation-3.0/snapshots/*/pytorch_model.bin',
                       'models--pyannote--wespeaker-voxceleb-resnet34-LM/snapshots/*/pytorch_model.bin'):
            self.assertIn(needed, script)

    def test_macos_worker_reads_the_cache_web_fills(self):
        script = (ROOT / 'scripts' / 'macos-worker.sh').read_text(encoding='utf-8')
        self.assertIn('export PYANNOTE_CACHE="$DATA_DIR/torch_cache/pyannote"', script)

    def test_pyannote_download_uses_the_runtime_cache_and_loads_segmentation_as_model(self):
        script = (ROOT / 'scripts' / 'download_pyannote_models.py').read_text(encoding='utf-8')
        self.assertIn("os.environ.get('PYANNOTE_CACHE') or os.path.expanduser('~/.cache/torch/pyannote')", script)
        self.assertNotIn("getattr(settings, 'PYANNOTE_MODELS_DIR'", script)
        self.assertIn('("pyannote/segmentation-3.0", "model")', script)
        # a failed model makes the script fail, so the next start tries again
        self.assertIn('sys.exit(1)', script[script.index('if failed:'):])

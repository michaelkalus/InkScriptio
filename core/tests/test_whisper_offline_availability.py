"""Offline mode: model keys whose files live under another folder name (issue #20)."""
import os
import shutil
import tempfile
from unittest import mock, skipUnless

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from core import transcription_policy as policy
from core import tasks, utils
from core.models import SiteSettings, Transcription

try:
    from faster_whisper.utils import _MODELS as LIBRARY_MODELS
except ImportError:
    LIBRARY_MODELS = None

LARGE = 'models--Systran--faster-whisper-large-v3'
TURBO = 'models--mobiuslabsgmbh--faster-whisper-large-v3-turbo'


class OfflineMixin:
    def setUp(self):
        super().setUp()
        self.models_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.models_dir, ignore_errors=True)
        config = dict(utils.get_whisper_config(), local_files_only=True, models_dir=self.models_dir)
        for patcher in (mock.patch('core.utils.get_whisper_config', return_value=config),
                        mock.patch('core.apple_silicon.is_macos_platform', return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def add(self, folder, ref=True, weights=True):
        """A Hugging Face cache folder; without ref or weights = interrupted download."""
        repo = os.path.join(self.models_dir, folder)
        snapshot = os.path.join(repo, 'snapshots', 'rev')
        os.makedirs(snapshot)
        os.makedirs(os.path.join(repo, 'refs'))
        if ref:
            with open(os.path.join(repo, 'refs', 'main'), 'w') as fh:
                fh.write('rev')
        if weights:
            with open(os.path.join(snapshot, 'model.bin'), 'wb') as fh:
                fh.write(b'x')


class OfflineAvailabilityTest(OfflineMixin, SimpleTestCase):
    def available(self):
        return [key for key in ('base', 'large-v3', 'turbo', 'whisperx-large-v3')
                if utils.is_whisper_model_available(key)]

    def test_nothing_downloaded(self):
        self.assertEqual(self.available(), [])

    def test_large_v3_files_serve_whisperx_but_not_turbo(self):
        self.add(LARGE)
        self.assertEqual(self.available(), ['large-v3', 'whisperx-large-v3'])

    def test_turbo_files_serve_only_turbo(self):
        self.add(TURBO)
        self.assertEqual(self.available(), ['turbo'])

    def test_interrupted_downloads_do_not_count(self):
        self.add(LARGE, weights=False)
        self.add(TURBO, ref=False)
        self.assertEqual(self.available(), [])
        self.assertFalse(utils.check_whisper_configuration()['ok'])

    def test_weights_link_to_a_missing_blob_does_not_count(self):
        self.add(TURBO, weights=False)
        os.symlink('../../blobs/gone', os.path.join(self.models_dir, TURBO, 'snapshots', 'rev', 'model.bin'))
        self.assertEqual(self.available(), [])

    def test_whisperx_loader_stays_offline(self):
        for offline in (True, False):
            whisperx = mock.MagicMock()
            with mock.patch('core.tasks.WHISPER_LOCAL_FILES_ONLY', offline):
                tasks._load_whisperx_model(whisperx, 'large-v3', 'cpu', 'int8')
            self.assertIs(whisperx.load_model.call_args.kwargs['local_files_only'], offline)

    def test_diagnostics_accept_an_installation_with_turbo_only(self):
        self.add(TURBO)
        status = utils.check_whisper_configuration()
        self.assertTrue(status['ok'])
        self.assertEqual(status['available_models'], ['turbo'])

    @skipUnless(LIBRARY_MODELS, 'faster-whisper is not installed')
    def test_folder_names_match_the_library(self):
        for size in utils.KNOWN_WHISPER_SIZES:
            folder = 'models--' + LIBRARY_MODELS[size].replace('/', '--')
            self.assertEqual(
                utils.WHISPER_CACHE_DIRS.get(size, f'models--Systran--faster-whisper-{size}'), folder)


class OfflinePolicyTest(OfflineMixin, TestCase):
    def test_policy_allows_whisperx_and_turbo_once_downloaded(self):
        user = User.objects.create_user('offline', password='x')
        site = SiteSettings.get()
        site.enabled_local_models = ['turbo', 'whisperx-large-v3']
        site.save()
        for key in ('turbo', 'whisperx-large-v3'):
            with self.assertRaises(policy.MethodNotAllowed) as caught:
                policy.check_method(user, key, Transcription.Strategy.LOCAL)
            self.assertEqual(caught.exception.reason, 'model_missing')
        self.add(LARGE)
        self.add(TURBO)
        for key in ('turbo', 'whisperx-large-v3'):
            policy.check_method(user, key, Transcription.Strategy.LOCAL)
        self.assertCountEqual(policy.allowed_methods(user)['local'], ['turbo', 'whisperx-large-v3'])

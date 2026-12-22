"""Phonon 2.5 on the macOS worker. A small script stands in for the fermion command."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings

from core import apple_silicon, diagnostics, languages, phonon, tasks
from core.models import MediaFile, SiteSettings, Transcription
from core.transcription_policy import MethodNotAllowed, allowed_methods, check_method, resolve_method
from core.utils import is_whisper_model_available

WEB = {'LOCAL_WORKER_PLATFORM': 'macos', 'WHISPER_DEVICE': 'cpu'}
WORKER = {'LOCAL_WORKER_PLATFORM': 'macos', 'WHISPER_DEVICE': 'mps'}
LINUX = {'LOCAL_WORKER_PLATFORM': '', 'WHISPER_DEVICE': 'cuda'}

RESULT = {
    'text': 'Dobry den. Jak se mate?',
    'duration_seconds': 4.0,
    'decode_seconds': 0.1,
    'words': [
        {'text': 'Dobry', 'start': 0.08, 'end': 0.4},
        {'text': 'den.', 'start': 0.4, 'end': 0.9},
        {'text': 'Jak', 'start': 1.0, 'end': 1.2},
        {'text': 'se', 'start': 1.2, 'end': 1.3},
        {'text': 'mate?', 'start': 1.3, 'end': 2.456},
    ],
}


class PhononInstallation:
    """Temporary PHONON_VENV and PHONON_MODELS_DIR."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        paths = override_settings(
            PHONON_VENV=str(self.root / 'venv'), PHONON_MODELS_DIR=str(self.root / 'models'),
            PHONON_DEVICE='cpu')
        paths.enable()
        self.addCleanup(paths.disable)

    def install_model(self, name='model_phonon25_f25x1_48k_int6'):
        path = self.root / 'models' / phonon.MODEL_SUBDIR / name
        path.mkdir(parents=True)
        (path / 'config.json').write_text('{}')
        (path / 'packed_manifest.json').write_text('{}')
        (path / 'model.fermion').write_bytes(b'x')
        return path

    def install_runtime(self, body=''):
        """The body runs with sys, json, os and time imported."""
        path = phonon.executable()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'#!{sys.executable} -I\nimport json, os, sys, time\n{body}\n')
        path.chmod(0o755)


class PhononAvailabilityTests(PhononInstallation, SimpleTestCase):
    def available(self, platform):
        with override_settings(**platform):
            return is_whisper_model_available('phonon-2.5')

    def test_web_needs_the_model_and_worker_the_runtime_too(self):
        self.assertFalse(self.available(WEB))
        self.install_model()
        self.assertTrue(self.available(WEB))
        self.assertFalse(self.available(WORKER))
        self.install_runtime()
        self.assertTrue(self.available(WORKER))

    def test_never_available_on_linux(self):
        self.install_model()
        self.install_runtime()
        self.assertFalse(self.available(LINUX))

    def test_only_the_complete_model_of_the_pinned_runtime_counts(self):
        self.install_model('model_phonon25_f25x1_48k_int6.partial')
        self.install_model('model_of_another_version')
        self.assertFalse(phonon.is_model_installed())
        path = self.install_model()
        self.assertTrue(phonon.is_model_installed())
        (path / 'model.fermion').unlink()
        self.assertFalse(phonon.is_model_installed())

    def test_web_container_looks_where_the_model_is_mounted(self):
        compose = (Path(settings.BASE_DIR) / 'docker-compose.macos.yml').read_text(encoding='utf-8')
        self.assertIn('/models/phonon:/app/models/phonon:ro', compose)
        self.assertIn('PHONON_MODELS_DIR: /app/models/phonon', compose)

    def test_native_environments_stay_out_of_the_image(self):
        ignored = (Path(settings.BASE_DIR) / '.dockerignore').read_text(encoding='utf-8').splitlines()
        self.assertIn('.venv-macos/', ignored)
        self.assertIn('.venv-phonon/', ignored)

    def test_diagnostics_list_it_only_when_available(self):
        status = {'ok': True, 'message': 'ok'}
        with override_settings(**WEB), \
                mock.patch('core.utils.check_whisper_configuration', return_value=status):
            self.assertNotIn('phonon-2.5', diagnostics.test_whisper_models()['message'])
            self.install_model()
            self.assertIn('phonon-2.5', diagnostics.test_whisper_models()['message'])


class PhononTranscribeTests(PhononInstallation, SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.install_model()
        convert = mock.patch.object(tasks, 'extract_audio_from_video', return_value=True)
        self.convert = convert.start()
        self.addCleanup(convert.stop)
        poll = mock.patch.object(phonon, 'POLL_SECONDS', 0.05)
        poll.start()
        self.addCleanup(poll.stop)

    def print_result(self, result):
        self.install_runtime(f'print(json.dumps({result!r}))')

    def test_words_become_sentences(self):
        self.print_result(RESULT)
        self.assertEqual(phonon.transcribe('/a.m4a'), [
            {'start': 0.08, 'end': 0.9, 'text': 'Dobry den.', 'speaker': None},
            {'start': 1.0, 'end': 2.46, 'text': 'Jak se mate?', 'speaker': None},
        ])
        self.assertEqual(self.convert.call_args.args[0], '/a.m4a')

    def test_silence_gives_no_segments(self):
        self.print_result({'text': '', 'words': [], 'duration_seconds': 3.0})
        self.assertEqual(phonon.transcribe('/a.wav'), [])

    def test_command_and_environment(self):
        self.install_runtime(
            f'json.dump([sys.argv[1:], dict(os.environ)], open({str(self.root / "seen")!r}, "w"))\n'
            f'print(json.dumps({RESULT!r}))')
        with mock.patch.dict(os.environ, {'SECRET_KEY': 'x', 'DB_PASSWORD': 'x'}):
            phonon.transcribe('/a.wav')
        args, env = json.loads((self.root / 'seen').read_text())
        self.assertEqual(args[:3], ['transcribe', '--json', str(phonon.model_dir())])
        self.assertTrue(args[3].endswith('.wav'))
        self.assertEqual(env['FERMION_DEVICE'], 'cpu')
        self.assertEqual(env['FERMION_CACHE_DIR'], str(self.root / 'models'))
        self.assertEqual(env['HF_HUB_OFFLINE'], '1')
        self.assertNotIn('SECRET_KEY', env)
        self.assertNotIn('DB_PASSWORD', env)

    def test_missing_runtime_or_model(self):
        with self.assertRaisesRegex(phonon.PhononError, 'setup_phonon.sh'):
            phonon.transcribe('/a.wav')
        self.print_result(RESULT)
        with override_settings(PHONON_MODELS_DIR=str(self.root / 'nothing')):
            with self.assertRaisesRegex(phonon.PhononError, 'setup_phonon.sh'):
                phonon.transcribe('/a.wav')

    def test_failed_process_reports_only_the_exit_code(self):
        self.install_runtime('sys.stderr.write("private detail"); sys.exit(3)')
        with self.assertLogs('core.phonon', 'ERROR') as logs:
            with self.assertRaisesRegex(phonon.PhononError, r'exit code 3') as caught:
                phonon.transcribe('/a.wav')
        self.assertNotIn('private detail', str(caught.exception))
        self.assertIn('private detail', logs.output[0])

    def test_unexpected_output(self):
        for body in ('print("no json")', 'print("[]")', 'print("{}")',
                     'print(json.dumps({"text": "a", "words": [{"text": "a"}]}))'):
            with self.subTest(body=body):
                self.install_runtime(body)
                with self.assertRaisesRegex(phonon.PhononError, 'unexpected result'):
                    phonon.transcribe('/a.wav')

    def test_unreadable_recording(self):
        self.print_result(RESULT)
        self.convert.return_value = False
        with self.assertRaisesRegex(phonon.PhononError, 'converted'):
            phonon.transcribe('/a.wav')

    @override_settings(PHONON_DEVICE='cuda')
    def test_unknown_device(self):
        with self.assertRaisesRegex(phonon.PhononError, 'FERMION_DEVICE'):
            phonon.transcribe('/a.wav')

    def test_cancelled_before_start_is_not_launched(self):
        self.install_runtime(f'open({str(self.root / "ran")!r}, "w")')
        with self.assertRaisesRegex(RuntimeError, 'cancelled by user'):
            phonon.transcribe('/a.wav', check_cancel=mock.Mock(
                side_effect=RuntimeError('Transcription cancelled by user')))
        self.assertFalse((self.root / 'ran').exists())

    def test_stalled_process_is_killed(self):
        self.install_runtime('time.sleep(60)')
        with mock.patch.object(phonon, 'MIN_TIMEOUT_SECONDS', 0.2):
            with self.assertRaisesRegex(phonon.PhononError, 'did not finish'):
                phonon.transcribe('/a.wav')

    def test_cancel_kills_the_process(self):
        pid_file = self.root / 'pid'
        self.install_runtime(f'open({str(pid_file)!r}, "w").write(str(os.getpid())); time.sleep(60)')

        def check_cancel():
            if pid_file.exists() and pid_file.read_text():
                raise RuntimeError('Transcription cancelled by user')

        with self.assertRaisesRegex(RuntimeError, 'cancelled by user'):
            phonon.transcribe('/a.wav', check_cancel=check_cancel)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)


@override_settings(**WORKER)
class PhononDispatchTests(PhononInstallation, TestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('mac', password='x')
        media = MediaFile.objects.create(
            owner=self.user, file='a.m4a', original_filename='a.m4a',
            mime_type='audio/mp4', file_size=10, duration_seconds=5)
        self.job = Transcription.objects.create(
            owner=self.user, media_file=media, whisper_model='phonon-2.5', language='cs')

    def run_job(self):
        task = mock.MagicMock()
        task.request.id = 'task-1'
        tasks.transcribe_audio_logic(task, str(self.job.pk), force_local=True)
        self.job.refresh_from_db()

    def test_job_is_transcribed_and_diarized(self):
        self.install_model()
        self.install_runtime(f'print(json.dumps({RESULT!r}))')
        with mock.patch.object(tasks, 'extract_audio_from_video', return_value=True), \
                mock.patch.object(tasks, 'diarize_and_merge',
                                  side_effect=lambda segs, *a: [dict(s, speaker='SPEAKER_00') for s in segs]):
            self.run_job()
        self.assertEqual(self.job.status, 'completed', self.job.error_message)
        self.assertEqual(self.job.text, 'Dobry den. Jak se mate?')
        self.assertEqual([s['speaker'] for s in self.job.segments], ['SPEAKER_00'] * 2)

    def test_job_without_installation_fails(self):
        self.run_job()
        self.assertEqual(self.job.status, 'failed')
        self.assertIn('phonon-2.5', self.job.error_message)

    @override_settings(**LINUX)
    def test_job_on_linux_fails(self):
        self.install_model()
        self.install_runtime()
        self.run_job()
        self.assertEqual(self.job.status, 'failed')
        self.assertIn('not available', self.job.error_message)


class PhononPolicyTests(PhononInstallation, TestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('policy', password='x')

    def offered(self):
        return 'phonon-2.5' in dict(SiteSettings.get().get_local_model_choices())

    def test_offered_on_macos_once_installed(self):
        with override_settings(**WEB):
            self.assertFalse(self.offered())
            self.install_model()
            self.assertTrue(self.offered())
            self.assertIn('phonon-2.5', allowed_methods(self.user)['local'])
            self.assertEqual(resolve_method(self.user, model='phonon-2.5', language='cs').model, 'phonon-2.5')
        with override_settings(**LINUX):
            self.assertFalse(self.offered())
            with self.assertRaises(MethodNotAllowed):
                check_method(self.user, 'phonon-2.5', 'local')

    def test_reason_tells_a_missing_model_from_an_unsupported_platform(self):
        for platform, reason in ((WEB, 'model_missing'), (LINUX, 'model_not_allowed')):
            with self.subTest(reason=reason), override_settings(**platform):
                with self.assertRaises(MethodNotAllowed) as caught:
                    check_method(self.user, 'phonon-2.5', 'local', 'cs')
                self.assertEqual(caught.exception.reason, reason)
                self.assertNotIn('phonon-2.5', allowed_methods(self.user)['local'])

    @override_settings(**WEB)
    def test_enabled_list_applies(self):
        self.install_model()
        site = SiteSettings.get()
        site.enabled_local_models = ['turbo']
        site.save()
        self.assertFalse(self.offered())

    @override_settings(**WEB)
    def test_unsupported_language_is_refused(self):
        self.install_model()
        with self.assertRaises(MethodNotAllowed) as caught:
            check_method(self.user, 'phonon-2.5', 'local', 'ja')
        self.assertEqual(caught.exception.reason, 'language_unsupported')

    def test_batch_only(self):
        self.assertNotIn('phonon-2.5', SiteSettings.LIVE_CAPABLE_LOCAL_MODELS)
        self.assertIn('phonon-2.5', Transcription.CHUNK_RETRY_UNSUPPORTED_MODELS)
        self.assertEqual(languages.MODEL_LANGUAGES['phonon-2.5'], languages.NEMO_LANGUAGES)
        self.assertIn('phonon-2.5', apple_silicon.MACOS_LOCAL_MODELS)

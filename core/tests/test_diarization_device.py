"""Diarization runs on a device the process actually has (#65).

WHISPER_DEVICE comes from the shared .env. celery-cloud runs pyannote for
Google STT but has no GPU, so moving the pipeline to 'cuda' raised, the broad
except returned no speakers and the transcript completed without them, with
nothing shown to the user. torch, pyannote and pandas are faked through
sys.modules (the CI environment has none of them).
"""
import sys
import types
from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import translation

from core import tasks
from core.models import MediaFile, SiteSettings, Transcription

GOOGLE = 'google-stt'


def fake_torch(cuda=False, mps=False):
    torch = types.SimpleNamespace()
    torch.cuda = types.SimpleNamespace(is_available=lambda: cuda, empty_cache=mock.Mock())
    torch.backends = types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: mps))
    torch.mps = types.SimpleNamespace(empty_cache=mock.Mock())
    torch.device = lambda name: ('device', name)
    torch.load = mock.Mock(name='torch.load')  # _patch_torch_load_for_pyannote swaps it
    torch.from_numpy = lambda array: types.SimpleNamespace(unsqueeze=lambda dim: 'waveform')
    return torch


class FakeDataFrame:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.attrs = {}

    def __len__(self):
        return len(self.rows)


def fake_pyannote(pipeline):
    audio = types.ModuleType('pyannote.audio')
    audio.Pipeline = types.SimpleNamespace(from_pretrained=mock.Mock(return_value=pipeline))
    root = types.ModuleType('pyannote')
    root.audio = audio
    return {'pyannote': root, 'pyannote.audio': audio}


def fake_pipeline(raises=None):
    pipeline = mock.MagicMock(name='pipeline')
    if raises is not None:
        pipeline.side_effect = raises
    else:
        pipeline.return_value.itertracks.return_value = []
    return pipeline


class UsableTorchDeviceTest(SimpleTestCase):
    def test_cuda_only_when_available(self):
        self.assertEqual(tasks._usable_torch_device('cuda', fake_torch(cuda=True)), 'cuda')
        with self.assertLogs('core.tasks', level='WARNING'):
            self.assertEqual(tasks._usable_torch_device('cuda', fake_torch(cuda=False)), 'cpu')

    def test_mps_only_when_available(self):
        self.assertEqual(tasks._usable_torch_device('mps', fake_torch(mps=True)), 'mps')
        with self.assertLogs('core.tasks', level='WARNING'):
            self.assertEqual(tasks._usable_torch_device('mps', fake_torch(mps=False)), 'cpu')
        no_backends = fake_torch()
        del no_backends.backends
        with self.assertLogs('core.tasks', level='WARNING'):
            self.assertEqual(tasks._usable_torch_device('mps', no_backends), 'cpu')

    def test_cpu_stays_cpu(self):
        self.assertEqual(tasks._usable_torch_device('cpu', fake_torch()), 'cpu')


class RunDiarizationOnlyDeviceTest(SimpleTestCase):
    def run_diarization(self, torch, pipeline, device='cuda'):
        modules = {'torch': torch, 'pandas': types.SimpleNamespace(DataFrame=FakeDataFrame),
                   **fake_pyannote(pipeline)}
        with mock.patch.dict(sys.modules, modules), \
                mock.patch.object(tasks, 'WHISPERX_HF_TOKEN', 'hf-token'), \
                mock.patch.object(tasks, 'WHISPER_DEVICE', device), \
                mock.patch.object(tasks, 'PYANNOTE_MODELS_DIR', None), \
                mock.patch.object(tasks, 'load_audio_16k', return_value='audio'):
            return tasks.run_diarization_only('/tmp/a.wav')

    def test_cuda_without_a_gpu_runs_on_cpu(self):
        pipeline = fake_pipeline()
        torch = fake_torch(cuda=False)
        with self.assertLogs('core.tasks', level='WARNING') as logs:
            result = self.run_diarization(torch, pipeline)
        pipeline.to.assert_not_called()
        # the CUDA cleanup follows the device actually used, not WHISPER_DEVICE
        torch.cuda.empty_cache.assert_not_called()
        pipeline.assert_called_once()
        self.assertFalse(result.attrs.get(tasks.DIARIZATION_FAILED))
        self.assertIn('running on CPU', '\n'.join(logs.output))

    def test_cuda_with_a_gpu_uses_it(self):
        pipeline = fake_pipeline()
        self.run_diarization(fake_torch(cuda=True), pipeline)
        pipeline.to.assert_called_once_with(('device', 'cuda'))

    def test_setup_failure_is_marked_not_raised(self):
        # torch is missing or the torch.load patch fails: the transcript must survive
        modules = {'pandas': types.SimpleNamespace(DataFrame=FakeDataFrame)}
        with mock.patch.dict(sys.modules, modules), \
                mock.patch.object(tasks, 'WHISPERX_HF_TOKEN', 'hf-token'), \
                mock.patch.object(tasks, '_patch_torch_load_for_pyannote', side_effect=ImportError('torch')), \
                self.assertLogs('core.tasks', level='ERROR'):
            result = tasks.run_diarization_only('/tmp/a.wav')
        self.assertEqual(len(result), 0)
        self.assertTrue(result.attrs[tasks.DIARIZATION_FAILED])

    def test_failure_is_marked_on_the_result(self):
        with self.assertLogs('core.tasks', level='ERROR'):
            result = self.run_diarization(fake_torch(cuda=True), fake_pipeline(raises=RuntimeError('oom')))
        self.assertEqual(len(result), 0)
        self.assertTrue(result.attrs[tasks.DIARIZATION_FAILED])


class GoogleDiarizationNoteTest(TestCase):
    def setUp(self):
        patcher = mock.patch('core.transcription_policy.is_whisper_model_available', return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        site = SiteSettings.get()
        site.enabled_cloud_models = [GOOGLE]
        site.secure_mode_transcription = False
        site.save()
        self.user = User.objects.create_user('g', 'g@example.com', 'pw')

    def run_google(self, diarization_result):
        media = MediaFile.objects.create(
            owner=self.user, file='job.mp3', original_filename='job.mp3',
            mime_type='audio/mpeg', file_size=10, duration_seconds=5)
        transcription = Transcription.objects.create(
            owner=self.user, media_file=media, whisper_model=GOOGLE,
            processing_strategy=Transcription.Strategy.CLOUD)
        task_self = mock.MagicMock()
        task_self.request.id = 'task-1'
        with mock.patch('core.cloud_utils.transcribe_google_v2',
                        return_value=('hello', [{'start': 0.0, 'end': 1.0, 'text': 'hello'}])), \
                mock.patch.object(tasks, 'run_diarization_only', return_value=diarization_result), \
                mock.patch('core.notifications.send_notification_email.delay'):
            tasks.transcribe_audio_logic(task_self, str(transcription.id), force_cloud=True)
        transcription.refresh_from_db()
        return transcription

    def test_failed_diarization_is_shown_on_the_transcription(self):
        failed = FakeDataFrame()
        failed.attrs[tasks.DIARIZATION_FAILED] = True
        transcription = self.run_google(failed)
        self.assertEqual(transcription.status, Transcription.Status.COMPLETED)
        self.assertEqual(transcription.processing_notes, [{'kind': tasks.DIARIZATION_FAILED}])
        warnings = transcription.get_processing_warnings()
        self.assertEqual(warnings, ['Speakers could not be identified, so the transcript has no speaker labels.'])
        with translation.override('cs'):
            self.assertEqual(transcription.get_processing_warnings(),
                             ['Mluvčí se nepodařilo rozpoznat, přepis proto nemá označení mluvčích.'])

    def test_warning_goes_once_speakers_are_assigned_by_hand(self):
        failed = FakeDataFrame()
        failed.attrs[tasks.DIARIZATION_FAILED] = True
        transcription = self.run_google(failed)
        transcription.segments[0]['speaker'] = 'Anna'
        transcription.save(update_fields=['segments'])
        self.assertIsNone(transcription.get_processing_warnings())

    def test_no_note_when_diarization_found_nobody(self):
        transcription = self.run_google(FakeDataFrame())
        self.assertEqual(transcription.status, Transcription.Status.COMPLETED)
        self.assertFalse(transcription.processing_notes)
        self.assertIsNone(transcription.get_processing_warnings())

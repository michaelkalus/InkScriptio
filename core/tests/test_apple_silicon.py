"""
Tests for the Apple Silicon (macOS) backend without mlx installed.

mlx, mlx_whisper and parakeet_mlx are injected as fake modules via sys.modules;
model download (snapshot_download) and diarization are mocked.
"""
import sys
import types
from unittest import mock, skipUnless

from django.test import SimpleTestCase, TestCase, override_settings

from core import apple_silicon, tasks
from core.models import SiteSettings
from core.utils import is_whisper_model_available


def _fake_mlx_modules(whisper_result=None, parakeet_model=None):
    mlx = types.ModuleType("mlx")
    mlx_core = types.ModuleType("mlx.core")
    mlx_core.clear_cache = mock.MagicMock()
    mlx.core = mlx_core

    mlx_whisper = types.ModuleType("mlx_whisper")
    mlx_whisper.transcribe = mock.MagicMock(return_value=whisper_result or {"segments": []})

    parakeet_mlx = types.ModuleType("parakeet_mlx")
    parakeet_mlx.from_pretrained = mock.MagicMock(return_value=parakeet_model)
    return {
        "mlx": mlx,
        "mlx.core": mlx_core,
        "mlx_whisper": mlx_whisper,
        "parakeet_mlx": parakeet_mlx,
    }


def _fake_hf(snapshot):
    hub = types.ModuleType("huggingface_hub")
    hub.snapshot_download = snapshot
    return {"huggingface_hub": hub}


try:
    import numpy  # noqa: F401
    HAS_NUMPY = True
except ImportError:  # light test venv
    HAS_NUMPY = False


class _FakeSentence:
    def __init__(self, text, start, end):
        self.text, self.start, self.end = text, start, end


class _FakeTranscription:
    def __init__(self, model, language="cs"):
        self.whisper_model = model
        self.language = language
        self.steps = []

    def update_step(self, msg):
        self.steps.append(msg)


@override_settings(WHISPER_DEVICE="mps", LOCAL_WORKER_PLATFORM="macos", WHISPER_LOCAL_FILES_ONLY=False)
class AppleSiliconTranscribeTests(SimpleTestCase):
    def setUp(self):
        self.snapshot = mock.MagicMock(return_value="/models/snap")
        patcher = mock.patch.dict(sys.modules, _fake_hf(self.snapshot))
        patcher.start()
        self.addCleanup(patcher.stop)
        diar = mock.patch.object(
            tasks, "diarize_and_merge",
            side_effect=lambda segs, path, label: [dict(s, speaker="SPEAKER_00") for s in segs],
        )
        self.diarize = diar.start()
        self.addCleanup(diar.stop)
        cancel = mock.patch.object(apple_silicon, "_raise_if_cancelled")
        self.cancel_check = cancel.start()
        self.addCleanup(cancel.stop)
        # 20 s of "audio" as a plain list (slicing works the same, numpy not needed)
        self.audio = list(range(20 * apple_silicon.SAMPLE_RATE))
        load = mock.patch.object(tasks, "load_audio_16k", return_value=self.audio)
        load.start()
        self.addCleanup(load.stop)
        # Default: silero-vad not installed -> one pass over the whole file
        vad = mock.patch.object(apple_silicon, "_speech_chunks", return_value=None)
        self.speech_chunks = vad.start()
        self.addCleanup(vad.stop)

    def test_whisper_turbo_uses_mlx_without_diarization(self):
        result = {"segments": [
            {"start": 0.0, "end": 1.234, "text": " Dobry den. "},
            {"start": 1.3, "end": 2.0, "text": "  "},
            {"start": 2.0, "end": 3.5, "text": "Jak se mate?"},
        ]}
        fakes = _fake_mlx_modules(whisper_result=result)
        with mock.patch.dict(sys.modules, fakes):
            text, segments = apple_silicon.transcribe(_FakeTranscription("turbo"), "/a.wav")

        self.assertEqual(text, "Dobry den. Jak se mate?")
        self.assertEqual(segments, [
            {"start": 0.0, "end": 1.23, "text": "Dobry den."},
            {"start": 2.0, "end": 3.5, "text": "Jak se mate?"},
        ])
        self.snapshot.assert_called_once_with(
            "mlx-community/whisper-large-v3-turbo", cache_dir=mock.ANY, local_files_only=False)
        kwargs = fakes["mlx_whisper"].transcribe.call_args.kwargs
        self.assertEqual(kwargs["path_or_hf_repo"], "/models/snap")
        self.assertEqual(kwargs["language"], "cs")
        self.diarize.assert_not_called()

    def test_whisper_decodes_each_speech_window_with_offsets(self):
        self.speech_chunks.return_value = [(1.0, 3.0), (10.0, 12.5)]
        fakes = _fake_mlx_modules()
        fakes["mlx_whisper"].transcribe.side_effect = [
            {"segments": [{"start": 0.0, "end": 1.5, "text": " Prvni. "}]},
            # end past the window is clamped to the window end
            {"segments": [{"start": 0.5, "end": 4.0, "text": "Druha."}, {"start": 2.0, "end": 2.2, "text": " "}]},
        ]
        transcription = _FakeTranscription("whisperx-large-v3")
        with mock.patch.dict(sys.modules, fakes):
            text, segments = apple_silicon.transcribe(transcription, "/a.wav")

        self.assertEqual(text, "Prvni. Druha.")
        self.assertEqual(segments, [
            {"start": 1.0, "end": 2.5, "text": "Prvni.", "speaker": "SPEAKER_00"},
            {"start": 10.5, "end": 12.5, "text": "Druha.", "speaker": "SPEAKER_00"},
        ])
        calls = fakes["mlx_whisper"].transcribe.call_args_list
        sr = apple_silicon.SAMPLE_RATE
        self.assertEqual(calls[0].args[0], self.audio[sr:3 * sr])
        self.assertEqual(calls[1].args[0], self.audio[10 * sr:int(12.5 * sr)])
        for call in calls:
            self.assertIs(call.kwargs["condition_on_previous_text"], False)
        # cancel is checked before every window and again before diarization
        self.assertEqual(self.cancel_check.call_count, 3)

    def test_no_speech_returns_no_segments(self):
        self.speech_chunks.return_value = []
        fakes = _fake_mlx_modules()
        with mock.patch.dict(sys.modules, fakes):
            text, segments = apple_silicon.transcribe(_FakeTranscription("turbo"), "/a.wav")
        self.assertEqual((text, segments), ("", []))
        fakes["mlx_whisper"].transcribe.assert_not_called()

    def test_whisperx_maps_to_mlx_large_v3_with_diarization(self):
        fakes = _fake_mlx_modules(whisper_result={"segments": [{"start": 0, "end": 1, "text": "Ahoj"}]})
        with mock.patch.dict(sys.modules, fakes):
            text, segments = apple_silicon.transcribe(_FakeTranscription("whisperx-large-v3"), "/a.wav")

        self.snapshot.assert_called_once_with(
            "mlx-community/whisper-large-v3-mlx", cache_dir=mock.ANY, local_files_only=False)
        self.diarize.assert_called_once()
        self.assertEqual(segments[0]["speaker"], "SPEAKER_00")
        self.assertEqual(text, "Ahoj")

    def test_parakeet_uses_sentences_and_diarization(self):
        model = mock.MagicMock()
        model.transcribe.return_value = types.SimpleNamespace(sentences=[
            _FakeSentence(" Dobry den. ", 0.08, 0.9),
            _FakeSentence("Jak se mate?", 1.0, 2.456),
        ])
        fakes = _fake_mlx_modules(parakeet_model=model)
        with mock.patch.dict(sys.modules, fakes):
            text, segments = apple_silicon.transcribe(_FakeTranscription("nvidia-parakeet"), "/a.wav")

        fakes["parakeet_mlx"].from_pretrained.assert_called_once_with("/models/snap")
        self.snapshot.assert_called_once_with(
            "mlx-community/parakeet-tdt-0.6b-v3", cache_dir=mock.ANY, local_files_only=False)
        model.transcribe.assert_called_once_with(
            "/a.wav",
            chunk_duration=apple_silicon.PARAKEET_CHUNK_SECONDS,
            overlap_duration=apple_silicon.PARAKEET_OVERLAP_SECONDS,
        )
        self.assertEqual(segments, [
            {"start": 0.08, "end": 0.9, "text": "Dobry den.", "speaker": "SPEAKER_00"},
            {"start": 1.0, "end": 2.46, "text": "Jak se mate?", "speaker": "SPEAKER_00"},
        ])
        self.assertEqual(text, "Dobry den. Jak se mate?")

    def test_cancel_before_diarization_stops_the_job(self):
        self.cancel_check.side_effect = RuntimeError("Transcription cancelled by user")
        fakes = _fake_mlx_modules(whisper_result={"segments": [{"start": 0, "end": 1, "text": "Ahoj"}]})
        with mock.patch.dict(sys.modules, fakes):
            with self.assertRaisesRegex(RuntimeError, "cancelled by user"):
                apple_silicon.transcribe(_FakeTranscription("whisperx-large-v3"), "/a.wav")
        self.diarize.assert_not_called()

    def test_unsupported_models_fail_with_clear_message(self):
        for model in ("nvidia-canary-1b-v2", "qwen3-asr-1.7b"):
            with self.subTest(model=model), mock.patch.dict(sys.modules, _fake_mlx_modules()):
                with self.assertRaisesRegex(Exception, "not supported on the macOS worker"):
                    apple_silicon.transcribe(_FakeTranscription(model), "/a.wav")


class MergeSpeechChunksTests(SimpleTestCase):
    def test_merges_regions_up_to_the_window_length(self):
        speech = [(0.0, 5.0), (6.0, 20.0), (21.0, 29.5), (31.0, 40.0), (41.0, 45.0)]
        self.assertEqual(apple_silicon.merge_speech_chunks(speech, 30.0), [(0.0, 29.5), (31.0, 45.0)])

    def test_long_region_stays_alone(self):
        speech = [(0.0, 2.0), (3.0, 40.0), (41.0, 42.0)]
        self.assertEqual(apple_silicon.merge_speech_chunks(speech, 30.0), [(0.0, 2.0), (3.0, 40.0), (41.0, 42.0)])

    def test_empty(self):
        self.assertEqual(apple_silicon.merge_speech_chunks([], 30.0), [])


class AppleSiliconPlatformTests(SimpleTestCase):
    @override_settings(WHISPER_DEVICE="cpu", LOCAL_WORKER_PLATFORM="")
    def test_linux_defaults(self):
        self.assertFalse(apple_silicon.is_mps_worker())
        self.assertFalse(apple_silicon.is_macos_platform())

    @override_settings(WHISPER_DEVICE="cpu", LOCAL_WORKER_PLATFORM="macos")
    def test_web_container_with_macos_worker(self):
        self.assertFalse(apple_silicon.is_mps_worker())
        self.assertTrue(apple_silicon.is_macos_platform())

    @override_settings(WHISPER_DEVICE="mps", LOCAL_WORKER_PLATFORM="")
    def test_mps_device_implies_macos(self):
        self.assertTrue(apple_silicon.is_mps_worker())
        self.assertTrue(apple_silicon.is_macos_platform())

    @override_settings(WHISPER_DEVICE="cpu", LOCAL_WORKER_PLATFORM="macos")
    def test_availability_in_web_container(self):
        self.assertTrue(is_whisper_model_available("nvidia-parakeet"))
        self.assertTrue(is_whisper_model_available("turbo"))
        self.assertFalse(is_whisper_model_available("nvidia-canary-1b-v2"))
        self.assertFalse(is_whisper_model_available("qwen3-asr-1.7b"))
        self.assertTrue(is_whisper_model_available("deepgram-nova3"))

    @override_settings(WHISPER_DEVICE="mps", WHISPER_LOCAL_FILES_ONLY=True)
    def test_availability_offline_worker_checks_cache(self):
        snap = mock.MagicMock(return_value="/snap")
        with mock.patch.dict(sys.modules, _fake_hf(snap)):
            self.assertTrue(is_whisper_model_available("large-v3"))
        snap.assert_called_once_with(
            "mlx-community/whisper-large-v3-mlx", cache_dir=mock.ANY, local_files_only=True)
        with mock.patch.dict(sys.modules, _fake_hf(mock.MagicMock(side_effect=FileNotFoundError))):
            self.assertFalse(is_whisper_model_available("large-v3"))


class MacosModelChoicesTests(TestCase):
    @override_settings(LOCAL_WORKER_PLATFORM="macos", WHISPER_DEVICE="cpu")
    def test_only_apple_silicon_models_offered(self):
        keys = [k for k, _ in SiteSettings.get().get_local_model_choices()]
        self.assertIn("nvidia-parakeet", keys)
        self.assertIn("turbo", keys)
        self.assertIn("whisperx-large-v3", keys)
        self.assertNotIn("nvidia-canary-1b-v2", keys)
        self.assertNotIn("qwen3-asr-1.7b", keys)

    @override_settings(LOCAL_WORKER_PLATFORM="macos", WHISPER_DEVICE="cpu")
    def test_enabled_list_is_intersected(self):
        site = SiteSettings.get()
        site.enabled_local_models = ["nvidia-canary-1b-v2", "nvidia-parakeet"]
        self.assertEqual([k for k, _ in site.get_local_model_choices()], ["nvidia-parakeet"])

    @override_settings(LOCAL_WORKER_PLATFORM="", WHISPER_DEVICE="cpu")
    def test_linux_unchanged(self):
        keys = [k for k, _ in SiteSettings.get().get_local_model_choices()]
        self.assertIn("nvidia-canary-1b-v2", keys)
        self.assertIn("qwen3-asr-1.7b", keys)


@skipUnless(HAS_NUMPY, "numpy not installed")
class LoadAudioTests(SimpleTestCase):
    def test_load_audio_16k_converts_pcm(self):
        import numpy as np
        pcm = np.array([0, 16384, -32768], dtype=np.int16).tobytes()
        with mock.patch("core.tasks.subprocess.run",
                        return_value=types.SimpleNamespace(stdout=pcm)) as run:
            audio = tasks.load_audio_16k("/a.m4a")
        self.assertEqual(audio.dtype, np.float32)
        self.assertEqual(audio.tolist(), [0.0, 0.5, -1.0])
        self.assertIn("16000", run.call_args.args[0])


class MacosDefaultModelTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        self.user = User.objects.create_user("mac-default", password="x")
        self.profile = self.user.profile

    @override_settings(LOCAL_WORKER_PLATFORM="macos", WHISPER_DEVICE="cpu")
    def test_unsupported_stored_default_falls_back(self):
        self.profile.default_model = "nvidia-canary-1b-v2"
        model = self.profile.effective_default_model
        self.assertIn(model, apple_silicon.MACOS_LOCAL_MODELS)

    @override_settings(LOCAL_WORKER_PLATFORM="macos", WHISPER_DEVICE="cpu")
    def test_supported_and_cloud_defaults_kept(self):
        for model in ("nvidia-parakeet", "deepgram-nova3"):
            self.profile.default_model = model
            self.assertEqual(self.profile.effective_default_model, model)

    @override_settings(LOCAL_WORKER_PLATFORM="", WHISPER_DEVICE="cpu")
    def test_linux_keeps_stored_default(self):
        self.profile.default_model = "nvidia-canary-1b-v2"
        self.assertEqual(self.profile.effective_default_model, "nvidia-canary-1b-v2")


class MacosRetryChunkTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import MediaFile, Transcription
        self.user = User.objects.create_user("mac-retry", password="x")
        self.client.force_login(self.user)
        # a single part can only be retried while the source file exists
        media = MediaFile.objects.create(
            owner=self.user, file="a.mp3", original_filename="a.mp3",
            mime_type="audio/mpeg", file_size=10, duration_seconds=1800)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=media, whisper_model="whisperx-large-v3", language="cs",
            failed_chunks=[{"index": 1, "error": "x"}])

    def _post(self):
        from django.urls import reverse
        return self.client.post(reverse("core:retry_failed_chunk", args=[self.t.pk, 1]))

    @override_settings(LOCAL_WORKER_PLATFORM="macos", SECURE_SSL_REDIRECT=False)
    def test_refused_on_macos_and_failed_entry_kept(self):
        with mock.patch("core.tasks.retry_single_chunk.delay") as delay:
            self._post()
        delay.assert_not_called()
        self.t.refresh_from_db()
        self.assertEqual(self.t.failed_chunks, [{"index": 1, "error": "x"}])

    @override_settings(LOCAL_WORKER_PLATFORM="", SECURE_SSL_REDIRECT=False)
    def test_linux_still_retries(self):
        with mock.patch("core.tasks.retry_single_chunk.delay") as delay:
            self._post()
        delay.assert_called_once()
        self.assertEqual(delay.call_args.args[:2], (str(self.t.pk), 1))

"""
Tests for transcribe_parakeet() without NeMo installed.

NeMo is injected as a fake module via sys.modules; ffmpeg and diarization are mocked.
"""
import os
import shutil
import sys
import tempfile
import types
from unittest import mock

from django.test import SimpleTestCase

from core import tasks


class _FakeHypothesis:
    def __init__(self, text, words):
        self.text = text
        self.timestamp = {"word": words}


def _fake_nemo(asr_model_mock):
    """Build a fake `nemo.collections.asr` package exposing ASRModel."""
    nemo = types.ModuleType("nemo")
    collections = types.ModuleType("nemo.collections")
    asr = types.ModuleType("nemo.collections.asr")
    models = types.ModuleType("nemo.collections.asr.models")
    models.ASRModel = asr_model_mock
    asr.models = models
    collections.asr = asr
    nemo.collections = collections
    return {
        "nemo": nemo,
        "nemo.collections": collections,
        "nemo.collections.asr": asr,
        "nemo.collections.asr.models": models,
    }


class TranscribeParakeetTests(SimpleTestCase):
    def setUp(self):
        self.model = mock.MagicMock()
        self.model.cuda.return_value = self.model
        self.model.transcribe.return_value = [
            _FakeHypothesis(
                "Dobry den. Jak se mate",
                [
                    {"word": "Dobry", "start": 0.1, "end": 0.4},
                    {"word": "den.", "start": 0.5, "end": 0.8},
                    {"word": "Jak", "start": 1.0, "end": 1.2},
                    {"word": "se", "start": 1.3, "end": 1.4},
                    {"word": "mate", "start": 1.5, "end": 1.9},
                ],
            )
        ]
        self.asr_model_cls = mock.MagicMock()
        self.asr_model_cls.restore_from.return_value = self.model
        self.asr_model_cls.from_pretrained.return_value = self.model
        self.converted_paths = []

        def fake_ffmpeg(src, dst):
            # Simulate ffmpeg writing a WAV file
            self.converted_paths.append(dst)
            with open(dst, "wb") as f:
                f.write(b"RIFF")
            return True

        fake_soundfile = mock.MagicMock()
        fake_soundfile.info.return_value.duration = 120.0

        self.patches = [
            mock.patch.dict(sys.modules, _fake_nemo(self.asr_model_cls)),
            mock.patch.object(tasks, "extract_audio_from_video", side_effect=fake_ffmpeg),
            mock.patch.object(tasks, "WHISPERX_HF_TOKEN", ""),
            mock.patch.object(tasks, "WHISPER_DEVICE", "cpu"),
            # Light test env has no ML libs
            mock.patch.dict(sys.modules, {"soundfile": fake_soundfile, "torch": mock.MagicMock()}),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_local_model_loaded_with_restore_from(self):
        models_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, models_dir, ignore_errors=True)
        model_dir = os.path.join(models_dir, "parakeet-tdt-0.6b-v3")
        os.makedirs(model_dir)
        expected = os.path.join(model_dir, "parakeet-tdt-0.6b-v3.nemo")
        with open(expected, "wb") as f:
            f.write(b"nemo")

        with mock.patch.object(tasks, "PARAKEET_MODELS_DIR", models_dir):
            tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.asr_model_cls.restore_from.assert_called_once_with(expected)
        self.asr_model_cls.from_pretrained.assert_not_called()

    def test_falls_back_to_hf_hub_when_no_local_model(self):
        with mock.patch.object(tasks, "PARAKEET_MODELS_DIR", ""):
            tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.asr_model_cls.from_pretrained.assert_called_once_with("nvidia/parakeet-tdt-0.6b-v3")
        self.asr_model_cls.restore_from.assert_not_called()

    def test_audio_converted_to_wav_before_transcribe_and_cleaned_up(self):
        with mock.patch.object(tasks, "PARAKEET_MODELS_DIR", ""):
            tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.assertEqual(len(self.converted_paths), 1)
        wav_path = self.converted_paths[0]
        self.assertTrue(wav_path.endswith(".wav"))
        self.model.transcribe.assert_called_once_with([wav_path], timestamps=True)
        self.assertFalse(os.path.exists(wav_path), "temp WAV must be removed after transcription")

    def test_segments_built_from_word_timestamps(self):
        with mock.patch.object(tasks, "PARAKEET_MODELS_DIR", ""):
            full_text, segments = tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.assertEqual(full_text, "Dobry den. Jak se mate")
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0]["text"], "Dobry den.")
        self.assertEqual(segments[0]["start"], 0.1)
        self.assertEqual(segments[0]["end"], 0.8)
        self.assertEqual(segments[1]["text"], "Jak se mate")

    def test_conversion_failure_raises(self):
        with mock.patch.object(tasks, "PARAKEET_MODELS_DIR", ""), \
                mock.patch.object(tasks, "extract_audio_from_video", return_value=False):
            with self.assertRaises(Exception) as ctx:
                tasks.transcribe_parakeet("/media/input.m4a", "cs")
        self.assertIn("WAV", str(ctx.exception))
        self.model.transcribe.assert_not_called()

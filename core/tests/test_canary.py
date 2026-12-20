"""
Tests for transcribe_canary() without NeMo installed.

Reuses the fake-NeMo fixture from the Parakeet tests. Canary differs from
Parakeet in four ways covered here: it needs an explicit source/target
language, it never switches attention mode, CUDA OOM is not retried, and each
chunk is decoded as short speech windows (issue #67).
"""
import os
import shutil
import sys
import tempfile
from unittest import mock

from django.test import SimpleTestCase

from core import tasks
from core.tests.test_parakeet import ParakeetTestBase, _FakeHypothesis


class CanaryTestBase(ParakeetTestBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(tasks, "CANARY_MODELS_DIR", "")
        p.start()
        self.addCleanup(p.stop)
        # One speech window per chunk unless a test says otherwise
        self.window_calls = []

        def fake_windows(wav_path, max_seconds, out_dir, prefix):
            self.window_calls.append((wav_path, max_seconds))
            return self.windows_for(wav_path, out_dir, prefix)

        p = mock.patch.object(tasks, "_speech_window_files", side_effect=fake_windows)
        p.start()
        self.addCleanup(p.stop)

    def windows_for(self, wav_path, out_dir, prefix):
        return [(os.path.join(out_dir, f"{prefix}_00000.wav"), 0.0, 2.0)]


class TranscribeCanaryTests(CanaryTestBase):
    def test_language_passed_as_source_and_target(self):
        tasks.transcribe_canary("/media/input.m4a", "en")

        self.assertEqual(len(self.converted_paths), 1)
        self.assertEqual(self.window_calls, [(self.converted_paths[0], tasks.CANARY_WINDOW_SECONDS)])
        window = os.path.join(os.path.dirname(self.converted_paths[0]), "win000_00000.wav")
        self.model.transcribe.assert_called_once_with(
            [window], source_lang="en", target_lang="en", timestamps=True, batch_size=1
        )

    def test_local_model_loaded_with_restore_from(self):
        models_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, models_dir, ignore_errors=True)
        model_dir = os.path.join(models_dir, "canary-1b-v2")
        os.makedirs(model_dir)
        expected = os.path.join(model_dir, "canary-1b-v2.nemo")
        with open(expected, "wb") as f:
            f.write(b"nemo")

        with mock.patch.object(tasks, "CANARY_MODELS_DIR", models_dir):
            tasks.transcribe_canary("/media/input.m4a", "cs")

        self.asr_model_cls.restore_from.assert_called_once_with(expected)
        self.asr_model_cls.from_pretrained.assert_not_called()

    def test_falls_back_to_hf_hub_when_no_local_model(self):
        tasks.transcribe_canary("/media/input.m4a", "cs")

        self.asr_model_cls.from_pretrained.assert_called_once_with("nvidia/canary-1b-v2")

    def test_segments_and_text(self):
        full_text, segments = tasks.transcribe_canary("/media/input.m4a", "cs")

        self.assertEqual(full_text, "Dobry den. Jak se mate")
        self.assertEqual([s["text"] for s in segments], ["Dobry den.", "Jak se mate"])

    def test_never_switches_attention_mode(self):
        with mock.patch.object(tasks, "get_audio_duration", return_value=20 * 60.0), \
                mock.patch.object(tasks, "_nemo_chunk_config", return_value=(60, 5)):
            tasks.transcribe_canary("/media/input.m4a", "cs")

        self.model.change_attention_model.assert_not_called()

    def test_cuda_oom_propagates_without_retry(self):
        oom = sys.modules["torch"].OutOfMemoryError
        self.model.transcribe.side_effect = oom("CUDA out of memory")

        with self.assertRaises(oom):
            tasks.transcribe_canary("/media/input.m4a", "cs")

        self.assertEqual(self.model.transcribe.call_count, 1)
        self.model.change_attention_model.assert_not_called()


class TranscribeCanaryChunkedTests(CanaryTestBase):
    chunk_config = (10, 10)
    duration = 1500.0

    def setUp(self):
        super().setUp()
        self.chunks = [
            ("/tmp/chunk_000.wav", 0, 610),
            ("/tmp/chunk_001.wav", 600, 1210),
            ("/tmp/chunk_002.wav", 1200, 1500),
        ]
        p = mock.patch("core.utils.split_audio", return_value=self.chunks)
        p.start()
        self.addCleanup(p.stop)
        self.model.transcribe.return_value = [
            # 8 s into each chunk: past the 5 s overlap midpoint, so every chunk keeps its word
            _FakeHypothesis("slovo", [{"word": "slovo", "start": 8.0, "end": 8.5}])
        ]

    def test_each_chunk_transcribed_with_language(self):
        full_text, segments = tasks.transcribe_canary("/media/long.m4a", "cs")

        self.assertEqual(self.model.transcribe.call_count, 3)
        self.assertEqual([c[0] for c in self.window_calls], [c[0] for c in self.chunks])
        for call in self.model.transcribe.call_args_list:
            self.assertEqual(call.kwargs["source_lang"], "cs")
            self.assertEqual(call.kwargs["target_lang"], "cs")
        self.assertEqual([s["start"] for s in segments], [8.0, 608.0, 1208.0])
        self.assertEqual(full_text, "slovo slovo slovo")


class CanarySpeechWindowTests(CanaryTestBase):
    def test_word_times_offset_by_window_start(self):
        self.windows_for = lambda wav, out, prefix: [
            (os.path.join(out, "a.wav"), 0.0, 2.0),
            (os.path.join(out, "b.wav"), 30.0, 32.0),
        ]
        self.model.transcribe.return_value = [
            _FakeHypothesis("Ano.", [{"word": "Ano.", "start": 0.1, "end": 0.4}]),
            _FakeHypothesis("Dobre.", [{"word": "Dobre.", "start": 0.2, "end": 0.6}]),
        ]

        full_text, segments = tasks.transcribe_canary("/media/input.m4a", "cs")

        self.assertEqual([(s["text"], s["start"]) for s in segments], [("Ano.", 0.1), ("Dobre.", 30.2)])
        self.assertEqual(full_text, "Ano. Dobre.")

    def test_windows_decoded_in_batches(self):
        n = tasks.SPEECH_WINDOW_BATCH + 2
        self.windows_for = lambda wav, out, prefix: [
            (os.path.join(out, f"w{k}.wav"), 10.0 * k, 10.0 * k + 5) for k in range(n)
        ]
        self.model.transcribe.side_effect = lambda paths, **kw: [
            _FakeHypothesis("x", [{"word": "x", "start": 1.0, "end": 1.2}]) for _ in paths
        ]

        full_text, _ = tasks.transcribe_canary("/media/input.m4a", "cs")

        sizes = [(len(c.args[0]), c.kwargs["batch_size"]) for c in self.model.transcribe.call_args_list]
        self.assertEqual(sizes, [(tasks.SPEECH_WINDOW_BATCH, tasks.SPEECH_WINDOW_BATCH), (2, 2)])
        self.assertEqual(full_text.split(), ["x"] * n)

    def test_no_speech_is_not_a_failure(self):
        self.windows_for = lambda wav, out, prefix: []
        report = {}

        full_text, segments = tasks.transcribe_canary("/media/input.m4a", "cs", chunk_report=report)

        self.model.transcribe.assert_not_called()
        self.assertEqual(report["failed"], [])
        self.assertEqual((full_text, segments), ("", []))

    def test_parakeet_does_not_use_windows(self):
        tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.assertEqual(self.window_calls, [])


class SpeechWindowFilesTests(SimpleTestCase):
    """_speech_window_files with faster-whisper faked (no ML libs in the light test env)."""

    def test_windows_cut_merged_and_written(self):
        import numpy as np
        import types
        import wave

        sr = 16000
        audio = np.zeros(60 * sr, dtype=np.float32)
        fw = types.ModuleType("faster_whisper")
        fw_audio = types.ModuleType("faster_whisper.audio")
        fw_vad = types.ModuleType("faster_whisper.vad")
        fw_audio.decode_audio = lambda path, sampling_rate: audio
        fw_vad.VadOptions = lambda **kw: kw
        seen = {}

        def stamps(a, opts, sampling_rate):
            seen["opts"] = opts
            # 1-4 s and 6-9 s merge into one window; 40-45 s is a window of its own
            return [{"start": 1 * sr, "end": 4 * sr}, {"start": 6 * sr, "end": 9 * sr},
                    {"start": 40 * sr, "end": 45 * sr}]

        fw_vad.get_speech_timestamps = stamps
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, ignore_errors=True)
        with mock.patch.dict(sys.modules, {"faster_whisper": fw, "faster_whisper.audio": fw_audio,
                                           "faster_whisper.vad": fw_vad}):
            files = tasks._speech_window_files("/x.wav", 20.0, out, "win000")

        self.assertEqual(seen["opts"], {"max_speech_duration_s": 20.0})
        self.assertEqual([(round(s, 1), round(e, 1)) for _, s, e in files], [(1.0, 9.0), (40.0, 45.0)])
        with wave.open(files[0][0]) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getnframes()), (sr, 1, 8 * sr))

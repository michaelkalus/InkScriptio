"""
Tests for transcribe_canary() without NeMo installed.

Reuses the fake-NeMo fixture from the Parakeet tests. Canary differs from
Parakeet in three ways covered here: it needs an explicit source/target
language, it never switches attention mode, and CUDA OOM is not retried.
"""
import os
import shutil
import sys
import tempfile
from unittest import mock

from core import tasks
from core.tests.test_parakeet import ParakeetTestBase, _FakeHypothesis


class CanaryTestBase(ParakeetTestBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(tasks, "CANARY_MODELS_DIR", "")
        p.start()
        self.addCleanup(p.stop)


class TranscribeCanaryTests(CanaryTestBase):
    def test_language_passed_as_source_and_target(self):
        tasks.transcribe_canary("/media/input.m4a", "en")

        self.assertEqual(len(self.converted_paths), 1)
        self.model.transcribe.assert_called_once_with(
            [self.converted_paths[0]], source_lang="en", target_lang="en", timestamps=True, batch_size=1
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
        for call, (path, _, _) in zip(self.model.transcribe.call_args_list, self.chunks):
            self.assertEqual(call.args[0], [path])
            self.assertEqual(call.kwargs["source_lang"], "cs")
            self.assertEqual(call.kwargs["target_lang"], "cs")
        self.assertEqual([s["start"] for s in segments], [8.0, 608.0, 1208.0])
        self.assertEqual(full_text, "slovo slovo slovo")

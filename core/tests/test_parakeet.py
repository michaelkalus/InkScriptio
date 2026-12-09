"""
Tests for transcribe_parakeet() without NeMo installed.

NeMo is injected as a fake module via sys.modules; ffmpeg, ffprobe, audio
splitting, SiteSettings and diarization are mocked.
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


class ParakeetTestBase(SimpleTestCase):
    chunk_config = (10, 5)  # minutes, overlap seconds
    duration = 120.0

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

        fake_torch = mock.MagicMock()
        fake_torch.OutOfMemoryError = type("OutOfMemoryError", (RuntimeError,), {})

        self.patches = [
            mock.patch.dict(sys.modules, _fake_nemo(self.asr_model_cls)),
            # Light test env has no ML libs
            mock.patch.dict(sys.modules, {"torch": fake_torch}),
            mock.patch.object(tasks, "extract_audio_from_video", side_effect=fake_ffmpeg),
            mock.patch.object(tasks, "get_audio_duration", return_value=self.duration),
            mock.patch.object(tasks, "_nemo_chunk_config", return_value=self.chunk_config),
            mock.patch.object(tasks, "WHISPERX_HF_TOKEN", ""),
            mock.patch.object(tasks, "WHISPER_DEVICE", "cpu"),
            mock.patch.object(tasks, "PARAKEET_MODELS_DIR", ""),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)


class TranscribeParakeetTests(ParakeetTestBase):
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
        tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.asr_model_cls.from_pretrained.assert_called_once_with("nvidia/parakeet-tdt-0.6b-v3")
        self.asr_model_cls.restore_from.assert_not_called()

    def test_audio_converted_to_wav_before_transcribe_and_cleaned_up(self):
        tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.assertEqual(len(self.converted_paths), 1)
        wav_path = self.converted_paths[0]
        self.assertTrue(wav_path.endswith(".wav"))
        self.model.transcribe.assert_called_once_with([wav_path], timestamps=True)
        self.assertFalse(os.path.exists(os.path.dirname(wav_path)), "temp work dir must be removed")
        self.model.change_attention_model.assert_not_called()

    def test_segments_built_from_word_timestamps(self):
        full_text, segments = tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.assertEqual(full_text, "Dobry den. Jak se mate")
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0]["text"], "Dobry den.")
        self.assertEqual(segments[0]["start"], 0.1)
        self.assertEqual(segments[0]["end"], 0.8)
        self.assertEqual(segments[1]["text"], "Jak se mate")

    def test_conversion_failure_raises(self):
        with mock.patch.object(tasks, "extract_audio_from_video", return_value=False):
            with self.assertRaises(Exception) as ctx:
                tasks.transcribe_parakeet("/media/input.m4a", "cs")
        self.assertIn("WAV", str(ctx.exception))
        self.model.transcribe.assert_not_called()

    def test_local_attention_for_single_pass_over_5_min(self):
        with mock.patch.object(tasks, "get_audio_duration", return_value=6 * 60.0), \
                mock.patch.object(tasks, "_nemo_chunk_config", return_value=(60, 5)):
            tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.model.change_attention_model.assert_called_once_with(
            self_attention_model="rel_pos_local_attn", att_context_size=[256, 256]
        )
        self.model.transcribe.assert_called_once()

    def test_cuda_oom_retries_chunk_with_local_attention(self):
        oom = sys.modules["torch"].OutOfMemoryError
        good = self.model.transcribe.return_value
        self.model.transcribe.side_effect = [oom("CUDA out of memory"), good]

        full_text, _ = tasks.transcribe_parakeet("/media/input.m4a", "cs")

        self.assertEqual(full_text, "Dobry den. Jak se mate")
        self.assertEqual(self.model.transcribe.call_count, 2)
        self.model.change_attention_model.assert_called_once()

    def test_cuda_oom_in_local_attention_propagates(self):
        oom = sys.modules["torch"].OutOfMemoryError
        self.model.transcribe.side_effect = oom("CUDA out of memory")
        with mock.patch.object(tasks, "get_audio_duration", return_value=6 * 60.0), \
                mock.patch.object(tasks, "_nemo_chunk_config", return_value=(60, 5)):
            with self.assertRaises(oom):
                tasks.transcribe_parakeet("/media/input.m4a", "cs")
        self.assertEqual(self.model.transcribe.call_count, 1)


class TranscribeParakeetChunkedTests(ParakeetTestBase):
    """Audio longer than chunk_duration_minutes is split; words in the overlap are de-duplicated."""
    chunk_config = (10, 10)   # 600 s chunks, 10 s overlap -> cut 5 s into the overlap
    duration = 1500.0

    def setUp(self):
        super().setUp()
        # split_audio returns (path, start, end) with the overlap appended to each chunk
        self.chunks = [
            ("/tmp/chunk_000.wav", 0, 610),
            ("/tmp/chunk_001.wav", 600, 1210),
            ("/tmp/chunk_002.wav", 1200, 1500),
        ]
        p = mock.patch("core.utils.split_audio", return_value=self.chunks)
        p.start()
        self.addCleanup(p.stop)

        def transcribe(paths, timestamps=True):
            idx = [c[0] for c in self.chunks].index(paths[0])
            if idx == 0:
                words = [
                    {"word": "a", "start": 1.0, "end": 1.5},
                    {"word": "b.", "start": 603.0, "end": 603.5},   # abs 603, before cut 605 -> kept
                    {"word": "c", "start": 607.0, "end": 607.5},    # abs 607, after cut -> dropped
                ]
            elif idx == 1:
                words = [
                    {"word": "c", "start": 7.0, "end": 7.5},        # abs 607 -> kept here
                    {"word": "x", "start": 2.0, "end": 2.5},        # abs 602 -> dropped (chunk 0 owns it)
                    {"word": "d.", "start": 300.0, "end": 300.5},   # abs 900
                    {"word": "e", "start": 608.0, "end": 608.5},    # abs 1208, after cut 1205 -> dropped
                ]
            else:
                words = [
                    {"word": "e", "start": 8.0, "end": 8.5},        # abs 1208 -> kept here
                    {"word": "f.", "start": 290.0, "end": 290.5},   # abs 1490
                ]
            return [_FakeHypothesis(" ".join(w["word"] for w in words), words)]

        self.model.transcribe.side_effect = transcribe

    def test_chunks_transcribed_once_each_with_single_model_load(self):
        tasks.transcribe_parakeet("/media/long.m4a", "cs")

        self.assertEqual(self.model.transcribe.call_count, 3)
        self.assertEqual(
            [c.args[0][0] for c in self.model.transcribe.call_args_list],
            [c[0] for c in self.chunks],
        )
        self.asr_model_cls.from_pretrained.assert_called_once()
        self.model.change_attention_model.assert_called_once()  # 10 min chunks > 5 min full-attention limit
        self.assertEqual(self.converted_paths, [], "chunked path must not pre-convert the whole file")

    def test_words_offset_and_deduplicated_in_overlap(self):
        full_text, segments = tasks.transcribe_parakeet("/media/long.m4a", "cs")

        self.assertEqual(full_text, "a b. c d. e f.")
        # every word here is followed by a pause > 0.5 s, so each becomes its own segment
        self.assertEqual([s["start"] for s in segments], [1.0, 603.0, 607.0, 900.0, 1208.0, 1490.0])
        self.assertEqual([s["text"] for s in segments], ["a", "b.", "c", "d.", "e", "f."])
        self.assertEqual(segments[-1]["end"], 1490.5)


class ClearNemoInstanceCachesTest(SimpleTestCase):
    """NeMo caches an instance method with lru_cache, which keeps layers on the GPU."""

    def _model(self):
        import functools

        class Layer:
            @functools.lru_cache()
            def mask(self, width):
                return width

        class Plain:
            pass

        class Model:
            def __init__(self):
                self.layers = [Layer(), Layer(), Plain()]

            def modules(self):
                return iter(self.layers)

        return Model(), Layer

    def test_cache_no_longer_references_the_layers(self):
        import gc
        import weakref
        from core.tasks import _clear_nemo_instance_caches

        model, layer_cls = self._model()
        for layer in model.layers[:2]:
            layer.mask(256)
        refs = [weakref.ref(layer) for layer in model.layers[:2]]
        self.assertEqual(layer_cls.mask.cache_info().currsize, 2)

        cleared = _clear_nemo_instance_caches(model)
        del model, layer
        gc.collect()

        self.assertEqual(cleared, 1)
        self.assertEqual(layer_cls.mask.cache_info().currsize, 0)
        self.assertTrue(all(ref() is None for ref in refs))

    def test_without_the_fix_the_cache_keeps_layers_alive(self):
        # Documents the NeMo behaviour the helper works around.
        import gc
        import weakref

        model, layer_cls = self._model()
        model.layers[0].mask(256)
        ref = weakref.ref(model.layers[0])
        del model
        gc.collect()
        self.assertIsNotNone(ref())
        layer_cls.mask.cache_clear()

    def test_model_without_cached_methods(self):
        from core.tasks import _clear_nemo_instance_caches

        class Model:
            def modules(self):
                return iter([object()])

        self.assertEqual(_clear_nemo_instance_caches(Model()), 0)

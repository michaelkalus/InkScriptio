"""
Tests for Parakeet Ultra: the weight conversion from the transformers layout
(core/parakeet_convert.py) and transcribe_parakeet_ultra() without NeMo.

The name mapping itself was checked against real weights: NVIDIA's transformers
export of parakeet-tdt-0.6b-v3 converts to its .nemo checkpoint bit for bit.
These tests pin that mapping and the safety checks around it.
"""
import os
import shutil
import tempfile
from unittest import mock

from django.test import SimpleTestCase

from core import parakeet_convert, tasks
from core.models import Transcription
from core.parakeet_convert import ConversionError, convert_state_dict, hf_to_nemo_key
from core.tests.test_parakeet import ParakeetTestBase


class _T:
    """Minimal stand-in for a tensor: shape, dtype and .to(dtype)."""

    def __init__(self, shape, dtype="f32", tag=""):
        self.shape = tuple(shape)
        self.dtype = dtype
        self.tag = tag

    def to(self, dtype):
        return _T(self.shape, dtype, self.tag)


# One instance of every transformers key pattern of ParakeetForTDT, with its
# NeMo counterpart (layer 0 stands for every encoder layer).
KEY_PAIRS = [
    ("encoder.subsampling.layers.0.weight", "encoder.pre_encode.conv.0.weight"),
    ("encoder.subsampling.layers.5.bias", "encoder.pre_encode.conv.5.bias"),
    ("encoder.subsampling.linear.weight", "encoder.pre_encode.out.weight"),
    ("encoder.layers.0.norm_feed_forward1.weight", "encoder.layers.0.norm_feed_forward1.weight"),
    ("encoder.layers.0.feed_forward1.linear1.weight", "encoder.layers.0.feed_forward1.linear1.weight"),
    ("encoder.layers.0.conv.pointwise_conv1.weight", "encoder.layers.0.conv.pointwise_conv1.weight"),
    ("encoder.layers.0.conv.depthwise_conv.weight", "encoder.layers.0.conv.depthwise_conv.weight"),
    ("encoder.layers.0.conv.norm.running_var", "encoder.layers.0.conv.batch_norm.running_var"),
    ("encoder.layers.0.conv.norm.num_batches_tracked", "encoder.layers.0.conv.batch_norm.num_batches_tracked"),
    ("encoder.layers.0.self_attn.q_proj.weight", "encoder.layers.0.self_attn.linear_q.weight"),
    ("encoder.layers.0.self_attn.k_proj.weight", "encoder.layers.0.self_attn.linear_k.weight"),
    ("encoder.layers.0.self_attn.v_proj.weight", "encoder.layers.0.self_attn.linear_v.weight"),
    ("encoder.layers.0.self_attn.o_proj.weight", "encoder.layers.0.self_attn.linear_out.weight"),
    ("encoder.layers.0.self_attn.relative_k_proj.weight", "encoder.layers.0.self_attn.linear_pos.weight"),
    ("encoder.layers.0.self_attn.bias_u", "encoder.layers.0.self_attn.pos_bias_u"),
    ("encoder.layers.0.self_attn.bias_v", "encoder.layers.0.self_attn.pos_bias_v"),
    ("encoder.layers.0.norm_out.bias", "encoder.layers.0.norm_out.bias"),
    ("decoder.embedding.weight", "decoder.prediction.embed.weight"),
    ("decoder.lstm.weight_ih_l1", "decoder.prediction.dec_rnn.lstm.weight_ih_l1"),
    ("decoder.decoder_projector.bias", "joint.pred.bias"),
    ("encoder_projector.weight", "joint.enc.weight"),
    ("joint.head.weight", "joint.joint_net.2.weight"),
]


class KeyMappingTests(SimpleTestCase):
    def test_every_pattern_maps_to_its_nemo_name(self):
        for hf_key, nemo_key in KEY_PAIRS:
            with self.subTest(hf_key=hf_key):
                self.assertEqual(hf_to_nemo_key(hf_key), nemo_key)

    def test_vad_head_is_ignored(self):
        self.assertIsNone(hf_to_nemo_key("vad_head.ctx.weight"))


class ConvertStateDictTests(SimpleTestCase):
    def setUp(self):
        self.hf = {hf: _T((2, 3), "f16", tag=hf) for hf, _ in KEY_PAIRS}
        self.hf["vad_head.out.bias"] = _T((1,), "f16")
        self.nemo = {nemo: _T((2, 3), "f32") for _, nemo in KEY_PAIRS}
        self.nemo["preprocessor.featurizer.fb"] = _T((1, 128, 257), "f32", tag="fb")

    def test_weights_taken_from_hf_in_nemo_dtype(self):
        out = convert_state_dict(self.hf, self.nemo)

        self.assertEqual(set(out), set(self.nemo))
        for hf_key, nemo_key in KEY_PAIRS:
            self.assertEqual(out[nemo_key].tag, hf_key)
            self.assertEqual(out[nemo_key].dtype, "f32")

    def test_preprocessor_kept_from_base_model(self):
        out = convert_state_dict(self.hf, self.nemo)

        self.assertIs(out["preprocessor.featurizer.fb"], self.nemo["preprocessor.featurizer.fb"])

    def test_missing_weight_raises(self):
        del self.hf["joint.head.weight"]

        with self.assertRaisesMessage(ConversionError, "missing"):
            convert_state_dict(self.hf, self.nemo)

    def test_unknown_tensor_raises(self):
        self.hf["encoder.extra.weight"] = _T((2, 3))

        with self.assertRaisesMessage(ConversionError, "no NeMo counterpart"):
            convert_state_dict(self.hf, self.nemo)

    def test_shape_mismatch_raises(self):
        self.hf["joint.head.weight"] = _T((8193, 640))

        with self.assertRaisesMessage(ConversionError, "does not match"):
            convert_state_dict(self.hf, self.nemo)

    def test_ignored_prefixes_are_documented(self):
        self.assertEqual(parakeet_convert.IGNORED_PREFIXES, ("vad_head.",))


class TranscribeParakeetUltraTests(ParakeetTestBase):
    def test_local_model_loaded_with_restore_from(self):
        models_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, models_dir, ignore_errors=True)
        os.makedirs(os.path.join(models_dir, "parakeet-ultra"))
        expected = os.path.join(models_dir, "parakeet-ultra", "parakeet-ultra.nemo")
        with open(expected, "wb") as f:
            f.write(b"nemo")

        with mock.patch.object(tasks, "PARAKEET_MODELS_DIR", models_dir):
            full_text, segments = tasks.transcribe_parakeet_ultra("/media/input.m4a", "cs")

        self.asr_model_cls.restore_from.assert_called_once_with(expected)
        self.asr_model_cls.from_pretrained.assert_not_called()
        self.model.transcribe.assert_called_once_with([self.converted_paths[0]], timestamps=True)
        self.assertEqual(full_text, "Dobry den. Jak se mate")

    def test_no_hub_fallback_without_local_model(self):
        with self.assertRaisesMessage(Exception, "parakeet-ultra/parakeet-ultra.nemo not found"):
            tasks.transcribe_parakeet_ultra("/media/input.m4a", "cs")

        self.asr_model_cls.from_pretrained.assert_not_called()


class ParakeetUltraModelChoiceTests(SimpleTestCase):
    def test_choice_and_chunk_retry_exclusion(self):
        self.assertEqual(Transcription.WhisperModel.PARAKEET_ULTRA, "parakeet-ultra")
        self.assertIn(Transcription.WhisperModel.PARAKEET_ULTRA, Transcription.CHUNK_RETRY_UNSUPPORTED_MODELS)

    def test_available_only_when_built(self):
        from core.utils import is_whisper_model_available as is_model_available

        models_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, models_dir, ignore_errors=True)
        with mock.patch("core.apple_silicon.is_macos_platform", return_value=False), \
                self.settings(PARAKEET_MODELS_DIR=models_dir):
            self.assertFalse(is_model_available("parakeet-ultra"))
            os.makedirs(os.path.join(models_dir, "parakeet-ultra"))
            path = os.path.join(models_dir, "parakeet-ultra", "parakeet-ultra.nemo")
            open(path, "wb").close()
            self.assertFalse(is_model_available("parakeet-ultra"))  # empty file is not a checkpoint
            _write_nemo(path)
            self.assertTrue(is_model_available("parakeet-ultra"))

    def test_offered_in_forms_only_when_built(self):
        from core.models import SiteSettings

        models_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, models_dir, ignore_errors=True)
        site = SiteSettings(enabled_local_models=[])
        with mock.patch("core.apple_silicon.is_macos_platform", return_value=False), \
                self.settings(PARAKEET_MODELS_DIR=models_dir):
            keys = [k for k, _ in site.get_local_model_choices()]
            self.assertNotIn("parakeet-ultra", keys)
            self.assertIn("turbo", keys)
            os.makedirs(os.path.join(models_dir, "parakeet-ultra"))
            _write_nemo(os.path.join(models_dir, "parakeet-ultra", "parakeet-ultra.nemo"))
            keys = [k for k, _ in site.get_local_model_choices()]
            self.assertIn("parakeet-ultra", keys)


def _write_nemo(path, members=("model_config.yaml", "model_weights.ckpt"), payload=b"x" * 4096, mode="w:"):
    import io
    import tarfile
    with tarfile.open(path, mode) as tar:
        for name in members:
            info = tarfile.TarInfo("./" + name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))


class CompleteNemoTests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "m.nemo")

    def test_whole_archive(self):
        _write_nemo(self.path)
        self.assertTrue(parakeet_convert.is_complete_nemo(self.path))

    def test_truncated_archive(self):
        _write_nemo(self.path)
        size = os.path.getsize(self.path)
        with open(self.path, "r+b") as fh:
            fh.truncate(size // 2)
        self.assertFalse(parakeet_convert.is_complete_nemo(self.path))

    def test_missing_weights(self):
        _write_nemo(self.path, members=("model_config.yaml",))
        self.assertFalse(parakeet_convert.is_complete_nemo(self.path))

    def test_not_an_archive(self):
        with open(self.path, "wb") as fh:
            fh.write(b"not a tar file" * 100)
        self.assertFalse(parakeet_convert.is_complete_nemo(self.path))

    def test_missing_file(self):
        self.assertFalse(parakeet_convert.is_complete_nemo(self.path))

    def test_gzip_archive(self):
        _write_nemo(self.path, mode="w:gz")
        self.assertTrue(parakeet_convert.is_complete_nemo(self.path))

    def test_directories_with_the_right_names(self):
        import tarfile
        with tarfile.open(self.path, "w:") as tar:
            for name in ("model_config.yaml", "model_weights.ckpt"):
                info = tarfile.TarInfo("./" + name)
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
        self.assertFalse(parakeet_convert.is_complete_nemo(self.path))

    def test_empty_weights(self):
        _write_nemo(self.path, payload=b"")
        self.assertFalse(parakeet_convert.is_complete_nemo(self.path))

    def test_cut_after_last_member(self):
        _write_nemo(self.path)
        # 2 headers + 2 x 4096 bytes of data: cut right after the last payload, no end blocks
        with open(self.path, "r+b") as fh:
            fh.truncate(2 * 512 + 2 * 4096)
        self.assertFalse(parakeet_convert.is_complete_nemo(self.path))


class UltraPolicyReasonTests(SimpleTestCase):
    def test_unbuilt_ultra_is_reported_missing_not_disallowed(self):
        from core.models import SiteSettings
        from core.transcription_policy import _enabled_local

        models_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, models_dir, ignore_errors=True)
        site = SiteSettings(enabled_local_models=["turbo", "parakeet-ultra"])
        with mock.patch("core.apple_silicon.is_macos_platform", return_value=False), \
                self.settings(PARAKEET_MODELS_DIR=models_dir):
            self.assertIn("parakeet-ultra", _enabled_local(site))
            self.assertNotIn("parakeet-ultra", [k for k, _ in site.get_local_model_choices()])

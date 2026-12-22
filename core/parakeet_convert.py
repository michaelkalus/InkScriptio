"""
Load Parakeet TDT weights published in the Hugging Face transformers layout
(``ParakeetForTDT``, model.safetensors) into the NeMo model of the same
architecture.

Used for Moondream's Parakeet Ultra (moondream/parakeet-ultra, CC-BY-4.0), a
post-trained nvidia/parakeet-tdt-0.6b-v3 with the same architecture and
tokenizer that is published only in the transformers layout. The NeMo
checkpoint of parakeet-tdt-0.6b-v3 provides the model config, tokenizer and
preprocessor; only the weights are replaced. The result runs through the
ordinary NeMo pipeline (core/tasks.py:_transcribe_nemo).

The name mapping is exact: converting NVIDIA's own transformers export of
parakeet-tdt-0.6b-v3 reproduces the weights of its .nemo checkpoint bit for bit
(checked when the mapping was written).
"""
import os
import re

# Moondream's voice-activity head, used only by its own runtime to cut audio
# at pauses. NeMo has no such module; our pipeline chunks audio itself.
IGNORED_PREFIXES = ("vad_head.",)

# NeMo-only buffers that the transformers layout does not carry: the mel
# filterbank and window of the preprocessor. They stay as in the base model.
NEMO_ONLY_PREFIXES = ("preprocessor.",)

# (pattern, replacement) applied in order to a transformers key
_RULES = [
    (r"^encoder\.subsampling\.layers\.", "encoder.pre_encode.conv."),
    (r"^encoder\.subsampling\.linear\.", "encoder.pre_encode.out."),
    (r"\.conv\.norm\.", ".conv.batch_norm."),
    (r"\.self_attn\.q_proj\.", ".self_attn.linear_q."),
    (r"\.self_attn\.k_proj\.", ".self_attn.linear_k."),
    (r"\.self_attn\.v_proj\.", ".self_attn.linear_v."),
    (r"\.self_attn\.o_proj\.", ".self_attn.linear_out."),
    (r"\.self_attn\.relative_k_proj\.", ".self_attn.linear_pos."),
    (r"\.self_attn\.bias_u$", ".self_attn.pos_bias_u"),
    (r"\.self_attn\.bias_v$", ".self_attn.pos_bias_v"),
    (r"^decoder\.embedding\.", "decoder.prediction.embed."),
    (r"^decoder\.lstm\.", "decoder.prediction.dec_rnn.lstm."),
    (r"^decoder\.decoder_projector\.", "joint.pred."),
    (r"^encoder_projector\.", "joint.enc."),
    (r"^joint\.head\.", "joint.joint_net.2."),
]


class ConversionError(Exception):
    """The weights do not fit the NeMo model (missing, unknown or reshaped tensors)."""


def hf_to_nemo_key(name: str):
    """NeMo state-dict key for a transformers key, None for ignored tensors."""
    if name.startswith(IGNORED_PREFIXES):
        return None
    for pattern, repl in _RULES:
        name = re.sub(pattern, repl, name)
    return name


def convert_state_dict(hf_state: dict, nemo_state: dict) -> dict:
    """
    Return a full NeMo state dict with every tensor taken from ``hf_state``.

    ``nemo_state`` is the state dict of the base NeMo model: it supplies the
    preprocessor buffers and the target dtypes and shapes. Raises
    ConversionError unless every NeMo weight is covered exactly once and every
    transformers tensor (apart from the ignored ones) has a place.
    """
    converted = {}
    unknown = []
    for hf_key, tensor in hf_state.items():
        nemo_key = hf_to_nemo_key(hf_key)
        if nemo_key is None:
            continue
        if nemo_key not in nemo_state:
            unknown.append(hf_key)
            continue
        if nemo_key in converted:
            raise ConversionError(f"two tensors map to {nemo_key}")
        target = nemo_state[nemo_key]
        if tuple(tensor.shape) != tuple(target.shape):
            raise ConversionError(
                f"{hf_key}: shape {tuple(tensor.shape)} does not match {nemo_key} {tuple(target.shape)}")
        converted[nemo_key] = tensor.to(target.dtype)
    if unknown:
        raise ConversionError(f"{len(unknown)} tensors have no NeMo counterpart, e.g. {unknown[:3]}")

    missing = [k for k in nemo_state if k not in converted and not k.startswith(NEMO_ONLY_PREFIXES)]
    if missing:
        raise ConversionError(f"{len(missing)} NeMo weights are missing, e.g. {missing[:3]}")

    for key, tensor in nemo_state.items():
        if key.startswith(NEMO_ONLY_PREFIXES):
            converted[key] = tensor
    return converted


NEMO_REQUIRED_MEMBERS = ("model_config.yaml", "model_weights.ckpt")


def is_complete_nemo(path: str) -> bool:
    """True when path is a whole .nemo archive (tar) holding config and weights.

    The config and weights must be non-empty regular files. For a plain tar (what
    NeMo writes) only the headers are read: a copy cut short either fails to parse,
    has a member that ends past the end of the file, or lacks the end-of-archive
    blocks. A gzip-compressed archive (NeMo can read those too) has to be read
    through, and sizes are checked against the decompressed stream.
    """
    import tarfile
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            gzipped = fh.read(2) == b"\x1f\x8b"
        found = {}
        end = 0
        with tarfile.open(path, "r:gz" if gzipped else "r:") as tar:
            for member in tar:
                end = max(end, member.offset_data + -(-member.size // 512) * 512)
                if not gzipped and end > size:
                    return False
                name = os.path.basename(member.name)
                if name in NEMO_REQUIRED_MEMBERS and member.isfile() and member.size > 0:
                    found[name] = True
    except (OSError, tarfile.TarError, EOFError, ValueError):
        return False
    if not gzipped and size < end + 2 * 512:
        return False  # end-of-archive blocks missing
    return all(found.get(name) for name in NEMO_REQUIRED_MEMBERS)

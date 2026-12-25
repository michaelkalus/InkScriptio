"""Which model the live local engine really loads for a chosen model key.

Kept free of audio dependencies so the WebSocket consumer can check the loaded
model without importing the engine.
"""

# Mapping from UI model names to faster-whisper model identifiers.
# WhisperX model names use a different convention than faster-whisper;
# the streaming engine always uses faster-whisper directly.
LIVE_MODEL_MAP = {
    'whisperx-large-v3': 'large-v3',
}


def loaded_model_name(model_key: str) -> str:
    """The faster-whisper model the live engine loads for a chosen model key.

    Only the chosen key is authorised; the loaded model is a dependency that has
    to be available (loaded_model_available).
    """
    return LIVE_MODEL_MAP.get(model_key, model_key)


def loaded_model_available(model_key: str) -> bool:
    """True when the files the live engine loads for this key can be used."""
    from core import transcription_policy
    return transcription_policy.is_whisper_model_available(loaded_model_name(model_key))


def offered_local(site) -> list:
    """(key, label) of the local models the record page offers.

    Only models that can start now. Keys that load the same model are offered
    once: live they do the same, and the mapped key (WhisperX) also assigns
    speakers when the whole recording has to be transcribed again.
    """
    from core import transcription_policy
    from core.models import Transcription
    labels = dict(Transcription.WhisperModel.choices)
    offered = {}
    for key, _label in site.get_live_local_model_choices():
        if not (transcription_policy.is_whisper_model_available(key) and loaded_model_available(key)):
            continue
        loaded = loaded_model_name(key)
        if loaded not in offered or key != loaded:
            offered[loaded] = key
    return [(key, labels[loaded]) for loaded, key in offered.items()]


def offered_cloud(site) -> list:
    """(key, label) of the live cloud models that are also enabled in general."""
    enabled = {key for key, _label in site.get_cloud_model_choices()}
    return [(key, label) for key, label in site.get_live_cloud_model_choices() if key in enabled]

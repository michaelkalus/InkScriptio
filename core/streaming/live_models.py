"""Which model the live local engine really loads for a chosen model key.

Kept free of audio dependencies so the WebSocket consumer can authorise the
loaded model without importing the engine.
"""

# Mapping from UI model names to faster-whisper model identifiers.
# WhisperX model names use a different convention than faster-whisper;
# the streaming engine always uses faster-whisper directly.
LIVE_MODEL_MAP = {
    'whisperx-large-v3': 'large-v3',
}


def loaded_model_name(model_key: str) -> str:
    """The faster-whisper model the live engine loads for a chosen model key.

    The consumer authorises this model as well as the chosen key.
    """
    return LIVE_MODEL_MAP.get(model_key, model_key)

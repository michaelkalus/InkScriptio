"""
Utility functions for the core app.
"""
import os
import logging
from django.conf import settings

logger = logging.getLogger(__name__)


def get_whisper_config():
    """Get Whisper configuration from settings."""
    return {
        'models_dir': getattr(settings, 'WHISPER_MODELS_DIR', None),
        'local_files_only': getattr(settings, 'WHISPER_LOCAL_FILES_ONLY', False),
        'default_model': getattr(settings, 'WHISPER_DEFAULT_MODEL', 'base'),
    }


def is_whisper_model_available(model_size: str) -> bool:
    """
    Check if a Whisper model is available locally.

    Returns True if:
    - local_files_only is False (models will be downloaded on demand)
    - local_files_only is True and the model exists in models_dir
    - it is a cloud-based model or placeholder
    """
    # Cloud models and placeholders are always "available" for the dispatcher
    if model_size in ['openai-whisper', 'google-stt', 'nvidia-parakeet']:
        return True

    config = get_whisper_config()

    # If not in offline mode, models will be downloaded as needed
    if not config['local_files_only']:
        return True

    models_dir = config['models_dir']
    if not models_dir:
        return False

    # Check if model directory exists
    # faster-whisper stores models in subdirectories named like "models--Systran--faster-whisper-base"
    model_patterns = [
        f"models--Systran--faster-whisper-{model_size}",
        f"faster-whisper-{model_size}",
        model_size,
    ]

    for pattern in model_patterns:
        model_path = os.path.join(models_dir, pattern)
        if os.path.isdir(model_path):
            # Check if it contains the model files
            model_bin = os.path.join(model_path, "model.bin")
            snapshots_dir = os.path.join(model_path, "snapshots")
            if os.path.exists(model_bin) or os.path.isdir(snapshots_dir):
                return True

    return False


def get_available_models() -> list:
    """Get list of locally available Whisper models."""
    config = get_whisper_config()

    if not config['local_files_only']:
        # All models available via download
        return ['tiny', 'base', 'small', 'medium', 'large-v3']

    models_dir = config['models_dir']
    if not models_dir or not os.path.isdir(models_dir):
        return []

    available = []
    all_models = ['tiny', 'base', 'small', 'medium', 'large-v3']

    for model in all_models:
        if is_whisper_model_available(model):
            available.append(model)

    return available


def check_whisper_configuration() -> dict:
    """
    Check Whisper configuration and return status.

    Returns dict with:
    - ok: bool - whether configuration is valid
    - message: str - status message
    - available_models: list - list of available models
    """
    config = get_whisper_config()

    # If not in offline mode, everything is OK
    if not config['local_files_only']:
        return {
            'ok': True,
            'message': 'Online mode - models will be downloaded as needed',
            'available_models': ['tiny', 'base', 'small', 'medium', 'large-v3'],
            'offline_mode': False,
        }

    # Offline mode - check models directory
    models_dir = config['models_dir']

    if not models_dir:
        return {
            'ok': False,
            'message': 'WHISPER_LOCAL_FILES_ONLY=True but WHISPER_MODELS_DIR is not set',
            'available_models': [],
            'offline_mode': True,
        }

    if not os.path.isdir(models_dir):
        return {
            'ok': False,
            'message': f'WHISPER_LOCAL_FILES_ONLY=True but models directory does not exist: {models_dir}',
            'available_models': [],
            'offline_mode': True,
        }

    available = get_available_models()

    if not available:
        return {
            'ok': False,
            'message': f'WHISPER_LOCAL_FILES_ONLY=True but no models found in: {models_dir}. Run: python scripts/download_models.py',
            'available_models': [],
            'offline_mode': True,
        }

    return {
        'ok': True,
        'message': f'Offline mode - {len(available)} model(s) available: {", ".join(available)}',
        'available_models': available,
        'offline_mode': True,
    }


def log_whisper_status():
    """Log Whisper configuration status at startup."""
    status = check_whisper_configuration()

    if status['ok']:
        logger.info(f"[Inkscriptio] Whisper: {status['message']}")
    else:
        logger.error(f"[Inkscriptio] Whisper configuration error: {status['message']}")

    return status

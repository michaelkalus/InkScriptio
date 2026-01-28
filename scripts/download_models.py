#!/usr/bin/env python
"""
Script to download Whisper models for offline use.
Run this before enabling WHISPER_LOCAL_FILES_ONLY=True
"""
import os
import sys

# Add the project root to path so we can import settings
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')

import django
django.setup()

from django.conf import settings
from faster_whisper import WhisperModel


def download_model(model_size: str, download_root: str):
    """Download a single model."""
    print(f"Downloading model: {model_size}...")

    # This will download the model if not present
    model = WhisperModel(
        model_size,
        device="cpu",
        compute_type="int8",
        download_root=download_root,
        local_files_only=False  # Allow download
    )

    print(f"Model {model_size} ready!")
    return model


def main():
    # Get models directory from settings
    models_dir = getattr(settings, 'WHISPER_MODELS_DIR', './models/whisper')

    # Create directory if not exists
    os.makedirs(models_dir, exist_ok=True)

    # Models to download - adjust as needed
    models_to_download = ["base", "small", "medium"]

    # Allow command-line override
    if len(sys.argv) > 1:
        models_to_download = sys.argv[1:]

    print(f"Download directory: {models_dir}")
    print(f"Models to download: {models_to_download}")
    print("-" * 40)

    for model_size in models_to_download:
        try:
            download_model(model_size, models_dir)
        except Exception as e:
            print(f"Error downloading {model_size}: {e}")

    print("-" * 40)
    print("Done! You can now set WHISPER_LOCAL_FILES_ONLY=True in .env")


if __name__ == "__main__":
    main()

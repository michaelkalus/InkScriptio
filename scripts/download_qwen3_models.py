#!/usr/bin/env python
"""
Script to download Qwen3-ASR model for offline use.

Usage:
    python scripts/download_qwen3_models.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')

import django
django.setup()

from django.conf import settings


def download_model():
    """Download Qwen3-ASR-1.7B model from HuggingFace."""
    models_dir = getattr(settings, 'QWEN3_MODELS_DIR', './models/qwen3')
    os.makedirs(models_dir, exist_ok=True)

    model_name = "Qwen/Qwen3-ASR-1.7B"
    local_dir = os.path.join(models_dir, "Qwen3-ASR-1.7B")

    print(f"Download directory: {local_dir}")
    print(f"Downloading {model_name} from HuggingFace...")
    print("-" * 40)

    try:
        from huggingface_hub import snapshot_download

        snapshot_download(
            repo_id=model_name,
            local_dir=local_dir,
            local_dir_use_symlinks=False,
        )

        print("-" * 40)
        print(f"Model downloaded to: {local_dir}")
        print("You can now use 'Qwen3-ASR 1.7B' in the transcription settings.")

    except Exception as e:
        print(f"Error downloading model: {e}")
        print("Make sure huggingface_hub is installed: pip install huggingface_hub")
        sys.exit(1)


if __name__ == "__main__":
    download_model()

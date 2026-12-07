#!/usr/bin/env python
"""
Script to download NVIDIA Parakeet TDT 0.6B model for offline use.

Usage:
    python scripts/download_parakeet_models.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')

import django
django.setup()

from django.conf import settings


def download_model():
    """Download nvidia/parakeet-tdt-0.6b-v3 from HuggingFace."""
    models_dir = getattr(settings, 'PARAKEET_MODELS_DIR', './models/parakeet')
    os.makedirs(models_dir, exist_ok=True)

    model_name = "nvidia/parakeet-tdt-0.6b-v3"
    local_dir = os.path.join(models_dir, "parakeet-tdt-0.6b-v3")

    print(f"Download directory: {local_dir}")
    print(f"Downloading {model_name} from HuggingFace...")
    print("-" * 40)

    try:
        from huggingface_hub import snapshot_download

        # Only the .nemo checkpoint is used (ASRModel.restore_from); skip the
        # safetensors/GGUF variants (~3 GB) that the HF repo also contains.
        snapshot_download(
            repo_id=model_name,
            local_dir=local_dir,
            allow_patterns=["*.nemo", "README.md"],
        )

        print("-" * 40)
        print(f"Model downloaded to: {local_dir}")
        print("You can now use 'NVIDIA Parakeet TDT 0.6B' in the transcription settings.")

    except Exception as e:
        print(f"Error downloading model: {e}")
        print("Make sure huggingface_hub is installed: pip install huggingface_hub")
        sys.exit(1)


if __name__ == "__main__":
    download_model()

#!/usr/bin/env python
"""
Script to download Pyannote models for offline diarization.
Requires WHISPERX_HF_TOKEN in .env (HuggingFace token with pyannote access).

Before running:
1. Create a HuggingFace account at https://huggingface.co
2. Accept the terms for these models:
   - https://huggingface.co/pyannote/segmentation-3.0
   - https://huggingface.co/pyannote/speaker-diarization-3.1
3. Create an access token at https://huggingface.co/settings/tokens
4. Add WHISPERX_HF_TOKEN=your_token to your .env file
"""
import os
import sys

# Add the project root to path so we can import settings
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')

import django
django.setup()

from django.conf import settings


def download_pyannote_models():
    """Download pyannote models to local cache."""
    hf_token = getattr(settings, 'WHISPERX_HF_TOKEN', None)
    if not hf_token:
        print("ERROR: WHISPERX_HF_TOKEN not found in settings/.env")
        print("You need a HuggingFace token with access to pyannote models.")
        print("See the docstring at the top of this file for instructions.")
        sys.exit(1)

    models_dir = getattr(settings, 'PYANNOTE_MODELS_DIR', './models/pyannote')
    os.makedirs(models_dir, exist_ok=True)

    # Set HuggingFace cache to our local directory
    os.environ['HF_HOME'] = models_dir
    os.environ['HUGGINGFACE_HUB_CACHE'] = models_dir

    print(f"Download directory: {models_dir}")
    print(f"HF Token: {hf_token[:8]}...{hf_token[-4:]}")
    print("-" * 50)

    # Models required for diarization
    models_to_download = [
        "pyannote/segmentation-3.0",
        "pyannote/speaker-diarization-3.1",
    ]

    try:
        from pyannote.audio import Pipeline
        import torch
    except ImportError:
        print("ERROR: pyannote.audio not installed. Run: pip install pyannote.audio")
        sys.exit(1)

    # Patch torch.load for PyTorch 2.6+ compatibility
    original_load = torch.load
    def patched_load(*args, **kwargs):
        if 'weights_only' not in kwargs:
            kwargs['weights_only'] = False
        return original_load(*args, **kwargs)
    torch.load = patched_load

    for model_name in models_to_download:
        print(f"\nDownloading: {model_name}...")
        try:
            pipeline = Pipeline.from_pretrained(
                model_name,
                use_auth_token=hf_token,
                cache_dir=models_dir
            )
            print(f"  OK: {model_name}")
        except Exception as e:
            print(f"  ERROR: {e}")
            if "401" in str(e) or "403" in str(e):
                print("  -> Check that you accepted the model terms on HuggingFace")
                print(f"  -> Visit: https://huggingface.co/{model_name}")

    # Restore original torch.load
    torch.load = original_load

    print("\n" + "-" * 50)
    print("Done! Models cached in:", models_dir)
    print("\nDirectory contents:")
    for item in os.listdir(models_dir):
        print(f"  - {item}")


if __name__ == "__main__":
    download_pyannote_models()

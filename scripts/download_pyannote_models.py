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

    # The cache diarization reads at run time: core/tasks.py loads the pipeline
    # without cache_dir, so pyannote uses $PYANNOTE_CACHE or ~/.cache/torch/pyannote
    # (/root/.cache/torch/pyannote = ./data/torch_cache in Docker). Downloading
    # anywhere else (PYANNOTE_MODELS_DIR used to be passed here) left the pipeline
    # where nothing looked for it.
    models_dir = os.environ.get('PYANNOTE_CACHE') or os.path.expanduser('~/.cache/torch/pyannote')
    os.makedirs(models_dir, exist_ok=True)

    print(f"Download directory: {models_dir}")
    print(f"HF Token: {hf_token[:8]}...{hf_token[-4:]}")
    print("-" * 50)

    # Models required for diarization: (repository, kind). segmentation-3.0 is a
    # model, not a pipeline - loading it with Pipeline.from_pretrained printed a
    # confusing "ERROR: 'pipeline'" (the diarization pipeline fetches it anyway).
    models_to_download = [
        ("pyannote/segmentation-3.0", "model"),
        ("pyannote/speaker-diarization-3.1", "pipeline"),
    ]

    try:
        from pyannote.audio import Model, Pipeline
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

    failed = []
    for model_name, kind in models_to_download:
        print(f"\nDownloading: {model_name}...")
        loader = Model if kind == "model" else Pipeline
        try:
            loader.from_pretrained(
                model_name,
                use_auth_token=hf_token,
                cache_dir=models_dir,
            )
            print(f"  OK: {model_name}")
        except Exception as e:
            failed.append(model_name)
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
    if failed:
        # non-zero, so the entrypoint warns and the next start tries again
        print("\nFailed:", ", ".join(failed))
        sys.exit(1)


if __name__ == "__main__":
    download_pyannote_models()

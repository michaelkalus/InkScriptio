#!/usr/bin/env python
"""
Download Moondream's Parakeet Ultra and build a NeMo checkpoint from it.

Parakeet Ultra (moondream/parakeet-ultra, CC-BY-4.0) is a post-trained
nvidia/parakeet-tdt-0.6b-v3 with the same architecture and tokenizer. It is
published only in the Hugging Face transformers layout, so this script takes
the NeMo checkpoint of parakeet-tdt-0.6b-v3 (downloaded too when missing),
replaces its weights with Ultra's (core/parakeet_convert.py) and saves the
result as PARAKEET_MODELS_DIR/parakeet-ultra/parakeet-ultra.nemo (~2.5 GB).
Needs NeMo; run it where the transcription worker runs (celery-local).

Usage:
    python scripts/download_parakeet_ultra_models.py
"""
import fcntl
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')

import django
django.setup()

from django.conf import settings

ULTRA_REPO = "moondream/parakeet-ultra"
# Pinned so that a published change of the weights never alters the model
# silently; update together with the measurements in the hardware guide.
ULTRA_REVISION = "73175eb7aeb0d82f1e2a6b53b3aabc10a90bcd0b"
BASE_REPO = "nvidia/parakeet-tdt-0.6b-v3"
# Pinned for the same reason; the conversion checks every tensor name and shape against it
BASE_REVISION = "541d1f99c6b0c3cd0b11a95167540bb8edefd82b"
BASE_SUBDIR = "parakeet-tdt-0.6b-v3"
BASE_FILE = "parakeet-tdt-0.6b-v3.nemo"
OUT_SUBDIR = "parakeet-ultra"
OUT_FILE = "parakeet-ultra.nemo"


def build_model():
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file
    import nemo.collections.asr as nemo_asr

    from core.parakeet_convert import convert_state_dict, is_complete_nemo

    models_dir = getattr(settings, 'PARAKEET_MODELS_DIR', './models/parakeet')
    base_dir = os.path.join(models_dir, BASE_SUBDIR)
    base_path = os.path.join(base_dir, BASE_FILE)
    out_dir = os.path.join(models_dir, OUT_SUBDIR)
    out_path = os.path.join(out_dir, OUT_FILE)
    os.makedirs(out_dir, exist_ok=True)

    # One build at a time: a second run waits, then finds the finished file
    with open(os.path.join(out_dir, ".build.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Work dirs of an earlier build that was killed; no other build runs now
        for name in os.listdir(out_dir):
            if name == ".download" or name.startswith(".download-"):
                shutil.rmtree(os.path.join(out_dir, name), ignore_errors=True)

        if os.path.isfile(out_path):
            if is_complete_nemo(out_path):
                print(f"Parakeet Ultra already present: {out_path}")
                return False
            print(f"Incomplete checkpoint, building it again: {out_path}")
            os.remove(out_path)

        if not (os.path.isfile(base_path) and is_complete_nemo(base_path)):
            print(f"Downloading the base NeMo checkpoint {BASE_REPO} ({BASE_REVISION[:8]})...")
            hf_hub_download(BASE_REPO, BASE_FILE, revision=BASE_REVISION, local_dir=base_dir,
                            force_download=os.path.isfile(base_path))
            if not is_complete_nemo(base_path):
                raise RuntimeError(f"Downloaded base checkpoint is incomplete: {base_path}")

        work_dir = tempfile.mkdtemp(prefix=".download-", dir=out_dir)
        tmp_path = os.path.join(work_dir, OUT_FILE)
        try:
            print(f"Downloading {ULTRA_REPO} ({ULTRA_REVISION[:8]})...")
            weights = hf_hub_download(ULTRA_REPO, "model.safetensors", revision=ULTRA_REVISION, local_dir=work_dir)
            # Model card next to the checkpoint: CC-BY-4.0 attribution
            readme = hf_hub_download(ULTRA_REPO, "README.md", revision=ULTRA_REVISION, local_dir=work_dir)
            shutil.copyfile(readme, os.path.join(out_dir, "README.md"))

            print("Converting the weights into the NeMo model...")
            model = nemo_asr.models.ASRModel.restore_from(base_path, map_location="cpu")
            state = convert_state_dict(load_file(weights), model.state_dict())
            model.load_state_dict(state, strict=True)

            # Saved inside the private work dir, published by an atomic rename;
            # the work dir (and a partial archive after a failed save) is removed
            model.save_to(tmp_path)
            if not is_complete_nemo(tmp_path):
                raise RuntimeError("The saved checkpoint is incomplete")
            os.replace(tmp_path, out_path)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    print("-" * 40)
    print(f"Model saved to: {out_path}")
    print("Enable 'Parakeet Ultra 0.6B' under Enabled Models in the site settings.")
    return True


if __name__ == "__main__":
    try:
        build_model()
    except Exception as e:
        print(f"Error building Parakeet Ultra: {e}")
        sys.exit(1)

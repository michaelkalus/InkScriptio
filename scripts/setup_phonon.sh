#!/usr/bin/env bash
# Install the Phonon 2.5 speech model for the native macOS worker (core/phonon.py).
#
# Creates a separate virtual environment (about 0.8 GB) and downloads the model
# (0.16 GB) to DATA_DIR/models/phonon. Safe to run again, for example after an
# upgrade of requirements-phonon.txt.
#
# Usage (from the repository root):
#   scripts/setup_phonon.sh
#   PHONON_VENV=~/inkscriptio-phonon scripts/setup_phonon.sh
#
# PHONON_VENV and DATA_DIR are read from the environment, then from .env.
# With FERMION_DEVICE=mlx the packages for the Apple GPU are installed too.
set -euo pipefail

cd "$(dirname "$0")/.."
REPO_DIR="$(pwd)"
# shellcheck source=scripts/lib/macos_env.sh
. "$REPO_DIR/scripts/lib/macos_env.sh"

require_apple_silicon
load_phonon_env

PYTHON="${PYTHON:-python3.11}"
if [ ! -x "$PHONON_VENV/bin/python" ]; then
    if ! command -v "$PYTHON" >/dev/null 2>&1; then
        echo "$PYTHON not found - install it: brew install python@3.11" >&2
        exit 1
    fi
    "$PYTHON" -m venv "$PHONON_VENV"
fi

packages=(-r "$REPO_DIR/requirements-phonon.txt")
if [ "$FERMION_DEVICE" = "mlx" ]; then
    packages+=("mlx==0.33.0" "mlx-audio==0.4.6" "mlx-lm==0.32.2")
fi
"$PHONON_VENV/bin/python" -m pip install --disable-pip-version-check "${packages[@]}"

mkdir -p "$PHONON_MODELS_DIR"
FERMION_CACHE_DIR="$PHONON_MODELS_DIR" FERMION_DEVICE="$FERMION_DEVICE" HF_HUB_DISABLE_TELEMETRY=1 \
    "$PHONON_VENV/bin/fermion" transcribe phonon-2.5 --download-only

echo "Phonon 2.5 is ready. Enable phonon-2.5 under Site Settings, Enabled Models (if a list is set there) and restart the worker."

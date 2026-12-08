#!/usr/bin/env bash
# Native local transcription worker for macOS / Apple Silicon (see docs/macos.md).
#
# Web, Postgres, Redis and the other workers run in Docker
# (docker-compose.yml + docker-compose.macos.yml); this worker consumes
# local_queue on the host so MLX and PyTorch MPS can use the Metal GPU.
#
# Usage (from the repository root):
#   scripts/macos-worker.sh            # uses ./.venv-macos
#   VENV=~/inkscriptio-worker scripts/macos-worker.sh
#
# The remaining settings (SECRET_KEY, DB_PASSWORD, WHISPERX_HF_TOKEN, ...) come
# from .env through Django's load_dotenv; the variables exported here override
# only what differs between the containers and the host.
set -euo pipefail

cd "$(dirname "$0")/.."
REPO_DIR="$(pwd)"
VENV="${VENV:-$REPO_DIR/.venv-macos}"

if [ "$(uname -s)" != "Darwin" ] || [ "$(uname -m)" != "arm64" ]; then
    echo "This worker is for macOS on Apple Silicon (arm64) only." >&2
    exit 1
fi
if [ ! -x "$VENV/bin/celery" ]; then
    echo "Virtualenv not found: $VENV" >&2
    echo "Create it: python3.11 -m venv \"$VENV\" && \"$VENV/bin/pip\" install -r requirements-macos.txt" >&2
    exit 1
fi
if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "ffmpeg not found - install it: brew install ffmpeg" >&2
    exit 1
fi

# Read a single KEY from .env without sourcing it (values may contain spaces or <>)
env_value() {
    [ -f .env ] || return 0
    grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | sed -e 's/^["'\'']//' -e 's/["'\'']$//'
}

DATA_DIR="${DATA_DIR:-$(env_value DATA_DIR)}"
DATA_DIR="${DATA_DIR:-./data}"
case "$DATA_DIR" in
    /*) ;;
    *) DATA_DIR="$REPO_DIR/${DATA_DIR#./}" ;;
esac

# Containers reach postgres/redis by service name, the host via published ports
export DB_HOST=127.0.0.1
export DB_PORT="${POSTGRES_HOST_PORT:-$(env_value POSTGRES_HOST_PORT)}"
export DB_PORT="${DB_PORT:-5432}"
REDIS_PORT="${REDIS_HOST_PORT:-$(env_value REDIS_HOST_PORT)}"
REDIS_PORT="${REDIS_PORT:-6379}"
export CELERY_BROKER_URL="redis://127.0.0.1:${REDIS_PORT}/0"
export CELERY_RESULT_BACKEND="redis://127.0.0.1:${REDIS_PORT}/0"

# Same files as the containers (bind mounts under DATA_DIR)
export MEDIA_ROOT="$DATA_DIR/media"
export PYANNOTE_MODELS_DIR="$DATA_DIR/models/pyannote"
export MLX_MODELS_DIR="$DATA_DIR/models/mlx"

# Apple Silicon backends (core/apple_silicon.py)
export WHISPER_DEVICE=mps
export LOCAL_WORKER_PLATFORM=macos
# Ops missing on MPS fall back to CPU instead of failing
export PYTORCH_ENABLE_MPS_FALLBACK=1

mkdir -p "$MEDIA_ROOT" "$MLX_MODELS_DIR" "$PYANNOTE_MODELS_DIR" "$REPO_DIR/logs"

echo "InkScriptio macOS worker: media=$MEDIA_ROOT models=$MLX_MODELS_DIR db=127.0.0.1:$DB_PORT redis=127.0.0.1:$REDIS_PORT"

# --pool=solo: Metal does not survive fork(), and local jobs run one at a time anyway
exec "$VENV/bin/celery" -A inkscriptio worker -Q local_queue --pool=solo --concurrency=1 -l info -n "macos-local@%h"

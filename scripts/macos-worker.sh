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

# Read a single KEY from .env without sourcing it (values may contain spaces or <>).
# Follows the Compose .env rules that matter here: optional quotes, and an inline
# " #" comment after an unquoted value.
env_value() {
    [ -f .env ] || return 0
    local line val
    line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?$1=" .env | tail -n 1)" || return 0
    val="${line#*=}"
    case "$val" in
        \"*) val="${val#\"}"; val="${val%%\"*}" ;;
        \'*) val="${val#\'}"; val="${val%%\'*}" ;;
        *) val="${val%%[[:space:]]#*}"; val="${val%"${val##*[![:space:]]}"}" ;;
    esac
    printf '%s' "$val"
}

# Point a redis:// URL from .env at the published host port; keep db and options
host_redis_url() {
    local url="$1" rest
    [ -n "$url" ] || url="redis://redis:6379/0"
    rest="${url#*://}"
    case "$rest" in
        */*) rest="/${rest#*/}" ;;
        *) rest="/0" ;;
    esac
    local auth=""
    case "${url#*://}" in
        *@*) auth="${url#*://}"; auth="${auth%%@*}@" ;;
    esac
    printf 'redis://%s127.0.0.1:%s%s' "$auth" "$REDIS_PORT" "$rest"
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
# A Redis or Postgres installed on the Mac (Homebrew) that already listens on the
# port makes Docker skip publishing it, and the worker would silently use the
# wrong server: jobs then stay "pending" forever. Refuse to start in that case.
check_port_owner() {
    local port="$1" var="$2" owner
    command -v lsof >/dev/null 2>&1 || return 0
    owner="$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -Fc 2>/dev/null | sed -n 's/^c//p' | head -n 1)"
    case "$owner" in
        redis-ser*|redis*|postgres*|postmaste*)
            echo "Port $port is used by a local '$owner' on this Mac, not by the Docker container." >&2
            echo "Set $var to a free port in .env and restart the Docker stack." >&2
            exit 1 ;;
    esac
}
check_port_owner "$DB_PORT" POSTGRES_HOST_PORT
check_port_owner "$REDIS_PORT" REDIS_HOST_PORT

export CELERY_BROKER_URL="$(host_redis_url "$(env_value CELERY_BROKER_URL)")"
export CELERY_RESULT_BACKEND="$(host_redis_url "$(env_value CELERY_RESULT_BACKEND)")"

# Same files as the containers (bind mounts under DATA_DIR)
export MEDIA_ROOT="$DATA_DIR/media"
export PYANNOTE_MODELS_DIR="$DATA_DIR/models/pyannote"
# pyannote reads its own cache location at import time. The web container fills
# torch_cache/pyannote (its /root/.cache/torch/pyannote); installations that ran
# this worker before keep using the copy under models/pyannote.
if [ -d "$DATA_DIR/torch_cache/pyannote/models--pyannote--speaker-diarization-3.1" ] \
    || [ ! -d "$PYANNOTE_MODELS_DIR/models--pyannote--speaker-diarization-3.1" ]; then
    export PYANNOTE_CACHE="$DATA_DIR/torch_cache/pyannote"
else
    export PYANNOTE_CACHE="$PYANNOTE_MODELS_DIR"
fi
export MLX_MODELS_DIR="$DATA_DIR/models/mlx"

# Apple Silicon backends (core/apple_silicon.py)
export WHISPER_DEVICE=mps
export LOCAL_WORKER_PLATFORM=macos
# WHISPER_LOCAL_FILES_ONLY in .env is meant for the faster-whisper models of the
# containers; the MLX models download on first use unless MLX_LOCAL_FILES_ONLY=True
export WHISPER_LOCAL_FILES_ONLY="${MLX_LOCAL_FILES_ONLY:-$(env_value MLX_LOCAL_FILES_ONLY)}"
export WHISPER_LOCAL_FILES_ONLY="${WHISPER_LOCAL_FILES_ONLY:-False}"
# Ops missing on MPS fall back to CPU instead of failing
export PYTORCH_ENABLE_MPS_FALLBACK=1

mkdir -p "$MEDIA_ROOT" "$MLX_MODELS_DIR" "$PYANNOTE_MODELS_DIR" "$PYANNOTE_CACHE" "$REPO_DIR/logs"

echo "InkScriptio macOS worker: media=$MEDIA_ROOT models=$MLX_MODELS_DIR db=127.0.0.1:$DB_PORT broker=${CELERY_BROKER_URL#*@}"

# Migrations are applied by the web container; do not take jobs against an old schema
"$VENV/bin/python" "$REPO_DIR/scripts/wait_for_migrations.py" "$REPO_DIR/manage.py"

# --pool=threads with one thread: Metal does not survive fork() (no prefork), and
# unlike --pool=solo the main thread keeps answering inspect/ping while a job runs,
# so cleanup_orphaned_transcriptions does not mistake a running job for an orphan.
# A thread cannot be killed: cancelling marks the job, which stops at the next step.
exec "$VENV/bin/celery" -A inkscriptio worker -Q local_queue --pool=threads --concurrency=1 -l info -n "macos-local@%h"

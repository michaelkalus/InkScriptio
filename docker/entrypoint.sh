#!/bin/bash
set -e

echo "=== InkScriptio Entrypoint ==="

# Run migrations in one container only. Every service starts from this image;
# when all of them ran `migrate` at once they raced each other (duplicate
# table / column errors and a restart). docker-compose.yml sets
# RUN_MIGRATIONS=false on the workers, which wait here until the web
# container has applied every migration. Default true, so a single container
# started on its own still migrates.
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    echo "Running database migrations..."
    python manage.py migrate --noinput
else
    python scripts/wait_for_migrations.py manage.py
fi

# Collect static files
echo "Collecting static files..."
python manage.py collectstatic --noinput

# Compile translation messages
echo "Compiling translation messages..."
python manage.py compilemessages --ignore=.venv 2>/dev/null || echo "WARNING: compilemessages skipped"

# Create superuser if env vars are set and user doesn't exist yet (only in the
# container that migrates, so two containers never try it at once)
if [ "${RUN_MIGRATIONS:-true}" = "true" ] && [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
    case "$DJANGO_SUPERUSER_PASSWORD" in
        change-me*|changeme*|admin|password)
            echo "WARNING: DJANGO_SUPERUSER_PASSWORD is a placeholder - superuser NOT created."
            echo "         Set a strong password in .env and restart, or run:"
            echo "         docker compose exec web python manage.py createsuperuser"
            ;;
        *)
            python manage.py createsuperuser --noinput 2>/dev/null && echo "Superuser created." || echo "Superuser already exists."
            ;;
    esac
fi

# Model downloads run only in the containers that use the models from the shared
# volumes: docker-compose.yml sets DOWNLOAD_MODELS=true on web and celery-local
# and false on the other Celery containers, which used to fetch the models into
# their own layer at every start (~3 GB each). web and celery-local take turns
# through a lock on the shared torch_cache volume, so they never download the
# same files at once and celery-local takes no job before its models are there.
# Default true, so a single container started on its own still gets them.
pyannote_cache_complete() {
    # all three repositories the diarization pipeline loads, with their files
    local dir="$1"
    ls "$dir"/models--pyannote--speaker-diarization-3.1/snapshots/*/config.yaml >/dev/null 2>&1 \
        && ls "$dir"/models--pyannote--segmentation-3.0/snapshots/*/pytorch_model.bin >/dev/null 2>&1 \
        && ls "$dir"/models--pyannote--wespeaker-voxceleb-resnet34-LM/snapshots/*/pytorch_model.bin >/dev/null 2>&1
}

if [ "${DOWNLOAD_MODELS:-true}" = "true" ]; then
    MODEL_LOCK="${MODEL_DOWNLOAD_LOCK:-/root/.cache/torch/.inkscriptio-model-download.lock}"
    if command -v flock >/dev/null 2>&1 && mkdir -p "$(dirname "$MODEL_LOCK")" && exec 9>"$MODEL_LOCK"; then
        echo "Waiting for the model download lock..."
        flock 9
    else
        echo "WARNING: model download lock unavailable, downloading without it"
    fi

    # Download Whisper models (comma-separated list, e.g. "base,large-v3,turbo")
    MODEL_DIR="/app/models/whisper"
    WHISPER_MODEL_LIST="${WHISPER_DOWNLOAD_MODELS:-${WHISPER_DEFAULT_MODEL:-base}}"
    IFS=',' read -ra MODELS <<< "$WHISPER_MODEL_LIST"
    for model in "${MODELS[@]}"; do
        model=$(echo "$model" | xargs)  # trim whitespace
        model="${model#=}"              # strip a stray leading '=' (guards against a WHISPER_DEFAULT_MODEL==value typo)
        model="${model#whisperx-}"      # WhisperX runs on the faster-whisper size (whisperx-large-v3 -> large-v3)
        if [ -z "$model" ]; then
            continue
        fi
        echo "Checking Whisper model: $model ..."
        python scripts/download_models.py "$model" || echo "WARNING: Whisper model '$model' download failed."
    done

    # Download Pyannote models if HF token is set and models not present
    # Same cache as diarization at run time (pyannote default, see
    # scripts/download_pyannote_models.py); present = every file the pipeline loads
    PYANNOTE_DIR="${PYANNOTE_CACHE:-/root/.cache/torch/pyannote}"
    if [ -n "$WHISPERX_HF_TOKEN" ]; then
        if ! pyannote_cache_complete "$PYANNOTE_DIR"; then
            echo "Pyannote models not found. Downloading (diarization support)..."
            python scripts/download_pyannote_models.py || echo "WARNING: Pyannote model download failed. You can download manually later."
        else
            echo "Pyannote models found in $PYANNOTE_DIR"
        fi
    fi

    # Download Qwen3-ASR model if enabled and not present
    QWEN3_DIR="/app/models/qwen3"
    if [ "${DOWNLOAD_QWEN3_MODEL:-false}" = "true" ]; then
        if [ ! -d "$QWEN3_DIR/Qwen3-ASR-1.7B" ]; then
            echo "Qwen3-ASR model not found. Downloading..."
            python scripts/download_qwen3_models.py || echo "WARNING: Qwen3-ASR model download failed. You can download manually later."
        else
            echo "Qwen3-ASR model found in $QWEN3_DIR"
        fi
    fi

    PARAKEET_DIR="/app/models/parakeet"
    if [ "${DOWNLOAD_PARAKEET_MODEL:-false}" = "true" ]; then
        if [ ! -d "$PARAKEET_DIR/parakeet-tdt-0.6b-v3" ]; then
            echo "Downloading Parakeet TDT 0.6B model..."
            python scripts/download_parakeet_models.py || echo "WARNING: Parakeet model download failed. You can download manually later."
        else
            echo "Parakeet model found in $PARAKEET_DIR"
        fi
    fi

    CANARY_DIR="/app/models/canary"
    if [ "${DOWNLOAD_CANARY_MODEL:-false}" = "true" ]; then
        if [ ! -f "$CANARY_DIR/canary-1b-v2/canary-1b-v2.nemo" ]; then
            echo "Downloading Canary 1B v2 model (~6.4 GB)..."
            python scripts/download_canary_models.py || echo "WARNING: Canary model download failed. You can download manually later."
        else
            echo "Canary model found in $CANARY_DIR"
        fi
    fi

    # release the lock (fd 9 stays closed for the exec below)
    exec 9>&- 2>/dev/null || true
else
    echo "Model downloads skipped (DOWNLOAD_MODELS=false; web and celery-local fetch them)"
fi

# Execute the command passed to docker run
echo "Starting: $@"
exec "$@"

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
    WAIT_LIMIT="${MIGRATION_WAIT_SECONDS:-900}"
    WAITED=0
    echo "Waiting for database migrations (applied by the web container)..."
    until python manage.py migrate --check >/dev/null 2>&1; do
        if [ "$WAITED" -ge "$WAIT_LIMIT" ]; then
            echo "ERROR: migrations still not applied after ${WAIT_LIMIT}s - is the web container running?"
            exit 1
        fi
        sleep 5
        WAITED=$((WAITED + 5))
    done
    echo "Database migrations are applied."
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

# Download Whisper models (comma-separated list, e.g. "base,large-v3,turbo")
MODEL_DIR="/app/models/whisper"
DOWNLOAD_MODELS="${WHISPER_DOWNLOAD_MODELS:-${WHISPER_DEFAULT_MODEL:-base}}"
IFS=',' read -ra MODELS <<< "$DOWNLOAD_MODELS"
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
PYANNOTE_DIR="/app/models/pyannote"
if [ -n "$WHISPERX_HF_TOKEN" ]; then
    if [ ! -d "$PYANNOTE_DIR" ] || [ -z "$(ls -A $PYANNOTE_DIR 2>/dev/null)" ]; then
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

# Execute the command passed to docker run
echo "Starting: $@"
exec "$@"

#!/bin/bash
set -e

echo "=== Inkscriptio Entrypoint ==="

# Run migrations
echo "Running database migrations..."
python manage.py migrate --noinput

# Collect static files
echo "Collecting static files..."
python manage.py collectstatic --noinput

# Create superuser if env vars are set and user doesn't exist yet
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
    python manage.py createsuperuser --noinput 2>/dev/null && echo "Superuser created." || echo "Superuser already exists."
fi

# Download default Whisper model if not present
MODEL_DIR="/app/models/whisper"
DEFAULT_MODEL="${WHISPER_DEFAULT_MODEL:-base}"
if [ ! -d "$MODEL_DIR" ] || [ -z "$(ls -A $MODEL_DIR 2>/dev/null)" ]; then
    echo "Whisper models not found. Downloading default model: $DEFAULT_MODEL ..."
    python scripts/download_models.py "$DEFAULT_MODEL" || echo "WARNING: Model download failed. You can download manually later."
else
    echo "Whisper models found in $MODEL_DIR"
fi

# Execute the command passed to docker run
echo "Starting: $@"
exec "$@"

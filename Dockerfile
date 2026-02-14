FROM python:3.11-slim

# Prevent Python from buffering stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libmagic1 \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# Set work directory
WORKDIR /app

# Install Python dependencies
# Full freeze from working environment - use --no-deps to avoid
# cross-package dependency conflicts between ML packages (whisperx,
# transformers, huggingface-hub have mutually incompatible version pins)
COPY requirements.txt .
RUN pip install --no-cache-dir --no-deps -r requirements.txt

# Copy application code
COPY . .

# Create directories for volumes
RUN mkdir -p /app/models/whisper /app/models/pyannote /app/media /app/staticfiles /app/logs

# Collect static files at build time
RUN SECRET_KEY=build-placeholder python manage.py collectstatic --noinput

# Entrypoint handles migrations, model download, and startup
ENTRYPOINT ["/app/docker/entrypoint.sh"]

# Default command: gunicorn
CMD ["gunicorn", "inkscriptio.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "300"]

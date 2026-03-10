FROM python:3.11-slim

# Prevent Python from buffering stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    gettext \
    libmagic1 \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# Set work directory
WORKDIR /app

# Install Python dependencies
# Full freeze from working environment - use --no-deps to avoid
# cross-package dependency conflicts between ML packages (whisperx,
# transformers, huggingface-hub have mutually incompatible version pins)
# CUDA libraries (cublas, cudnn) are included as pip packages for GPU support
COPY requirements.txt .
RUN pip install --no-cache-dir --no-deps --timeout=300 -r requirements.txt

# Copy application code
COPY . .

# Build user manual (MkDocs)
RUN cd user_manual && mkdocs build

# Create directories for volumes
RUN mkdir -p /app/models/whisper /app/models/pyannote /app/models/qwen3 /app/media /app/staticfiles /app/logs

# Collect static files at build time
RUN SECRET_KEY=build-placeholder python manage.py collectstatic --noinput

# Entrypoint handles migrations, model download, and startup
ENTRYPOINT ["/app/docker/entrypoint.sh"]

# Default command: daphne (ASGI — supports HTTP + WebSocket)
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "inkscriptio.asgi:application"]

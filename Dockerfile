FROM nvidia/cuda:12.2.2-runtime-ubuntu22.04

# Prevent Python from buffering stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DEBIAN_FRONTEND=noninteractive

# Install CUDA libraries needed for CTranslate2/faster-whisper
RUN apt-get update && apt-get install -y --no-install-recommends \
    libcublas-12-2 \
    libcublaslt-12-2 \
    libcudnn8 \
    && rm -rf /var/lib/apt/lists/*

ENV LD_LIBRARY_PATH=/usr/local/cuda/lib64:/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH}

# Install Python 3.11 and system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    software-properties-common \
    && add-apt-repository ppa:deadsnakes/ppa \
    && apt-get update && apt-get install -y --no-install-recommends \
    python3.11 \
    python3.11-venv \
    python3.11-dev \
    python3-pip \
    ffmpeg \
    libmagic1 \
    postgresql-client \
    && ln -sf /usr/bin/python3.11 /usr/local/bin/python \
    && ln -sf /usr/bin/python3.11 /usr/local/bin/python3 \
    && python -m pip install --upgrade pip \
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

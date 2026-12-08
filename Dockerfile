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
COPY requirements.txt .
# Install MkDocs with dependencies first (needed for manual build)
RUN pip install --no-cache-dir mkdocs==1.6.1 mkdocs-material==9.7.5 mkdocs-static-i18n==1.3.1
# Install main app dependencies with --no-deps to preserve specific ML versions
RUN pip install --no-cache-dir --no-deps --timeout=300 -r requirements.txt

# Copy application code
COPY . .

# Build user manual (MkDocs): Czech at the root, English in en/
RUN cd user_manual && mkdocs build

# Create directories for volumes
RUN mkdir -p /app/models/whisper /app/models/pyannote /app/models/qwen3 /app/media /app/staticfiles /app/logs

# Collect static files at build time
RUN SECRET_KEY=build-placeholder python manage.py collectstatic --noinput

# Deployed version shown in the footer and on the About page. The image has no
# .git, so the build passes it in:
#   APP_VERSION=$(git describe --tags --always) docker compose up -d --build
# Without it the application falls back to the latest release in CHANGELOG.md.
ARG APP_VERSION=""
ENV APP_VERSION=${APP_VERSION}

# Entrypoint handles migrations, model download, and startup
ENTRYPOINT ["/app/docker/entrypoint.sh"]

# Default command: daphne (ASGI — supports HTTP + WebSocket)
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "inkscriptio.asgi:application"]

# Inkscriptio

Django-based audio/video transcription application using [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for speech-to-text. Supports local GPU processing, multiple ASR models, speaker diarization, live microphone recording with real-time transcription, and optional cloud APIs.

## Features

- **Local transcription** — Whisper (faster-whisper), WhisperX, Qwen3-ASR, Parakeet TDT
- **Speaker diarization** — via pyannote.audio (requires HuggingFace token)
- **Live recording** — browser microphone capture with real-time transcription
- **Cloud APIs** — OpenAI Whisper, Google Cloud STT (Chirp 3), ElevenLabs Scribe, Deepgram Nova-3
- **AI summarization** — via local Ollama or Anthropic Claude API
- **Multi-user** — per-user file/transcription ownership, SSO (Azure AD) support
- **Multilingual UI** — Czech and English

## Requirements

- **Docker** with Docker Compose v2
- **NVIDIA GPU** with CUDA support (for local transcription)
- **NVIDIA Container Toolkit** — [installation guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- **Ollama** (optional) — for AI summarization

Verify GPU access in Docker:
```bash
docker run --rm --gpus all nvidia/cuda:12.1.0-base-ubuntu22.04 nvidia-smi
```

## Installation

### 1. Clone the repository

```bash
git clone <repo-url> inkscriptio
cd inkscriptio
```

### 2. Create the `.env` file

```bash
cp .env.example .env
```

Edit `.env` — see the [Configuration](#configuration) section below for all parameters.

### 3. Start the application

```bash
docker compose up -d
```

On first start, the container will automatically:
- Run database migrations
- Collect static files
- Download the default Whisper model (set by `WHISPER_DEFAULT_MODEL`)
- Download pyannote diarization models (if `WHISPERX_HF_TOKEN` is set)
- Create the admin superuser (from `DJANGO_SUPERUSER_*` variables)

Then open: **http://localhost:8000**

### 4. Admin setup (first login)

Log in to the Django admin at `/admin/` with the superuser credentials you set in `.env`.

In **Site Settings**, configure:
- **Default model** and strategy
- **Enabled models** (which local/cloud models are shown to users)
- **AI summarization** — enable Ollama or cloud summarization

---

## Configuration

### Required settings

| Variable | Description |
|---|---|
| `SECRET_KEY` | Django secret key — generate with: `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"` |
| `POSTGRES_PASSWORD` / `DB_PASSWORD` | PostgreSQL password (set both to the same value) |
| `DJANGO_SUPERUSER_USERNAME` | Admin username for first login |
| `DJANGO_SUPERUSER_PASSWORD` | Admin password for first login |
| `ALLOWED_HOSTS` | Comma-separated hostnames (e.g. `localhost,192.168.1.10`) |

### Whisper (GPU setup for RTX 4090)

```ini
WHISPER_DEVICE=cuda
WHISPER_COMPUTE=float16

# Model to use (downloaded automatically on first start):
WHISPER_DEFAULT_MODEL=whisperx-large-v3

# Download multiple models at once (comma-separated):
# WHISPER_DOWNLOAD_MODELS=large-v3,turbo

# After first download, set to True to prevent unnecessary network checks:
WHISPER_LOCAL_FILES_ONLY=False
```

Available models: `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo`

The GPU deploy block is already active in `docker-compose.yml` — no changes needed.

### Speaker Diarization (pyannote) — optional but recommended

Diarization identifies **who spoke when** in the transcript.

**Setup:**

1. Create a HuggingFace account at [huggingface.co](https://huggingface.co)
2. Generate a token at [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) (read access is sufficient)
3. Accept the model license terms (required — access is otherwise denied):
   - [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0)
   - [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1)
4. Add to `.env`:

```ini
WHISPERX_HF_TOKEN=hf_your_token_here
```

Models are downloaded automatically on first start when the token is set. Download takes a few minutes (~500 MB).

### Additional ASR models (optional)

#### Qwen3-ASR 1.7B
Fast multilingual ASR, 52 languages including Czech. No word-level timestamps (estimated).
```ini
DOWNLOAD_QWEN3_MODEL=true
```

#### Parakeet TDT 0.6B
NeMo-based ASR, 25 EU languages including Czech. Native word-level timestamps, automatic language detection.
```ini
DOWNLOAD_PARAKEET_MODEL=true
```

#### Canary 1B v2
NeMo-based ASR, 25 EU languages including Czech. Word-level timestamps, uses the language selected at upload (no auto-detection). ~6.4 GB download.
```ini
DOWNLOAD_CANARY_MODEL=true
```

The models are downloaded automatically on first start when the variable is set. Enable them in **Admin → Site Settings → Enabled Models** after download.

---

## Ollama (AI Summarization)

Ollama is used for generating summaries, flashcards, and other AI tools from transcripts.

### Option A: Ollama running on the host machine (recommended)

Install Ollama natively: [ollama.com](https://ollama.com)

```bash
# Install and start Ollama (runs on port 11434)
ollama serve
```

In `.env`:
```ini
OLLAMA_BASE_URL=http://host.docker.internal:11434/v1
```

The `host.docker.internal` hostname is automatically configured in `docker-compose.yml` to reach the host from inside Docker.

**Setup Ollama models with the required context window:**

The script pulls the base model and creates a custom variant with the desired context window:

```bash
# GPU variant — 24k context (fast, uses ~6GB VRAM)
python3 scripts/setup_ollama_model.py qwen3:8b 24000

# CPU fallback — 120k context (slower, handles long transcripts)
python3 scripts/setup_ollama_model.py qwen3:8b 120000
```

After setup, add the model names to `.env` (the script prints the exact names):
```ini
OLLAMA_MODEL=qwen3-8b-24k        # GPU model — fast, used by default
OLLAMA_MODEL_LARGE=qwen3-8b-120k  # CPU fallback for long transcripts (optional)
```

`OLLAMA_MODEL_LARGE` is optional. When set, transcriptions longer than ~20k tokens automatically use the large model. Leave it empty to always use the default model.

**Note:** On RTX 4090 with 24 GB VRAM, the default `OLLAMA_NUM_PARALLEL=1` in the Docker profile is conservative. When running Ollama natively, you can use the Ollama defaults freely.

You can use any model available in Ollama — just download it and set the name in `.env`. The setup script accepts any base model:
```bash
# Examples with other models
python3 scripts/setup_ollama_model.py llama3.1:8b 24000
python3 scripts/setup_ollama_model.py qwen2.5:14b 24000

# List installed models:
python3 scripts/setup_ollama_model.py
```

### Option B: Ollama in Docker (--profile ollama)

Starts Ollama as a Docker service alongside the application.

```bash
docker compose --profile ollama up -d
```

In `.env`:
```ini
OLLAMA_BASE_URL=http://ollama:11434/v1
```

Then pull and set up models inside the container:
```bash
docker compose exec ollama ollama pull qwen3:8b
python3 scripts/setup_ollama_model.py qwen3:8b 24000
```

## Sharing the GPU with other projects (optional)

On a host where another project uses the same GPU (for example an image-scoring
service holding a large model in Ollama), local transcription can fail with
`CUDA failed with error out of memory`. CUDA has no priorities, so Inkscriptio
offers a cooperative **lock file** instead:

- Before local ASR, diarization or an Ollama summary the worker writes
  `<GPU_LOCK_DIR>/gpu.lock` (JSON: `owner`, `task`, `pid`, `created_at`).
- It then evicts every model loaded in the Ollama server (`keep_alive: 0`) and waits
  until `/api/ps` is empty (at most `GPU_LOCK_UNLOAD_TIMEOUT` seconds).
- When the task finishes (or fails) the lock is removed.
- Other projects poll the file and pause their own GPU work while it exists; they
  should treat a file older than `GPU_LOCK_STALE_SECONDS` as forgotten.

Everything is off unless `GPU_LOCK_DIR` is set. Both compose stacks must mount the
same host directory:

```ini
# Host directory shared with the other project (mounted as /gpu-lock in the workers)
GPU_LOCK_HOST_DIR=/data/gpu-lock
# Path inside the container; empty = feature disabled (default)
GPU_LOCK_DIR=/gpu-lock

# Optional tuning (defaults shown)
GPU_LOCK_UNLOAD_OLLAMA=True     # evict Ollama models before the task
GPU_LOCK_SUMMARY=True           # also hold the lock during Ollama summaries
GPU_LOCK_STALE_SECONDS=7200     # advertised stale limit for consumers
GPU_LOCK_UNLOAD_TIMEOUT=60      # seconds to wait for Ollama to free the GPU
```

Create the directory once on the host with `mkdir -m 777 /data/gpu-lock` so both
stacks can write to it, then `docker compose up -d`. A consumer only needs to poll
`<dir>/gpu.lock`; no other coupling with Inkscriptio is required.

---

## Nginx (optional)

The built-in Nginx profile adds a reverse proxy with static file serving and WebSocket support.

```bash
docker compose --profile nginx up -d
```

This exposes port 80. The `docker/nginx.conf` is pre-configured for the application (static files, WebSocket `/ws/`, large file uploads up to 500 MB).

For HTTPS, use Nginx Proxy Manager or Caddy in front of the application instead. If using Nginx Proxy Manager, enable **Websockets Support** on the proxy host for live transcription.

When running behind a reverse proxy that handles SSL:
```ini
SECURE_SSL_REDIRECT=False
CSRF_TRUSTED_ORIGINS=https://inkscriptio.yourdomain.com
SITE_URL=https://inkscriptio.yourdomain.com
ALLOWED_HOSTS=inkscriptio.yourdomain.com
```

---

## Combining profiles

```bash
# Ollama in Docker + Nginx:
docker compose --profile ollama --profile nginx up -d
```

---

## Data directories

All persistent data is stored under a single base directory controlled by the `DATA_DIR` variable (default: `./data` relative to `docker-compose.yml`).

| Subdirectory | Contents |
|---|---|
| `media/` | Uploaded audio/video files |
| `models/whisper/` | Whisper models |
| `models/pyannote/` | Pyannote diarization models |
| `models/qwen3/` | Qwen3-ASR model |
| `models/parakeet/` | Parakeet TDT model |
| `models/canary/` | Canary 1B v2 model |
| `postgres/` | PostgreSQL data |
| `logs/` | Application logs |
| `ollama/` | Ollama model cache (--profile ollama) |

**Default (no configuration needed):** Docker creates `./data/` automatically next to `docker-compose.yml`.

**Custom path** (e.g. dedicated disk): add to `.env`:
```bash
DATA_DIR=/data/inkscriptio
```

---

## Useful commands

```bash
# View logs
docker compose logs -f web
docker compose logs -f celery-local

# Restart after code changes
docker compose up -d --build

# Django management
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py shell

# Download models manually (if auto-download was skipped)
docker compose exec web python scripts/download_models.py large-v3
docker compose exec web python scripts/download_pyannote_models.py

# Stop everything
docker compose down

# Benchmark Ollama summarization speed (tokens/s across short/medium/long prompts)
# No dependencies needed — runs standalone against any Ollama instance
python3 scripts/benchmark_ollama.py
python3 scripts/benchmark_ollama.py http://192.168.1.100:11434
python3 scripts/benchmark_ollama.py http://localhost:11434 qwen3-8b-48k
```

---

## Cloud API integrations (optional)

All cloud integrations are disabled by default. Enable in **Admin → Site Settings → Enabled Cloud Models**.

| Service | Variable | Notes |
|---|---|---|
| OpenAI Whisper | `OPENAI_API_KEY` | Standard Whisper API |
| Google Cloud STT | `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_STT_BUCKET` | Chirp 3, requires GCS bucket |
| ElevenLabs Scribe | `ELEVENLABS_API_KEY` | Built-in diarization, up to 10h/file |
| Deepgram Nova-3 | `DEEPGRAM_API_KEY` | Batch + live streaming, built-in diarization |
| Anthropic Claude | `ANTHROPIC_API_KEY` | Cloud alternative to Ollama for summarization |

---

## Full `.env` reference

See `.env.example` for all available parameters with descriptions and examples.

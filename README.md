<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/logo-dark.png">
    <img src=".github/assets/logo-light.png" alt="InkScriptio" width="300">
  </picture>
</h1>

<p align="center"><strong>English</strong> · <a href="README.cs.md">Čeština</a></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
  <a href="#project-status"><img src="https://img.shields.io/badge/status-public%20beta-orange" alt="Status: public beta"></a>
  <a href="https://github.com/michaelkalus/InkScriptio/actions/workflows/ci.yml"><img src="https://github.com/michaelkalus/InkScriptio/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="#hardware-and-platforms"><img src="https://img.shields.io/badge/platform-Linux%20%2B%20NVIDIA%20GPU-76b900" alt="Platform: Linux + NVIDIA GPU"></a>
  <a href="user_manual/docs/admin/hardware.en.md#macos"><img src="https://img.shields.io/badge/macOS%20%28Apple%20Silicon%29-experimental-dfb317?logo=apple" alt="macOS (Apple Silicon): experimental"></a>
  <a href="user_manual/docs/admin/installation.en.md#windows"><img src="https://img.shields.io/badge/Windows%2011%20%28WSL%202%29-tested-0078d4" alt="Windows 11 (WSL 2): tested"></a>
  <img src="https://img.shields.io/badge/deploy-Docker%20Compose-2496ed" alt="Deploy: Docker Compose">
  <img src="https://img.shields.io/badge/python-3.11-3776ab" alt="Python 3.11">
  <img src="https://img.shields.io/badge/django-5.2-0c4b33" alt="Django 5.2">
</p>

<p align="center"><strong>Your recordings. Your infrastructure. Your AI.</strong></p>

<p align="center">
Self-hosted AI transcription and summarization for individuals and teams.<br>
Local speech recognition, speaker diarization, live recording, Ollama summaries and optional cloud providers.
</p>

<p align="center">
  <a href="user_manual/docs/admin/installation.en.md">Installation</a> ·
  <a href="user_manual/docs/admin/configuration.en.md">Configuration</a> ·
  <a href="user_manual/docs/admin/hardware.en.md">Hardware</a> ·
  <a href="user_manual/docs/admin/privacy-and-data-flow.en.md">Privacy</a> ·
  <a href="user_manual/docs/admin/operations.en.md">Operations</a> ·
  <a href="ROADMAP.md">Roadmap</a> ·
  <a href="SECURITY.md">Security</a>
</p>

---

InkScriptio is a web application you run on your own server. People upload or
record audio and video in the browser; the server transcribes it with local
speech-recognition models, separates speakers, and can summarize the result with
a local LLM. One GPU server can serve a whole team, and nobody needs to install
anything on their computer.

![Transcription detail with waveform player](user_manual/docs/assets/screenshots/transcription-detail.en.png)

<details>
<summary>More screenshots</summary>

| Dashboard | Upload |
|---|---|
| ![Dashboard](user_manual/docs/assets/screenshots/dashboard.en.png) | ![Upload](user_manual/docs/assets/screenshots/upload.en.png) |

| Transcript with speakers | AI summary |
|---|---|
| ![Segments](user_manual/docs/assets/screenshots/transcription-segments.en.png) | ![Summary](user_manual/docs/assets/screenshots/transcription-summary.en.png) |

Screenshots show the English interface with a synthetic test recording; a Czech
interface is included.

</details>

## Why InkScriptio?

- **Runs on your infrastructure.** Recordings, transcripts and summaries are
  stored on your server. Local models process them without sending content to a
  third party.
- **No mandatory subscription.** The application and the local models it uses
  are free to run. Cloud providers are optional add-ons that an administrator
  has to configure.
- **Not tied to one model.** Choose between several local speech-recognition
  backends (Whisper family, NVIDIA Parakeet and Canary, Qwen3-ASR) depending on
  language, accuracy and hardware.
- **Built for teams.** Multi-user from the start: per-user ownership of files
  and transcripts, single sign-on through any OpenID Connect provider (Entra ID,
  Google Workspace, Keycloak, AD FS...), shared processing queues,
  retention policies, an audit log and an admin interface.
- **Sharing inside the organization.** A transcription can be shared with a
  colleague as a viewer, an editor or a manager, with a directory group, or
  through a link for signed-in users of the organization, with an end date, optional export and
  an edit history. No public links; off until an administrator switches it on.
- **Czech and English.** Both the interface and the transcription workflow
  support Czech and English.

Running software on your own server does not make a deployment compliant with
GDPR or any other regulation by itself, and no software is perfectly secure.
See [Privacy and data flow](user_manual/docs/admin/privacy-and-data-flow.en.md) for what
InkScriptio does and does not do.

## Features

| Area | What is included |
|---|---|
| Input | File upload (audio and video, up to 10 files at once), download from a URL (including SharePoint / OneDrive sharing links), recording in the browser, HTTP API with per-user API keys for scripts and recording devices |
| Local speech recognition | faster-whisper, WhisperX, NVIDIA Parakeet TDT 0.6B v3, NVIDIA Canary 1B v2, Qwen3-ASR 1.7B |
| Speaker diarization | pyannote.audio, with speaker renaming in the transcript |
| Live transcription | Microphone (and shared tab or screen audio where the browser supports it) streamed over WebSocket with a live preview; speakers are assigned after the recording ends |
| Transcript editor | Segment editing synchronized with a waveform player, speaker labels, flags, tags, search and filters |
| AI summaries | Local LLM through Ollama, or Anthropic Claude if the administrator enables it; reusable summary templates |
| Automations | [Per-user rules](user_manual/docs/user/automations.en.md): when a transcription completes (optionally only with given tags or from a given source), create a summary with a chosen template and optionally email it to the owner; switched off until the administrator enables it |
| Export | TXT, PDF and DOCX from the interface; SRT and VTT through the device API |
| Users and access | Local accounts, [single sign-on](user_manual/docs/admin/sso.en.md) through any OpenID Connect provider (Microsoft Entra ID, Google Workspace, Keycloak, AD FS, Authentik, Okta...) with group and email domain restriction, per-user API keys, per-user data isolation |
| Administration | Enabled-model management, secure mode (cloud processing disabled), retention policies, audit log, usage report, system diagnostics, queue monitoring |
| Deployment | Docker Compose with PostgreSQL, Redis, Celery workers and an ASGI server; optional Nginx, Ollama and [Tailscale](user_manual/docs/admin/tailscale.en.md) (private remote access) profiles |

Optional cloud speech-to-text providers: OpenAI Whisper API, Google Cloud
Speech-to-Text (Chirp 3), ElevenLabs Scribe v2 and Deepgram Nova-3.

### Supported models

| Model | Type | Languages | Timestamps | Live | Notes |
|---|---|---|---|---|---|
| faster-whisper (`tiny` … `large-v3`, `turbo`) | Local | 100 | Segment level | `large-v3`, `turbo` | Runs on CPU or NVIDIA GPU |
| WhisperX (`whisperx-large-v3`) | Local | 100 (word timestamps for 40) | Word level (aligned) | Yes | Recommended default with diarization |
| NVIDIA Parakeet TDT 0.6B v3 | Local | 25 European languages | Word level | No | Fastest measured backend; automatic language detection |
| NVIDIA Canary 1B v2 | Local | 25 European languages | Word level | No | Uses the language selected at upload |
| Phonon 2.5 | Local, macOS only | 25 European languages | Word level | No | Optional; fastest on a Mac, strong on formal speech; automatic language detection |
| Qwen3-ASR 1.7B | Local | 30 languages and Chinese dialects | Estimated from sentence length | No | The model returns text only |
| OpenAI Whisper API | Cloud | Multilingual | Segment level | No | Optional |
| Google Cloud STT (Chirp 3) | Cloud | Multilingual | Word level | No | Optional; needs a GCS bucket |
| ElevenLabs Scribe v2 | Cloud | Multilingual | Word level | No | Optional; built-in diarization |
| Deepgram Nova-3 | Cloud | Multilingual | Word level | Yes | Optional; built-in diarization |

### Languages

An administrator chooses which transcription languages users are offered
(**Site Settings → Transcription Languages**; Czech and English by default,
100 languages available). Models differ in what they support, and a
combination that does not work is refused with a message:

| Model | Languages | Reference |
|---|---|---|
| faster-whisper, WhisperX | 100, including Czech, Slovak, English, German, Japanese, Arabic | [language list](https://github.com/openai/whisper/blob/main/whisper/tokenizer.py) |
| NVIDIA Parakeet TDT 0.6B v3, Canary 1B v2 | 25 European: bg, cs, da, de, el, en, es, et, fi, fr, hr, hu, it, lt, lv, mt, nl, pl, pt, ro, ru, sk, sl, sv, uk | [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), [Canary](https://huggingface.co/nvidia/canary-1b-v2) |
| Qwen3-ASR 1.7B | 30: ar, cs, da, de, el, en, es, fa, fi, fr, hi, hu, id, it, ja, ko, mk, ms, nl, pl, pt, ro, ru, sv, th, tl, tr, vi, yue, zh | [model card](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) |
| Cloud providers | Defined by the provider | [Google](https://docs.cloud.google.com/speech-to-text/v2/docs/speech-to-text-supported-languages), [OpenAI](https://developers.openai.com/api/docs/guides/speech-to-text), [ElevenLabs](https://elevenlabs.io/docs/overview/capabilities/speech-to-text), [Deepgram](https://developers.deepgram.com/docs/models-languages-overview) |

The full table, one row per language, is in
[Transcription languages](user_manual/docs/admin/languages.en.md). The interface itself is
available in Czech and English.

## Quick start

Requirements: a Linux host with Docker and Docker Compose v2, an NVIDIA GPU with
the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html),
and internet access for the first model download. See
[Hardware and platforms](user_manual/docs/admin/hardware.en.md) for details, for running
without a GPU and for macOS on Apple Silicon. On Windows 11 follow
[Windows](user_manual/docs/admin/installation.en.md#windows): some commands differ.

```bash
git clone https://github.com/michaelkalus/InkScriptio.git inkscriptio
cd inkscriptio
cp .env.example .env
```

Edit `.env` and set at least:

```ini
SECRET_KEY=<output of the command below>
DB_PASSWORD=<a strong password>
POSTGRES_PASSWORD=<the same password>
DJANGO_SUPERUSER_PASSWORD=<your admin password>
ALLOWED_HOSTS=localhost,<your server name or IP>
WHISPER_DEVICE=cuda
WHISPER_COMPUTE=float16
```

```bash
# Generate a secret key
docker run --rm python:3.11-slim python -c "import secrets; print(secrets.token_urlsafe(50))"

# Build and start (APP_VERSION is shown in the page footer)
APP_VERSION=$(git describe --tags --always) docker compose up -d --build
docker compose logs -f web
```

The first start runs database migrations, downloads the default speech model
and creates the admin account. The application refuses to start with the
placeholder `SECRET_KEY`, and it does not create an admin account while
`DJANGO_SUPERUSER_PASSWORD` is still `change-me`.

Open **http://localhost:8000**, sign in as the admin user and review
**Admin → Site Settings** (default model, enabled models, retention, secure
mode).

Continue with the [installation guide](user_manual/docs/admin/installation.en.md) for speaker
diarization, summaries with Ollama, HTTPS behind a reverse proxy and the
additional models.

## Hardware and platforms

| Platform | Status |
|---|---|
| Linux + NVIDIA GPU (Docker) | Supported. Developed and operated on an RTX 3060 12 GB |
| Linux, CPU only (Docker) | Works with the Whisper models using the CPU override file; slow, not smoke-tested for this release |
| macOS / Apple Silicon | Experimental. Docker for the web app plus a native worker that runs Whisper and Parakeet on the Apple GPU (MLX), Phonon 2.5 on the CPU and diarization on MPS; Canary and Qwen3-ASR are not available. Measured on an M2 Pro 16 GB, see [macOS](user_manual/docs/admin/hardware.en.md#macos) |
| Windows 11 + NVIDIA GPU (Docker Desktop, WSL 2) | Tested on one computer with an RTX 5070 Ti 16 GB, see [Windows](user_manual/docs/admin/installation.en.md#windows) |

Reference measurements on an RTX 3060 12 GB with a 32-minute Czech recording:
Parakeet TDT 0.6B transcribed it in about 12 s (about 95 s including
diarization of 4 speakers); Canary 1B v2 in about 60 s (about 160 s including
diarization, peak 10.7 GB VRAM). These are single runs on one machine, not a
benchmark suite. Details and VRAM guidance are in
[Hardware and platforms](user_manual/docs/admin/hardware.en.md).

## Accuracy benchmark

We measure Czech accuracy on three one-hour test sets:

- the *Krysar* audiobook,
- a synthetic six-speaker meeting with five degraded variants (room, noise, phone, video call),
- 30 real speeches from the Czech Chamber of Deputies (ParCzech4Speech).

In the December 2026 measurement, Whisper large-v3-turbo and WhisperX were the most even models across all three sets (WER about 9 % on the meeting and the parliament speeches, 12 % on Krysar). Phonon 2.5 was the best on the parliament speeches. Qwen3-ASR is not usable for Czech.

Every result comes with a 95 % confidence interval. The scripts, references and transcripts live in [`bench/`](bench/), and this repository is their only source. Hugging Face stores only the meeting audio, which is too large for git: [huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench).

Any model can be scored, because the scripts need only a plain-text transcript. Method, results and step-by-step instructions: [Measuring accuracy](user_manual/docs/admin/benchmark.en.md).

## Architecture

```
Browser ──HTTPS / WebSocket──▶ web (Django + Daphne, ASGI)
                                 │
                 ┌───────────────┼──────────────────────┐
                 ▼               ▼                      ▼
           PostgreSQL          Redis              media volume
                                 │
        ┌────────────────────────┼─────────────────────────┐
        ▼                        ▼                         ▼
  celery-local             celery-summary             celery-cloud
  local ASR + diarization  summaries through Ollama   optional cloud APIs
  (GPU, one job at a time) (one job at a time)        (only if enabled)
```

- **Local path (default):** audio stays on the server. `celery-local` runs the
  speech model and pyannote diarization on the GPU; `celery-summary` sends the
  transcript text to your Ollama server.
- **Cloud path (optional):** when an administrator has configured a provider
  API key and a user chooses a cloud model, `celery-cloud` sends the audio (or,
  for Claude summaries, the transcript text) to that provider. Secure mode
  disables this path on the server.

More detail: [Privacy and data flow](user_manual/docs/admin/privacy-and-data-flow.en.md).

## Documentation

| Guide | Contents |
|---|---|
| [Installation](user_manual/docs/admin/installation.en.md) | Step-by-step setup, required settings, first login, model downloads |
| [Configuration](user_manual/docs/admin/configuration.en.md) | Diarization, Ollama, SSO, reverse proxy and HTTPS, cloud providers, data directories |
| [Single sign-on](user_manual/docs/admin/sso.en.md) | OpenID Connect setup for Entra ID, Google Workspace, Keycloak and AD FS, session checks, audit, troubleshooting |
| [Remote access via Tailscale](user_manual/docs/admin/tailscale.en.md) | Optional private HTTPS access from your own devices without a public IP address |
| [Transcription languages](user_manual/docs/admin/languages.en.md) | Which model supports which language, how to enable languages |
| [Hardware and platforms](user_manual/docs/admin/hardware.en.md) | GPU and VRAM guidance, CPU-only and macOS, measurements |
| [Privacy and data flow](user_manual/docs/admin/privacy-and-data-flow.en.md) | What leaves the server and when, secure mode, retention, network requirements |
| [Operations](user_manual/docs/admin/operations.en.md) | Backup and restore, upgrades, monitoring, troubleshooting |
| [User guide](user_manual/docs/user/index.en.md) | End-user guide in Czech and English (`*.en.md`), also served inside the application at `/manual/` |
| [API](user_manual/docs/user/api.en.md) | Upload recordings and fetch transcripts from scripts and recording devices |
| [Translating](TRANSLATING.md) | How to add or improve a translation |

## Project status

InkScriptio is used in production by its author and is being opened to the
community as a **public beta**. Expect rough edges; the [roadmap](ROADMAP.md)
lists known limitations and planned work. Support is provided on a best-effort
basis through GitHub issues.

## Contributing

Bug reports, translations and pull requests are welcome. Please read
[CONTRIBUTING.md](CONTRIBUTING.md) first. Report security issues privately as
described in [SECURITY.md](SECURITY.md), not in public issues.

## License

InkScriptio is released under the [MIT License](LICENSE).

The speech and language models that InkScriptio downloads at runtime have their
own licenses and terms (for example, the pyannote models require accepting
their conditions on Hugging Face, and the NVIDIA models are published under
CC-BY-4.0). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Acknowledgements

InkScriptio builds on the work of many open-source projects, including
[faster-whisper](https://github.com/SYSTRAN/faster-whisper),
[WhisperX](https://github.com/m-bain/whisperX),
[pyannote.audio](https://github.com/pyannote/pyannote-audio),
[NVIDIA NeMo](https://github.com/NVIDIA/NeMo), Qwen3-ASR,
[Silero VAD](https://github.com/snakers4/silero-vad),
[Ollama](https://ollama.com),
[Django](https://www.djangoproject.com), [Celery](https://docs.celeryq.dev),
[Django Channels](https://channels.readthedocs.io),
[Django Unfold](https://unfoldadmin.com), [HTMX](https://htmx.org),
[Alpine.js](https://alpinejs.dev), [Tailwind CSS](https://tailwindcss.com) and
[wavesurfer.js](https://wavesurfer.xyz).

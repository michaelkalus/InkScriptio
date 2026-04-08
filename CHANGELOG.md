# Changelog

All notable changes to this project will be documented in this file.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

## [0.2.1] - 2026-03-20

### Fixed

- WhisperX: automatic `batch_size` fallback on CUDA out-of-memory error (halves batch size and retries up to 3 times)
- Anthropic summarization: explicit language enforcement via system prompt prefix (`Respond entirely in Czech/English`) — previously relied on model's implicit behavior

## [0.2.0] - 2026-03-12

### Added

- Summary queue visibility: AIToolResult created with `status="queued"` before Celery dispatch, visible on dashboard and transcription detail
- Dashboard queue stats: renamed cards ("Local transcription", "Cloud transcription") + new "Local summarization" card (shown when Ollama configured)
- Dashboard processing widget: shows active summaries (queued/processing) with template name and status
- Upload page: queue status banner shown when items are waiting
- Transcription detail: "Waiting in summary queue..." indicator with transition to progress bar when processing starts
- Split queue display: separate "X processing, Y waiting" counts for transcription and summarization queues
- Summary queue count shown in summary tab of all transcription detail pages
- User manual: "Fronty zpracování" (Queue processing) reference page with screenshots

### Fixed

- Tag input styling on upload and transcription detail pages now matches standard form fields
- Orphaned summaries cleanup on worker restart — marks stuck queued/processing AIToolResults as failed
- WaveSurfer fallback to media element for WebM/Opus files that Web Audio API cannot decode
- WebM recordings from microphone now correctly display waveform instead of video player (`MediaFile.is_true_video` property)
- MkDocs search input text visibility in dark header

## [0.1.0] - 2026-03-11

### Added

**Transcription**
- Local transcription with faster-whisper (base → large-v3 models)
- WhisperX integration with word-level alignment and speaker diarization
- Qwen3-ASR 1.7B (Alibaba) for multilingual transcription including Czech
- NVIDIA Parakeet TDT 0.6B (NeMo) — implemented but not available in this release due to dependency conflicts
- Cloud transcription: OpenAI Whisper API, Google Cloud Speech-to-Text V2 (Chirp 3), ElevenLabs Scribe v2, Deepgram Nova-3
- Speaker diarization via pyannote.audio with smart segment merging
- Automatic chunking for long files (>15 min) with exponential backoff retry
- Local and cloud processing queues with concurrency control

**Live transcription**
- Browser microphone recording via MediaRecorder API
- Real-time WebSocket transcription streaming (`/ws/live-transcription/`)
- Two modes: record-only (dictaphone) and live-preview (real-time text)
- Local engine: Silero-VAD + faster-whisper; Cloud engine: Deepgram Nova-3
- Background speaker diarization after session ends

**Media file management**
- Upload audio/video files (MP3, WAV, FLAC, M4A, OGG, MP4, WebM, MOV, AVI)
- Download from URL including SharePoint/OneDrive ("Anyone" links)
- File list with inline audio/video player, rename, download, delete
- Async audio extraction from video files (temp MP3 download or save to library)
- Multiple transcriptions per file

**Transcription management**
- Transcription list with filtering (status, language, model, tags) and search
- Detail view with synchronized audio player (click segment → seek)
- Inline text editing per segment
- Speaker rename: single segment or all occurrences
- Segment flags for marking key moments
- Delete transcription only or file + transcription
- Export to TXT, PDF, DOCX

**Organization**
- User-owned tags with per-user scope
- Tag autocomplete with live search
- Tag filtering in transcription list
- Tag add/remove from transcription detail

**AI summarization**
- Local LLM summarization via Ollama (Qwen3:8B, dual GPU/CPU model support)
- Three built-in templates: Key points & actions, Comprehensive summary, Quick brief
- Custom summary templates (per-user)
- Summary history per transcription
- Export summaries to TXT, PDF, DOCX

**User experience**
- Dashboard with processing queue, statistics, and recent transcriptions
- Czech and English UI with per-user language preference
- Email notifications on transcription completion/failure (opt-in)
- Auto-delete file after transcription (opt-in)
- Configurable data retention per user

**Authentication & SSO**
- Local username/password login
- Azure AD SSO (OpenID Connect) with group-based access control
- Per-user language, model, strategy, and retention preferences

**Security**
- Content Security Policy (CSP) with nonces via django-csp
- Rate limiting on all user-facing endpoints (login, upload, polling, etc.)
- Audit logging: automatic model changes (django-auditlog) + custom user action events
- Media file access control: authenticated owner-only streaming with HTTP Range support
- MIME type validation on upload (python-magic)

**Administration**
- SiteSettings singleton for org-wide configuration (models, strategies, retention, secure mode)
- System diagnostics panel (SMTP, Ollama, OpenAI, Google Cloud, ElevenLabs, Deepgram, Redis, Whisper)
- Usage report view with per-user/period/model/strategy breakdown (superuser-only)
- Celery worker monitoring panel with real-time queue stats (auto-refresh every 10s)

**Deployment**
- Docker Compose stack: web (daphne ASGI), PostgreSQL, Redis, Celery workers
- Optional profiles: nginx reverse proxy, Ollama service
- GPU support (CUDA) for web and Celery containers
- Automated daily cleanup of expired files and transcriptions

[Unreleased]: https://github.com/michaelkalus/InkScriptio/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/michaelkalus/InkScriptio/releases/tag/v0.1.0

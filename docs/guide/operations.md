# Operations

## Backup and restore

Everything that matters is in two places under `DATA_DIR` (default `./data`):
the PostgreSQL database and the `media/` directory. Models can be downloaded
again and do not need a backup. Keep a copy of `.env` in a safe place too; it
contains your secret key and passwords.

### Backup

```bash
# Database (consistent snapshot while the application is running)
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > inkscriptio-$(date +%F).dump

# Media files
tar -C "${DATA_DIR:-./data}" -czf inkscriptio-media-$(date +%F).tar.gz media
```

Take the database dump first and the media archive right after it, so that
every file the database refers to exists in the archive. Backups contain
recordings and transcripts in plain form: store them encrypted and apply the
same retention you promise your users.

### Restore

```bash
docker compose up -d postgres
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < inkscriptio-2026-01-31.dump
tar -C "${DATA_DIR:-./data}" -xzf inkscriptio-media-2026-01-31.tar.gz
docker compose up -d
```

Test a restore on another machine before you rely on your backups.

## Upgrading

```bash
# 1. Back up (see above) and read CHANGELOG.md for the versions you skip
git pull
docker compose up -d --build
docker compose logs -f web
```

Database migrations run automatically when the `web` container starts. New
settings appear in `.env.example`; compare it with your `.env` after each
upgrade. Downgrading across migrations is not supported: restore the backup
taken before the upgrade instead.

## Monitoring

- **Site Settings → System Diagnostics** tests SMTP, Ollama, cloud provider
  keys, Redis and Celery, and the presence of model files.
- **Site Settings → Celery monitoring** shows workers, queues and running
  jobs.
- **Usage report** in the admin interface (superusers) shows usage statistics.
- Logs are in `DATA_DIR/logs/`: `inkscriptio.log` (application),
  `security.log` (sign-ins, blocked uploads, rate limits) and `errors.log`.
- `docker compose ps` shows container state. All services restart
  automatically (`restart: unless-stopped`).

There is no HTTP health-check endpoint yet. For an external monitor, request
the sign-in page (`/en/accounts/login/`) and expect HTTP 200.

## Job behavior

- Local transcription and summaries each run one job at a time; cloud
  transcription runs up to four.
- A job that was in progress when a worker stopped is marked as failed by a
  periodic cleanup task and can be started again from the interface.
- Long recordings are processed in chunks; a failed chunk is retried three
  times, and individual failed chunks can be retried from the transcript page.
- There is no global time limit on a job. A stuck job can be cancelled from
  the interface or by restarting the worker
  (`docker compose restart celery-local`).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `web` exits with `SECRET_KEY is missing or still a placeholder` | Set a real `SECRET_KEY` in `.env` |
| No admin account after the first start, log says the password is a placeholder | Set `DJANGO_SUPERUSER_PASSWORD` and restart, or run `docker compose exec web python manage.py createsuperuser` |
| `could not select device driver "nvidia"` | The NVIDIA Container Toolkit is missing, or the host has no NVIDIA GPU (use `docker-compose.cpu.yml`) |
| `CUDA failed with error out of memory` | Another process is using the GPU, or the chunk length is too large for the model. Lower **chunk duration** in Site Settings, or see "Sharing the GPU" in [Configuration](configuration.md#sharing-the-gpu-with-other-software) |
| Transcript has no speakers | `WHISPERX_HF_TOKEN` is missing, or the pyannote model conditions were not accepted on Hugging Face |
| "Ollama server is not running" | Check `OLLAMA_BASE_URL` from inside the container: `docker compose exec web python -c "import urllib.request,os;print(urllib.request.urlopen(os.environ['OLLAMA_BASE_URL'].replace('/v1','')+'/api/tags').status)"`. Ollama must listen on an address reachable from Docker |
| "Background worker is not running" | `docker compose ps`; check `docker compose logs celery-summary` or `celery-local` |
| HTTP 403 "CSRF verification failed" after sign-in | Add your public URL to `CSRF_TRUSTED_ORIGINS` |
| HTTP 400 "Bad Request" on every page | The host name is missing from `ALLOWED_HOSTS` |
| Live transcription never connects | The reverse proxy does not forward WebSockets for `/ws/`, or the page is not served over HTTPS |
| The browser does not offer the microphone | Microphone access needs HTTPS (or `localhost`) |
| Interface appears unstyled | The browser cannot reach the CDNs listed in [Privacy and data flow](privacy-and-data-flow.md#network-requirements) |
| Google STT: `The model "chirp_3" does not exist in location "global"` | Set `GOOGLE_STT_REGION=eu` (or another specific region) |
| Google STT: `403 ... storage.objects.create` | Grant the service account `roles/storage.objectAdmin` on the bucket |
| "The URL points to a private or internal address" | Upload by URL refuses internal addresses; see `URL_DOWNLOAD_ALLOW_PRIVATE` in [Configuration](configuration.md#upload-by-url-and-sharepoint) |
| Everyone is rate-limited at once on the sign-in page | The reverse proxy does not send `X-Forwarded-For` |

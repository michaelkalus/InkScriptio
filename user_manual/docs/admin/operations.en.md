# Operations

## Backup and restore

Everything that matters is in two places under `DATA_DIR` (default `./data`):
the PostgreSQL database and the `media/` directory. Models can be downloaded
again and do not need a backup. Keep a copy of `.env` in a safe place too; it
contains your secret key and passwords.

### Backup

On Windows use the [commands for PowerShell](installation.md#windows); the
redirection below damages the dump there.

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
APP_VERSION=$(git describe --tags --always) docker compose up -d --build
docker compose logs -f web
```

`APP_VERSION` records which version was built. The application shows it to
signed-in users (never on the login page) in the page footer and on the
**About** page (`/about/`), together with how it relates
to the release: either "Released version v0.6.0" or a development build with
the number of changes after that release. The image contains no git history,
so without `APP_VERSION` the application only knows the latest release listed
in `CHANGELOG.md` and shows for example `v0.6.0+dev` when the code is newer.

Database migrations run automatically when the `web` container starts; the
Celery containers and the native macOS worker wait until they are applied
(at most 15 minutes, `MIGRATION_WAIT_SECONDS`) and only then start. New
settings appear in `.env.example`; compare it with your `.env` after each
upgrade. Downgrading across migrations is not supported: restore the backup
taken before the upgrade instead.

## Monitoring

- **Site Settings → System Diagnostics** tests SMTP, Ollama, cloud provider
  keys, Redis and Celery, the presence of model files and SSO. See
  [System Diagnostics](site-settings.md#system-diagnostics).
- **Site Settings → Celery Workers & Queues** shows workers, queues and running
  jobs, refreshed every 10 seconds. See
  [Celery Workers & Queues](site-settings.md#celery-workers-queues).
- **Usage Report** in the admin interface (superusers) shows usage statistics
  by period, strategy, model and user. See
  [Usage Report](site-settings.md#usage-report).
- Logs are in `DATA_DIR/logs/`: `inkscriptio.log` (application),
  `security.log` (sign-ins, blocked uploads, rate limits) and `errors.log`.
- `docker compose ps` shows container state. All services restart
  automatically (`restart: unless-stopped`).

There is no HTTP health-check endpoint yet. For an external monitor, request
the sign-in page (`/en/accounts/login/`) and expect HTTP 200.

### SNMP monitoring

`scripts/setup_snmp_monitoring.sh` prepares a Debian or Ubuntu host for an SNMP
monitoring system such as LibreNMS. Run it on the host, not in a container:

```bash
sudo bash scripts/setup_snmp_monitoring.sh -c <community> -n 192.168.1.0/24
```

| Option | Meaning | Default |
|---|---|---|
| `-c` | SNMP community string | `public` |
| `-n` | Network allowed to query, in CIDR notation | `0.0.0.0/0` |
| `-l` | `sysLocation` | `Server Room` |
| `-C` | `sysContact` | `admin@example.com` |

The script installs `snmpd` (SNMPv2c), adds the SNMP service account to the
`docker` group, opens UDP port 161 in `ufw` if it is active, and registers
extend scripts that report the container list and resource use, the state of
the InkScriptio containers, and the NVIDIA GPU with its processes. At the end
it prints the values to enter in LibreNMS and the names of the extend entries.

Always pass `-c` and `-n`. The defaults answer anyone who can reach the port
with the well-known community string `public`.

## Job behavior

- Local transcription and summaries each run one job at a time; cloud
  transcription runs up to four.
- A job that was in progress when a worker stopped is marked as failed by a
  periodic cleanup task and can be started again from the interface.
- Long recordings are processed in chunks; a chunk is tried up to three
  times, and individual failed chunks can be retried from the transcript page.
  Parakeet and Canary list a chunk without model output as missing; such a
  chunk cannot be retried individually. The same holds for failed Qwen3-ASR
  chunks (the single-chunk retry re-transcribes with WhisperX). When WhisperX
  is not among the enabled models, the retry is refused.
- There is no global time limit on a job. A stuck job can be cancelled from
  the interface or by restarting the worker
  (`docker compose restart celery-local`).

## Services and queues

| Container | Role | Queue | GPU |
|---|---|---|---|
| `web` | Web application, WebSocket endpoint, local live transcription | | yes |
| `postgres` | Database | | |
| `redis` | Message broker and progress data | | |
| `celery-local` | Local transcription, diarization, audio extraction from video | `local_queue`, one job at a time; the worker process is replaced after 10 jobs so that GPU memory a model library does not release cannot build up | yes |
| `celery-summary` | Summaries | `summary_queue`, one job at a time | |
| `celery-cloud` | Cloud transcription, email | `celery`, up to four jobs | |
| `celery-beat` | Starts the scheduled jobs below | | |
| `ollama`, `nginx` | Optional, started with `--profile ollama` / `--profile nginx` | | `ollama`: yes |

If a worker container is down, jobs for its queue wait until it is back; they
are not lost. Without `celery-cloud` no email is sent, including welcome
messages.

## Scheduled jobs

`celery-beat` starts these jobs. If that container is not running, nothing is
deleted automatically.

| When | Job | What it does |
|---|---|---|
| Daily 03:00 | `cleanup_expired_files` | Deletes files, transcripts and summaries past their retention, and live sessions left without a transcript. Writes one `Retention Cleanup` audit event per affected user |
| Daily 03:30 | `cleanup_audit_logs` | Deletes audit entries older than `audit_retention_days` and blanks file names in usage statistics of the same age |
| Every hour | `cleanup_expired_notes` | Purges ephemeral API notes (`meta.ephemeral`) older than `note_retention_hours` |
| Every 10 minutes and on worker start | `cleanup_orphaned_transcriptions` | Marks a transcription as failed when it is "processing" but no worker is working on it. On worker start it also re-queues jobs that were waiting and lost |

Times follow the application's time zone (`TIME_ZONE`).

## Audit logs

Two logs in the admin interface answer "who did what":

- **Audit Events** (`/admin/accounts/auditevent/`): actions of users and of the
  system, with user, time and IP address. Types include sign-ins and failed
  sign-ins (password, SSO, demo link, API key), uploads, exports, deletions,
  summaries, API key creation and revocation, reads and searches over the API, sent email, `Retention Cleanup`
  and `Audit Log Cleanup`. Entries are read-only; only a superuser can delete
  them.
- **Log entries** (`/admin/auditlog/logentry/`): every change to a record,
  including changes to Site Settings and to user profiles, with the old and
  new value.

Neither log contains transcript or summary text. Both are trimmed after
`audit_retention_days` (see
[Organization-wide Limits](site-settings.md#organization-wide-limits)).

## Management commands

Run them in the `web` container:

```bash
docker compose exec web python manage.py <command>
```

| Command | What it does |
|---|---|
| `cleanup_expired` | Runs the retention cleanup and the note cleanup immediately instead of waiting for the night. With `--dry-run` it deletes nothing and only reports, per user and in total, what the cleanup would delete |
| `reset_test_data --dry-run` | Lists how many files, transcripts, summaries, tags, usage-log and audit entries would be deleted |
| `reset_test_data --confirm` | Deletes all of the above for **every** user, including the files on disk, after you type `yes`. User accounts, Site Settings and summary templates are kept |
| `createsuperuser` | Creates another administrator account |

`reset_test_data` is meant for clearing a trial installation before real use.
It cannot be undone; take a backup first.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `web` exits with `SECRET_KEY is missing or still a placeholder` | Set a real `SECRET_KEY` in `.env` |
| No admin account after the first start, log says the password is a placeholder | Set `DJANGO_SUPERUSER_PASSWORD` and restart, or run `docker compose exec web python manage.py createsuperuser` |
| Containers restart on Windows, log says `exec /app/docker/entrypoint.sh: no such file or directory` | The clone has Windows line endings (version 0.8.0 or older). Update to 0.8.1 or newer and clone again |
| "CSRF verification failed" when signing in over `http://` from another computer | Use HTTPS, or `http://localhost:8000` on the server itself |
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

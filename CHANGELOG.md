# Changelog

All notable changes to this project will be documented in this file.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

### Added

- User manual: measurements on an RTX 5070 Ti 16 GB with Windows 11 (six models, hour-long recordings), including the cost of loading models from a Windows folder

## [0.8.1] - 2026-12-30

### Added

- User manual: guide for the InkScriptio Go recorder (setup, controls, web portal with playback, languages, troubleshooting, building the firmware), in Czech and English
- Windows 11 with Docker Desktop (WSL 2) and an NVIDIA GPU is tested; the installation guide has a Windows section (prerequisites, PowerShell commands, firewall, backup)

### Changed

- The record page offers Whisper Large v3 once. `large-v3` and `whisperx-large-v3` load the same model live; the key behind the entry is `whisperx-large-v3` when it is enabled (it also assigns speakers when the whole recording is transcribed again), otherwise `large-v3`. Only live models that can start now are offered: the files are present and, for cloud, the model is enabled in general too
- Site settings mark a live model that is missing from the general list of enabled models: "not enabled in Enabled local models, will not be offered"
- CI runs the live and recording tests on PostgreSQL as well; SQLite ignores row locks

### Fixed

- Containers did not start from a clone made with Git for Windows (`exec /app/docker/entrypoint.sh: no such file or directory`): Git converted the line endings to CRLF. `.gitattributes` now keeps LF on every platform
- The WhisperX alignment model (about 1.3 GB for Czech) was downloaded again after every update when a Parakeet or Canary job ran before the first WhisperX job: `huggingface_hub` had already fixed its cache inside the container. `docker-compose.yml` sets `HF_HUB_CACHE` for `celery-local`
- `data/`, the default `DATA_DIR` with the database and recordings, was missing from `.gitignore`
- Configuration guide: `OLLAMA_*` in `.env` apply only on the first start, later changes belong in Site Settings; how to create the model with Ollama in Docker
- Installation guide: from other computers sign-in works only over HTTPS, the guide said `http://<host>:8000`
- Live transcription with WhisperX was refused with "Model is not enabled for live transcription" when `large-v3`, which it loads, was not enabled on its own. Only the chosen model has to be enabled; the loaded one has to be available. The live text of such a session is kept as well
- Speakers were never assigned after a live transcription on PostgreSQL (`FOR UPDATE cannot be applied to the nullable side of an outer join`); the transcription stayed without speaker labels
- Flags set during a live transcription were lost once text was on the screen, and when sentences of one speaker were merged. Every flag is now sent as a recording time and marks the sentence spoken at that time
- Docker image build: the manual build step failed with `Pymdownx Highlight requires at least Pygments 2.20+`. The Dockerfile installs MkDocs with its newest dependencies and `requirements.txt` then put Pygments back to 2.19.2; Pygments is now 2.21.0 (which also covers the advisory fixed in 2.20.0). Version 0.8.0 does not build from scratch without this change

## [0.8.0] - 2026-12-22

### Breaking

- **The Device API is replaced by API v1 (`/api/v1/`).** `/api/device/*` and `core/api_views.py` are gone. `GET /api/device/ping` -> `GET /api/v1/me` (new body, no e-mail); `POST /api/device/recordings` -> `POST /api/v1/recordings`; `GET /api/device/recordings/<id>` and `/api/device/notes/<id>` -> `GET /api/v1/jobs/<id>`, which only sees jobs created by the same key (an idempotent replay of a job created by another key, or before the upgrade, answers `409 duplicate`); `POST /api/device/notes` -> `POST /api/v1/recordings` with `meta.ephemeral: true` (a JSON boolean; `meta.save` is gone, uploads are persistent by default). New errors: `403 api disabled`, `403 insufficient scope`, `403 secure mode`; `429` carries `Retry-After`; wrong methods answer `405` before authentication. Existing keys migrate to the `upload` scope and the new master switch `api_enabled` (Site settings, API) is turned on by the migration when an active key with an active owner exists

### Added

- **Single sign-on with any OpenID Connect provider** (Entra ID, Google Workspace, Keycloak, AD FS, Authentik, Okta...), one per installation. Set `OIDC_ISSUER`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET`; the endpoints come from the provider's discovery document (5 s timeout, cached for an hour, last known copy used for up to 24 hours during an outage, HTTPS required unless `OIDC_ALLOW_INSECURE_HTTP`). Optional `OIDC_SCOPES`, `OIDC_SIGN_ALGO`, `OIDC_GROUPS_CLAIM` (dotted path such as `realm_access.roles`), `OIDC_EMAIL_CLAIM` (for example `upn` on AD FS). The `AZURE_SSO_*` variables keep working as an Entra ID shortcut, so existing installations need no `.env` change (`AZURE_SSO_TENANT_ID` must be the tenant GUID). Setup guides for Entra ID, Google Workspace, Keycloak and AD FS in the new manual page *Single sign-on (SSO)*
- **Allowed email domains** for SSO (Site settings, `sso_allowed_email_domains`; plain ASCII domains, exact match). Required for Google: without a domain nobody can sign in, and Google sign-ins also need a matching `hd` claim and a verified email
- The SSO diagnostic checks discovery, the JWKS (fails on an empty key set) and malformed stored groups or domains, and reports the provider host, key count and policy
- Opt-in end-to-end SSO test against a throwaway Keycloak (`docker/keycloak-test/`, `core/tests/test_oidc_keycloak.py`, skipped unless `OIDC_TEST_KEYCLOAK_URL` is set)
- Optional `tailscale` compose profile: a `tailscale/tailscale` sidecar (pinned image, userspace networking, no extra privileges) publishes the web interface on the user's own tailnet over HTTPS via Tailscale Serve (never Funnel), proxying to `web:8000` over the compose network; only port 443 is reachable from the tailnet. Off by default; the standard deployment is unchanged and local access keeps working when Tailscale is down. `TAILSCALE_AUTHKEY` (first login only), `TAILSCALE_HOSTNAME`, state in `DATA_DIR/tailscale`; enable with `COMPOSE_PROFILES=tailscale` in `.env`. `scripts/tailscale_status.sh` prints the state, the real `ts.net` address and what is missing (auth key, HTTPS certificates in the tailnet, `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS`) (see the administrator guide, "Remote access via Tailscale")
- **Claude Desktop extension** (`mcp/desktop/`, packed as `inkscriptio.mcpb` and built in CI): a stdio MCP server that forwards the tools of the server's `/mcp` endpoint unchanged and adds two local tools, `upload_recording` (one audio or video file from the folders allowed in the extension settings, Downloads and Desktop by default; media checked by content; sent to `POST /api/v1/recordings` with a content-hash `recording_id`, so the server recognises a repeated upload (the file is still sent) and reports the earlier job; optional `title`, `language`, `tags`, `model`, `strategy`, `allow_duplicate`) and `get_job` (waits up to 50 s per call; an `upload`-only key gets the transcript page by page unless the account's reading is blocked). Three settings: address, API key, allowed upload folders. When the server refuses the key or the administrator has the API or MCP switched off, neither local tool sends anything; an upload, and transcript text from `get_job`, also need a successful `whoami` in the same call. The API key is filtered out of everything passed on to the assistant, and the server's answers are size- and time-limited. Node.js 20.3 or newer, no runtime dependencies; licence notices of the bundled packages ship as `THIRD_PARTY_LICENSES.txt`. Docs: `user_manual/docs/user/mcp.md`
- **Parakeet Ultra 0.6B** (`parakeet-ultra`), Moondream's post-trained NVIDIA Parakeet TDT 0.6B v3 (CC-BY-4.0, same architecture and tokenizer), as a local model in the existing NeMo pipeline: same speed, memory, chunking, diarization and 25 languages as Parakeet. On the Czech 60-minute audiobook it scored 13.6 % WER / 3.2 % CER against 17.2 % / 4.1 % for Parakeet v3 and 13.0 % / 3.1 % for Whisper `turbo` (speech recognition 36 s against 2 min 9 s for `turbo`, RTX 3060). Moondream publishes it only in the transformers layout, so `scripts/download_parakeet_ultra_models.py` builds `PARAKEET_MODELS_DIR/parakeet-ultra/parakeet-ultra.nemo` from it and the Parakeet v3 checkpoint (`core/parakeet_convert.py`; the name mapping reproduces NVIDIA's own .nemo bit for bit); there is no hub fallback, and the model is offered only when the file exists. Enable it under Enabled Models. Not offered on the macOS worker. Moondream's Photon runtime is proprietary and is not used. The language cannot be set: on real Czech parliament speech the model switched into another language or garbled a chunk start in 2 of 30 speeches, which the model guide and the benchmark page point out. Migration `0077` (model choice)
- **Phonon 2.5** (`phonon-2.5`, Fermion Research, CC-BY-4.0, based on NVIDIA Parakeet TDT 0.6B v3) as an optional local model on the native macOS worker. `scripts/setup_phonon.sh` installs the runtime (`requirements-phonon.txt`) into its own virtual environment and downloads the model to `DATA_DIR/models/phonon`; the worker runs it as a subprocess (`core/phonon.py`), because `transformers` 5 needs `huggingface-hub` 1.3 or newer and pyannote.audio 3.4 needs 0.x. Runs on the CPU by default (`FERMION_DEVICE=cpu`), which is faster and needs far less memory than its MLX engine. Offered only on macOS and only once installed; jobs never download it. 25 European languages, detected automatically; word timestamps, diarization; cancelling a job during speech recognition stops the process within seconds. New settings `PHONON_VENV`, `PHONON_MODELS_DIR`, `FERMION_DEVICE`; migration `0079` (choices only)
- The hardware guide states that its WER and CER figures were measured on Czech speech only, and lists Parakeet Ultra and Whisper `turbo` in the audiobook tables
- **Automation webhooks** ("Call webhook" step, channel `webhook` = "Webhook (signal only)", allowed separately in Site settings together with the new list of allowed hosts `automation_webhook_allowed_hosts` and the switch `automation_webhook_allow_private`; empty list = webhooks off). The step POSTs a content-free signal to one of the user's endpoints at Make, Zapier, Power Automate or similar: event, `delivery_id`, transcription / summary / automation / run ids, relative API paths, `transcript_incomplete` and `readable_until` (7 days), signed with `X-Inkscriptio-Signature: t=<ts>,v1=<HMAC-SHA256 over "<ts>.<body>">`. The scenario then reads the transcription through API v1 with the user's own `automation` key (see the next entry). At most 3 tries (connection error, time-out, 429, 5xx), every try re-checked (channel, host list, sign-in age, endpoint, address), public addresses only unless allowed, no redirects; the step runs at most once and receivers deduplicate on `delivery_id`. The sign-in age limit stops the webhook like the email with the summary. New page **Settings -> Webhook endpoints** (`/settings/automations/webhooks/`): add an endpoint (name + URL, checked against the allowed hosts, at most 10 per user), the signing secret is shown once in the response, the URL is never shown again (lists, editor, audit and logs carry the host only), **Send test** sends a `ping` signal (5/min, no delivery row), deleting an endpoint disables the automations that use it. URL and secret are stored encrypted with a key derived from `SECRET_KEY`: rotating `SECRET_KEY` means users have to create their endpoints again. Audit events `WEBHOOK_ENDPOINT_CREATED`, `WEBHOOK_ENDPOINT_DELETED`, `WEBHOOK_ENDPOINT_TESTED`, and `AUTOMATION_EXTERNAL_SEND` with `channel: webhook` (ids, host, status only). Docs: `user_manual/docs/user/automations.md`, admin `site-settings.md` and `privacy-and-data-flow.md`
- **API key scope `automation`** ("Read transcriptions announced by a webhook") for the scenario that receives a webhook signal. Such a key holds no other scope (model, both forms and `ApiKey.create_key` refuse a combination; duplicate scopes are stored once) and reads only `GET /api/v1/transcriptions/<id>` and `.../content`, only for the owner's own transcriptions a signal announced, for 7 days after the signal (`WebhookDelivery.readable_until`, decided in `core/access.py:api_announced`). Anything else is `404 not found`; list and search answer `403 insufficient scope`. Every request answers `403 automation disabled` while `automations_enabled` is off, the `webhook` channel is unticked or the allowed host list is empty, so unticking the channel cuts off every such key at once. Secure mode for summaries and the sign-in age apply as for `read`; through MCP the key reads nothing. `API_READ` audit rows record the scope used. **Who creates them:** an administrator in the admin interface (API Keys), who hands the key over; users only when the new switch `automation_keys_self_service` (Site settings, API; default off) is on and they are not in secure mode for summaries, checked again when the form is submitted. Switching it off later leaves existing keys working. Users see and can revoke keys the administrator made in their name; a user with a webhook step but no `automation` key is told to ask the administrator. Creating a key in the admin interface now writes `API_KEY_CREATED` (acting administrator, `owner_id`, `created_by_admin`, never the key) in the same transaction as the key and shows the key only after both were written; owner and scopes of an existing key can no longer be changed in the admin interface. Docs: `user_manual/docs/user/api.md`, `automations.md`, admin `site-settings.md`, `users.md`, `privacy-and-data-flow.md`
- **Automation email step without content** ("Send notification by email", channel `email_notification` = "Email notification (no content)", allowed separately in Site settings) and a **skip notice**: when an outgoing automation step (the email with the summary, a Cloud-mode summary) is refused because the owner has not signed in to the web application within `api_read_sign_in_max_age_days`, the owner gets one content-free email per period without a sign-in; if that one email cannot be delivered it is not repeated (`UserProfile.automation_skip_notified_at`, claimed by a single conditional update; audit event `AUTOMATION_SKIP_NOTICE`). Skipped steps are never delivered later. Docs: `user_manual/docs/user/automations.md`
- **MCP endpoint** (`POST /mcp`, stateless Streamable HTTP, protocol revisions 2026-07-28, 2025-11-25, 2025-06-18 and 2025-03-26) for AI assistants, authenticated with API keys of scope `read`. Read-only tools `whoami`, `list_transcriptions`, `search_transcriptions`, `get_transcription` and `read_transcript` reuse the API v1 data functions, so visibility, secure mode, the sign-in age check and the AI notice are identical; transcript and summary text is marked as data. New switch `mcp_enabled` (Site settings, API; needs `api_enabled`), Origin validation, 64 kB request limit, per-user rate limits, audit events with ids only. `scripts/mcp_conformance.py` checks an installation with the official Python client. Verified with Claude Code and opencode (local Ollama model). Docs: `user_manual/docs/user/mcp.md`
- MCP `whoami` also lists the transcription methods the account may use (`Transcription methods you may use: local: ...; cloud: ...`, model keys after the organization's settings and secure mode) and the default method (`Default: <model> (<local|cloud>).`, or `Default: none available.`); its structured content gains `methods` and `default_method`
- **API v1: choose the transcription method on upload.** `POST /api/v1/recordings` reads two optional `meta` fields, `model` (a model key) and `strategy` (only `local` or `cloud`; the stored spellings `local_secure` / `cloud_fast` are refused as `unknown_strategy`), checked through the shared method policy (`core/transcription_policy.py`): the organization's settings always win and an explicit choice is never replaced. A refused choice answers `400 {"error": "transcription method not allowed", "detail": "<reason>"}` and stores nothing (the `405` body `method not allowed` for a wrong HTTP method is unchanged). The `201` body reports the method used in `model` and `strategy` (`local` / `cloud`), and the `API_UPLOAD` audit event records `model`, `strategy` and `replaced_default`. An idempotent replay still returns the existing job and ignores `model` / `strategy`, even when its method would be refused now
- **Reproducible Czech ASR benchmark** (`bench/`): three test sets - a one-hour public-domain audiobook, a synthetic 58-minute meeting with five degraded variants, and 30 speeches from the Chamber of Deputies (ParCzech4Speech, 30 speakers, 60 minutes) - with the scripts that run each model and score WER, CER and diarization, and the stored results. The manual gains the page **Measuring model accuracy** (`user_manual/docs/admin/benchmark*.md`) with the method, the result tables and the steps to repeat a run or measure another model
- **Load benchmark** `scripts/benchmark_load.py`: recordings uploaded at once through the API (`queue`), simultaneous live transcriptions (`live`) and simulated browser users (`web`), with optional GPU memory sampling. Described in the manual under Hardware and platforms
- **API v1 read endpoints** for an LLM / MCP client (scope `read`): `GET /api/v1/transcriptions` (filters, paging), `GET /api/v1/transcriptions/<id>` (with summary), `GET /api/v1/transcriptions/<id>/content` (segments / text / txt / srt / vtt, paged, `revision` check), `POST /api/v1/search` (server-side, case-insensitive and accent-sensitive, with snippets), `GET /api/v1/me`, `GET /api/v1/openapi.json`. API keys get scopes (`read`, `upload`) chosen at creation; secure mode for summaries blocks `read` keys and every read endpoint. Own transcriptions plus those shared with export allowed (summary only with `include_summary`); ephemeral notes never. `ai_disclosure` accompanies every content format. Reads and searches are audited (`API_READ`, `API_SEARCH`: ids, key prefix and query length, never text). Rate limits per user: list, detail, content and jobs 120/min, search 30/min, upload 20/h. Reads need a recent web sign-in: `api_read_sign_in_max_age_days` (Site settings, API; default 30, empty = no limit) makes read endpoints answer `403 sign in again` once the key owner's last sign-in is older, so a person removed from SSO stops reading through the API; `/me` reports it as `read_blocked_by_sign_in_age`; a silent SSO session refresh counts as a sign-in. When the job queue is unreachable, `POST /api/v1/recordings` answers `503 queue unavailable` (with `Retry-After`) and keeps nothing, so a retry with the same `device_id` + `recording_id` starts over
- **Overview of what is shared**: the list of own transcriptions and the dashboard mark a shared transcription with a *shared* badge (with whom: people, groups, link), and a **Sharing** filter keeps only what is shared right now, optionally by kind. The administration list of shares gets a **State** filter (running, expired, ended)
- **Sharing with a directory group** (off by default; Site settings → Sharing, groups listed under Sharing groups): the owner shares a transcription with a group of the identity provider (Entra ID). Everyone who was in the group at their last SSO sign-in can open it; membership comes from the `groups` claim, the application asks nobody and sends nothing out
- **Transfer of ownership** (administration, superuser): the transcriptions of a user, or selected transcriptions, move to another active account together with their recordings, summaries, edit history and tags; shares continue under the new owner inside one organization. Meant for an owner who leaves, whose shares are suspended once the account is deactivated
- **Sharing, second part** (each piece off by default; Site settings → Sharing): a share can have an **end date** (with a default and a longest time set by the administrator), the owner can allow a recipient to **export** (same generators, same AI notice, every export audited), a **Manager** role may share the transcription further and manage other people's shares, a **link for the organization** opens the transcription to any signed-in user of the same organization who has it (token shown once, only its hash stored, one valid link per transcription, never without sign-in), and the recipient of a new share can get an **email** with the name of the person sharing and a link to the application (no title, no text)
- **Sharing transcriptions inside the organization** (off by default; Site settings → Sharing). The owner shares a completed transcription with a colleague of the same organization as a **Viewer** (read, play) or an **Editor** (also correct the text, with every change in the edit history), with or without summaries and the recording. Recipients find it under **Transcriptions → Shared with me**; export, summaries, tags and deletion stay with the owner, the recording can only be played. No public links, no email, nothing leaves the server. Shares end with the transcription (also by retention), when the recipient's account is deactivated, or when the owner ends them; sharing events and recipients' accesses go to the audit log without any text. Accounts without an organization and the demo account never take part
- **Edit history of a transcription.** Every saved change of a sentence, a speaker or the title is recorded with its author, time and the wording before and after. The detail names the last editor and links to **Edit history**, where a change can be undone (**Restore the earlier wording**; the restore is itself an entry). The history is deleted with the transcription and stays out of the audit log
- Organization of an account (`UserProfile.organization`, one organization per installation): set for SSO accounts at sign-in, empty for local accounts until an administrator chooses it. Groundwork for sharing transcriptions within the organization
- Export formats are configurable in Site settings → Export Formats (`SiteSettings.enabled_export_formats`, checkboxes; nothing checked = all). Switched-off formats disappear from the Export menus of transcriptions and summaries and their export URLs return 404
- SRT and VTT export of a transcription in the web UI (same generators as the device API; VTT carries the AI notice in a `NOTE` block). Summaries keep TXT/PDF/DOCX
- AI Disclosure switch "metadata formats only" (`ai_disclosure_metadata_formats_only`, off by default): only formats that carry the AI notice as metadata (PDF, DOCX, VTT) are offered; TXT and SRT are refused in the web UI (404) and by the device API (`format=txt|srt` → `400 {"error": "format disabled"}`)
- API: `ai_disclosure` object (`transcript` / `summary` notice) in every `status: done` response while the AI notice is switched on

### Changed

- Dependency updates for published advisories: nltk 3.10.4 (was 3.9.2; used by WhisperX for sentence splitting) together with its new dependency defusedxml 0.7.1, brotli 1.2.1 (was 1.2.0), and `requirements-macos.txt` brought back in line with `requirements.txt` (Django 5.2.20, Daphne 4.2.3, requests 2.33.1, python-dotenv 1.2.4; the macOS file had stayed on Django 5.2.10)
- **A refused silent SSO session check now signs the user out** (it used to leave the session running). A provider outage is bridged for at most 60 minutes since the last successful check; a check that comes back as a different user ends the session
- **SSO sessions without a successful provider check end after `OIDC_MAX_UNCHECKED_SECONDS`** (default 8 hours, minimum 4500 s): past that point a plain page load goes through the silent check first, any other request ends the session and a new live-transcription connection is refused. Keep the value above the longest expected recording, or its upload is refused
- A failed SSO attempt returns to the sign-in page and leaves an existing session alone
- SSO audit details carry the provider host and a fixed reason code (`provider_http_error`, `discovery_unavailable`, `token_invalid`, `not_allowed`, `subject_changed`, `session_expired`) instead of the provider's error text
- Allowed SSO groups must be exact values without surrounding spaces; the admin refuses others
- `/oidc/logout/` returns to the sign-in page in the site's default language, so one post-logout redirect URI (`https://<host>/en/accounts/login/`) is enough at the provider
- Pillow 13.0.0 (was 12.3.0): fixes six advisories published for Pillow up to 12.3.0, among them a heap buffer overflow in the JPEG decoder (GHSA-8g5g-8vmr-9782) and out-of-bounds reads in the TIFF decoder and encoder. Pillow is used through ReportLab, python-docx and matplotlib. `gradio` 6.5.1, installed only as a dependency of `qwen-asr`, still declares `pillow<13`; the application never imports it (only the `qwen-asr` command-line demo does), and the image installs with `--no-deps`
- **Behaviour change for existing installations:** the existing `email` automation channel keeps working, but the email with the summary and cloud summaries started by automations now need the owner to have signed in to the web application within `api_read_sign_in_max_age_days` (default 30 days; empty = no limit). Otherwise the email is not sent (and not sent later) and a Cloud-mode summary fails (not made later); an Automatic-mode summary is simply made by the local model, nothing is skipped; the check is repeated right before the text is sent to the provider. The email and the Cloud-mode summary each count toward the single skip notice
- **An account linked to SSO can no longer sign in with a password, anywhere, superusers included.** Linking an existing account (`sso_link_allowed`) now removes its local password, and the next SSO sign-in of an account linked earlier does the same. The sign-in page and `/admin/` refuse such an account with the usual wrong-password message; the audit log records `sso_account`. The admin password pages, the password reset link and e-mail, and the demo link refuse it too. Before upgrading keep at least one local administrator that is not linked to SSO. To give a linked account a password again, delete its row under **Identity SSO**, then set a temporary password on the user page. Sessions opened with a password or a demo link before the upgrade end at the upgrade; SSO sessions continue.
- API v1 upload (`POST /api/v1/recordings`, also with `meta.ephemeral: true`): a stored default method that cannot be used (the organization does not allow it, it is cloud while secure mode is on, or its local model is not installed) is replaced by an allowed local model that can transcribe the language. A disallowed default used to be used as stored; only a default local model that is not installed was queued and then failed in the worker
- API v1 upload: when the default method cannot be used and no allowed local model can transcribe the language, the upload answers `400 {"error": "no transcription method available"}` and stores nothing
- API v1 upload, request without `model` / `strategy` whose default method cannot be used and whose default model lacks the language: when another allowed local model supports the language the upload now succeeds with that model (before: `400`); otherwise the `400` body is now `{"error": "no transcription method available"}` (before: `The default model does not support the language "<code>"`). When the default method can be used but lacks the language, the old body stays
- API v1 upload: the `201` body has two more keys, `model` and `strategy`; the replay (`200`) and `409 duplicate` bodies are unchanged
- API v1 upload: `meta.model` and `meta.strategy` used to be ignored and are now read; a client that already sends one of them with a value the organization does not allow gets `400 transcription method not allowed`. Values that are not strings are still ignored
- Queued cloud transcriptions are re-checked when the worker starts them: when secure mode was turned on for the owner or the model was taken off the cloud model list after queueing, the job fails with a fixed message (*Cloud processing is no longer allowed for this account.* / *This cloud model is no longer enabled.*; an owner without a profile row gets the first one) and no audio goes to the provider
- Recording upload after a live session without live text (`/record/upload/`): the session's stored model and strategy must be allowed now; otherwise a session started as local always gets an allowed local model, and a session started as cloud gets the user's own default method when it is allowed and supports the language, else an allowed local model (`replaced_default` in the audit). Uploading the recording of a session that already has a transcription again (a browser retry after a lost response) answers exactly like the first upload and stores and starts nothing. When the job cannot be queued, the upload answers `503` and keeps nothing (the session keeps its live text), so the retry starts over
- The worker re-check of queued cloud jobs also covers a job whose `owner` is empty: it checks the media file's owner, and a job without any owner or profile fails closed with *Cloud processing is no longer allowed for this account.*
- Queued local transcriptions are re-checked too: a model the administrator took off the enabled local list after queueing fails the job with *This model is no longer enabled.* before inference (an empty list still allows every model; unknown model keys are unchanged)
- Live transcription (WebSocket `/ws/live-transcription/`) goes through the shared method policy (`core/transcription_policy.check_method`): at start for the chosen model and, for a local session, for the model the engine really loads (`whisperx-large-v3` loads `large-v3`, both must be allowed; the live model lists still narrow further). The same decision runs every 10 s while an engine runs and before every `pause` / `resume`. A session that is no longer allowed (secure mode for cloud, model off the enabled list, `live_streaming_enabled` off, or a check that fails) is ended at once: the engine is stopped, audio after that is dropped, the session is stored as `stopped` without live text, audit `live_stop` with `denied: <code>`, the socket gets `{"type": "error", "code": <code>, "recoverable": false}` and closes with 4003. Uploading the recording then starts a full batch transcription with an allowed method. Refusals at start carry `code` too and `live_start` audit rows hold the code; an allowed start records `loaded_model` when it differs from the chosen model. A user without a profile is refused also for local sessions. The record page no longer reconnects after a non-recoverable error
- Recording upload of a live session with live text whose stored method is no longer allowed (secure mode switched on, model switched off between start and upload): the live text is dropped and the whole recording is transcribed in batch with the existing fallback (a cloud session in secure mode goes to an allowed local model, a local session never to cloud). A cloud session whose model was switched off while the user is not in secure mode is transcribed in full by a method the user is still allowed, which may be the user's cloud default (before, the live text was kept and nothing more was sent to a provider). For a local `whisperx-large-v3` session the live text is kept only when `large-v3` (the model live transcription loads) is allowed too. It used to answer `403` on every retry, so the recording could not be uploaded. An upload without a live session (the socket never connected or the start was refused) keeps a local strategy selected on the record page instead of falling to a cloud default
- Recording upload of a live session: the session is claimed atomically before anything is stored, so two overlapping uploads never start two jobs; the second answers `409` (*This file is still being processed. Try again in a moment.*) until the first has queued its job, and a failed upload undoes only its own changes (including tags it created) and releases the session for a retry
- Saving an edit no longer overwrites a change somebody else (or another window) saved in the meantime. When the same sentence changed since the page was loaded, the editor shows the current wording and asks whether to keep it or save yours; renaming a speaker everywhere and replacing the whole text ask for a reload instead
- **SSO accounts are bound to the identity at the provider (issuer + subject), no longer to the email address.** A sign-in through SSO with the email address of an existing account that is not bound to that identity is refused (audit event `SSO Link Refused`) instead of opening the account. An administrator allows the binding for one sign-in with the new profile switch `sso_link_allowed`. Accounts created through SSO earlier are bound automatically at their next sign-in; local accounts that were used through SSO by email need the switch ticked once. Bound identities are listed under **SSO Identities** in the administration
- ID tokens issued for another tenant than `AZURE_SSO_TENANT_ID` are refused
- Settings are split into sections with a side menu (on a phone a **Section** picker): General, Transcription, Privacy & data, Automations, Summary templates and API keys. Each section is its own page with its own **Save** and saves only its own values, so automations and API keys are no longer hidden at the bottom of one long page. The transcription section shows the model and strategy actually in use (also when Secure mode hides the strategy choice)
- Summary templates moved under Settings (`/settings/templates/`); the old `/templates/` address redirects there and the separate **Templates** item left the account menu
- Notification emails (transcription completed or failed, welcome, password reset, automation summary, SSO admin notice) use the new look of the application: the logo above a light card, IBM Plex type, a status chip with the file name as the heading, and dates in a monospace font. The completed email also links to the list of transcriptions

### Fixed

- Parakeet Ultra is offered in the upload forms only once its checkpoint has been built and is complete (an empty or cut-short `parakeet-ultra.nemo` no longer counts); a missing checkpoint names `scripts/download_parakeet_ultra_models.py` in the upload error. The build script runs one build at a time, pins the base checkpoint revision, rebuilds an incomplete file instead of trusting it, and removes partial archives after a failed save. The benchmark runner uses the production Ultra path and no longer falls back to Parakeet v3 when the checkpoint is missing
- The recording page no longer hangs on "Uploading" when the user was signed out before the upload (for example an SSO session past `OIDC_MAX_UNCHECKED_SECONDS`): it says that the recording was not uploaded and offers it for download, so it can be uploaded after signing in again
- **Canary 1B v2 dropped passages of multi-speaker recordings** (#9): on whole 10-minute chunks the model sometimes ended its output early, and passages of quick turn-taking were lost (26 gaps, about 7 of 58 minutes, on the benchmark meeting), while the transcription was still marked completed. Each chunk is now cut into speech windows of at most 20 s by the Silero detector that ships with faster-whisper and the windows are decoded in batches of 8 (`core/tasks.py:_speech_window_files`, `CANARY_WINDOW_SECONDS`). Normalised WER on the benchmark: meeting 29.6 % -> 12.5 % (all five degraded variants 11-14 points better), Krysar audiobook 19.2 % -> 16.8 %, parliament speeches 10.1 % -> 8.5 %; transcription is about twice as fast because silence is no longer decoded. Parakeet is unchanged
- Docker: only `web` and `celery-local`, which share the model volumes, download the speech models at start (`DOWNLOAD_MODELS`, set per service in `docker-compose.yml`), and they take turns through a lock on the shared `torch_cache` volume, so they never fetch the same files at once and `celery-local` starts with its models in place. Before, `celery-cloud`, `celery-summary` and `celery-beat`, which have no models volume, each fetched Whisper and pyannote into their own container layer on every recreate (about 3 GB each, plus the 6.4 GB Canary file when `DOWNLOAD_CANARY_MODEL=true`). The pyannote download now goes to the cache diarization actually reads (`PYANNOTE_CACHE`, default `~/.cache/torch/pyannote`, the `torch_cache` volume in Docker); it used to go to `PYANNOTE_MODELS_DIR`, where nothing loaded it from, and the entrypoint's presence check was satisfied by unrelated files there. The check now requires every file the pipeline loads, and a failed download makes the script fail so the next start tries again. `celery-cloud` mounts `torch_cache` for the diarization of cloud providers without their own (Google STT); the native macOS worker reads `torch_cache/pyannote` too unless it already has its own copy under `models/pyannote`. `segmentation-3.0` is fetched as a model, which removes the confusing `ERROR: 'pipeline'` line from the start-up log (#6)
- Speaker diarization for Google STT runs on the CPU when the worker has no GPU. `WHISPER_DEVICE` comes from the shared `.env`, so on a GPU installation `celery-cloud` (no GPU reservation) tried to move pyannote to CUDA; the error was only logged and the transcript completed without speaker labels. Diarization now uses `cuda` / `mps` only when the process has that device and logs a warning otherwise. When diarization of a Google STT transcript still fails, the detail page says *Speakers could not be identified, so the transcript has no speaker labels.* (#8)
- Docker: only the `web` container runs database migrations at start. Every container used to run `migrate` at once, so an upgrade with several migrations failed in some of them (`already exists` errors) and they restarted before coming up. `web` sets `RUN_MIGRATIONS=true` and the Celery containers `RUN_MIGRATIONS=false` in `docker-compose.yml` (a value in `.env` does not change either); the Celery containers and the native macOS worker wait in `scripts/wait_for_migrations.py` until the migrations are applied (wall-clock limit `MIGRATION_WAIT_SECONDS`, default 900; then they exit with the last check's output and Docker restarts them). The admin account from `DJANGO_SUPERUSER_*` is also created by `web` only. A container started on its own still migrates (`RUN_MIGRATIONS` defaults to `true`)
- API v1 upload: a refused upload no longer leaves a stored file behind (the language refusal used to come after the file was saved)
- **Live transcription after a lost connection.** A session whose connection dropped stayed "active" for two days: the browser could not reconnect (403), the user could not start another live transcription, and three such sessions blocked it for everybody. The slot is now freed when the connection ends, and within two minutes when the server process itself died; sessions stuck from earlier stop blocking right after the upgrade
- A live recording whose connection was interrupted no longer ends as a finished transcript with a part missing. The live text continues after the reconnect and the final transcript is made from the complete recording
- The limit of simultaneous live sessions (`max_concurrent_live_sessions`) and the limit of one session per user also hold when several sessions start at the same moment
- The deletion date shown with a transcription follows the retention of its owner (it used the settings of whoever was looking, which only matters now that transcriptions can be shared)
- Deactivating an account now also ends its running sessions when the user signed in through SSO. Until now such a session kept working (pages, uploads, new API keys) until it expired; new sign-ins were already refused
- With `WHISPER_LOCAL_FILES_ONLY=True`, WhisperX and Whisper large-v3 turbo were reported as missing although their files were downloaded, so both were refused in the web form and in API v1. The check now looks in the folders faster-whisper really uses, and the diagnostics list turbo too. An interrupted download no longer counts as a downloaded Whisper model, and WhisperX loads its Whisper model without contacting Hugging Face (#20)
- **New Template** on the summary templates page did nothing, and the confirmations for deleting a template and for sending a password reset in the administration never appeared: they used inline event handlers, which the Content Security Policy blocks. A test now rejects inline handlers in any template
- Saving Settings no longer switches off the email notification preference when email notifications are disabled for the whole site
- Changing the interface language in Settings now reloads the page in the new language
- Retrying a failed part of a WhisperX transcription follows the transcription method policy: when the administrator has disabled WhisperX, the retry is refused with a message, and the worker checks the enabled list again before it starts (#16)

### Security

- SSO: the ID token's issuer, subject, audience (this client only), `azp` and expiry (60 s leeway) are validated; userinfo is accepted only for the same subject and never overrides ID token claims
- SSO: a crafted callback link with an unknown state can no longer sign a user out
- SSO: the one-time account link permission (`sso_link_allowed`) is consumed atomically and cannot be used twice
- SSO: a malformed allowed groups or domains value refuses sign-in instead of lifting the restriction
- `/oidc/authenticate/` is rate limited to 30 requests per minute per client IP

## [0.7.0] - 2026-12-09

### Added

- The administration is available in Czech as well as English: the menu, model and field names, help texts, Site Settings groups, the demo link, Celery and diagnostics panels (including the test results), the usage report and the messages shown after saving. The language is switched in the account menu at the bottom left of the administration and is saved to the profile, the same as in the application. The manual shows the administration screenshots in the language of the manual
- `CACHE_URL`: the rate-limit counters (login, upload and others) can be kept in Redis (`CACHE_URL=redis://redis:6379/1`, set in `.env.example`), where they survive a restart and are shared by all processes. Without it the cache stays in the memory of the web process, as before. Existing installations: add the line to `.env` and restart the stack
- Transcription detail: search also matches speaker names and IDs (typing `SPEAKER_03` or a renamed speaker's name finds that speaker's segments; an exact speaker name matches only that speaker)
- Deployed version in the page footer and an **About** page (`/about/`), both for signed-in users only (nothing is shown on the login page), that shows whether the installation runs a released version or a development build ("3 changes after release v0.6.0"), with links to the manual, releases, source code and license, plus the full version string and the commit
- The version comes from the `APP_VERSION` Docker build argument (`APP_VERSION=$(git describe --tags --always) docker compose up -d --build`), from the `VERSION` file in a downloaded release archive, from `git describe` in a clone, and otherwise from the latest release in `CHANGELOG.md` (shown as `v0.6.0+dev` when the changelog lists unreleased changes)
- User automations (**Settings → Automations**): a trigger (a transcription is completed, or another automation completed), conditions on tags (any or all of the chosen tags) and on the source (upload, URL, recording, Device / API), and up to five ordered steps. The actions are "create a summary" with a chosen template and "email the summary" to the user's own address; a step can use the result of the previous one, and an automation can be chained after another one (up to three levels deep). A failed step stops the automation, never the transcription, and every automation keeps a run history showing the status of each run and the reason of a failed step (per-step detail is in the admin); a run on a transcript with failed parts is marked in the history and its summary email carries a warning
- Administrator switches in Site Settings: automations on or off, outgoing channels (email) on or off, and an hourly cap of automated summaries per user (emails are not capped). Automated summaries and emails are audited (`AUTOMATION_*` events, including each external send before it happens); the audit and run data hold ids and names only, never transcript or summary text
- Summaries created by an automation say so on the transcription detail ("Created by automation: name")
- Tags can be entered on the recording page and in the create-transcription dialog
- Several files at once: the dashboard, the upload form and the Files page accept up to 10 files in one go (pick or drag). They are sent one after another with the same settings (model, language, tags, delete after transcription, email notification), each with its own progress row; a failed file does not stop the others and has a **Try again** button. One download link at a time, as before. A file over the size limit (`UPLOAD_MAX_FILE_MB`, default 500, keep it in step with the reverse proxy) is refused in the browser before it is sent; dropped folders are left out with a notice; **Try all again** retries every failed file
- Czech README (`README.cs.md`) with a language link and badges in both READMEs; the user manual has a page on automations (Czech and English) and the Site Settings page describes the automation switches

### Changed

- A summary now re-checks the user's permissions (provider, secure mode, administrator settings) right before the text is sent to a provider, and fails right away with a clear message when it cannot start, instead of being queued and failing later
- macOS on Apple Silicon: local transcription in a native worker on the Apple GPU (`scripts/macos-worker.sh`, `requirements-macos.txt`), while the web app, Postgres, Redis and the other workers stay in Docker (`docker-compose.macos.yml`). Whisper `tiny`…`large-v3` and `turbo` run through mlx-whisper, Parakeet TDT 0.6B v3 through parakeet-mlx, pyannote diarization on PyTorch MPS; `whisperx-large-v3` maps to MLX `large-v3` with diarization. Canary and Qwen3-ASR are not offered on macOS. On a MacBook Pro M2 Pro, a 3-minute meeting took 4.7 s with Parakeet and 18 s with Whisper `turbo` (62 s for faster-whisper on the CPU); diarization took 15 s on MPS instead of 129 s on the CPU. MLX Whisper decodes only the speech windows found by Silero (`silero-vad`), at most 30 s each, like WhisperX on Linux; on a one-hour Czech audiobook WhisperX took 11 min 31 s with 13.3 % WER (one pass over the whole file: 30 min 31 s, 20.7 %), Parakeet 3 min 58 s. Setup in `user_manual/docs/admin/hardware.en.md#macos`
- `MEDIA_ROOT` can be set from the environment (the native macOS worker reads the Docker media bind mount)
- Upload limit raised from 10 to 30 files per user and hour (`RATELIMIT_UPLOAD_RATE`), because every file of a multi-file upload counts; audio extraction keeps 10 per hour and has its own setting (`RATELIMIT_EXTRACT_RATE`)
- One new look for the whole application, matching the website: IBM Plex type, the logo's ink blue as the only accent, quieter surfaces and plainer copy (#18)
- Navigation: a top bar with Dashboard, Transcriptions, Files and Manual, the **Record** and **New Transcription** buttons on the right, and an account menu (initials) with Settings, Templates, language switch and sign-out; on a phone everything sits in one ☰ menu (#19)
- Dashboard in three levels: the blue **New transcription** panel with drag and drop, **Choose file**, **Paste a link** and a line with the default model, language and where the file is processed; a framed **Processing** panel with your running transcriptions and summaries, a job count ("1 processing · 2 waiting") and the server queue, shrinking to one line when empty; a plain **Recent transcriptions** list with tags, speakers, duration and a *summary* badge; a quiet band with this month's transcriptions and audio plus storage. The top bar hides **New Transcription** on the dashboard (a Record button takes its place on a phone). A quick upload runs only locally with an available default model and language, otherwise the button opens the full form, so a recording never goes to a cloud provider without the user seeing it (#21)
- Transcription detail: the transcript takes the main area, grouped by speaker with a colour per speaker; a pinned player bar with speed, volume and keyboard shortcuts (space, ±5 s); search with previous/next; the summary, speakers, tags and processing details in a side panel; the summary tab appears only once a summary is finished; delete and copy actions moved into a ⋯ menu; the detail script moved to `static/js/transcription_detail.js` (#22)
- User manual: texts and screenshots (Czech and English, 2x) follow the new interface; `scripts/manual_walkthrough.py` uses the new tag field and summary panel and captures at 2x
- The same look on every page, not only the dashboard and the detail: **Transcriptions** uses the dashboard's table (name with tags and the *summary* badge, speakers, duration, finished) on a white framed surface, with the status shown for rows that are not finished; **Files** uses the same table style, durations as `00:04` and dates as "today 18:44"; the drop zone of the upload form and of the Files page is the dashboard's blue panel with a **Choose files** button; selects, checkboxes, cards and page titles look the same everywhere; the delete confirmation is a narrow panel; automation steps use the ink accent only. Czech texts say "automatizace" throughout
- Transcription detail and editing: on a wide screen the transcript scrolls in its own frame, so the page stays short and the player, the side panel and the search stay in view; the row with the tabs and the search stays pinned under the player on every screen size, also while stepping through matches
- Editing a transcript (**Edit text**) keeps the layout of the detail: sentences grouped by speaker with their colours, the same player bar, speakers in the side panel. A click on a sentence opens it in place (**Save** or Ctrl+Enter, Esc cancels), the time plays from there, and the flag and speaker buttons work as on the detail. The page is translated (it was English only) and the full-text tab asks before it replaces the sentences

### Fixed

- The "file type is not supported" upload error was shown in English in the Czech interface
- An upload whose transcription could not be queued (broker unreachable) ended in a server error and left the file and an orphaned transcription behind; it now shows an error and stores nothing
- Several files sent in one request without JavaScript silently stored only the last one; the request is now refused with a message
- A pending transcription whose file was deleted no longer breaks the server queue (and the dashboard) with an error
- Transcription list never refreshed status badges: it now re-renders its rows every 3 s while any listed transcription is pending, downloading or processing, and stops once all are finished
- Detail status polling was rate limited per user (60/min), so several open tabs shared one budget and the status stopped moving once it ran out; the limit is now per user and transcription (120/min)
- `python manage.py cleanup_expired --dry-run` ran the real cleanup and deleted expired files, transcriptions and notes. It now deletes nothing: it reports per user and in total what the retention cleanup and the note cleanup would delete, writes no audit event and revokes no task (`cleanup_expired_files(dry_run=True)`, `cleanup_expired_notes(dry_run=True)`)
- Processing step messages ("Transcribing locally...", "Transcribing chunk 2/4...") were shown in English to Czech users on the dashboard and the transcription detail. The task still stores the English text; it is translated when displayed (`core/steps.py`, `Transcription.current_step_display`), and a test fails for a step message without a pattern
- Orphaned summary cleanup: restarting one worker no longer fails a summary that another worker is generating (on startup only summaries on the restarted worker's queue are failed), and the periodic cleanup of stuck summaries now runs also when no transcription is in progress
- Orphaned summary cleanup after a worker restart no longer fails a summary that the restarted worker started generating in the 15 seconds before the cleanup ran; on startup only summaries whose processing began before the worker came up are failed
- Parakeet / Canary: a chunk of a long recording for which the model returned no output was silently left out of the transcript. It is now listed as a missing range in the "Partial Transcription" warning (without a Retry button, because the single-chunk retry re-transcribes with WhisperX) and automation runs on such a transcript are marked as incomplete
- Qwen3-ASR: retrying a single failed chunk silently re-transcribed it with WhisperX. The Retry button is no longer offered for Qwen3-ASR chunks and the retry request is refused; start a new transcription of the file instead.
- WhisperX: a chunk recovered by a single-chunk retry could be dropped from the transcript when it was not the last chunk. Chunk results are now stored with their chunk index and merged in audio order.
- WhisperX single-chunk retry: the missing-range entry is removed together with publishing the recovered text (one transaction); before, it disappeared as soon as Retry was clicked, also when the task could not be queued or failed midway. The transcription keeps its status during the retry instead of switching to "processing" (which could leave it stuck there, let the orphan cleanup mark it failed or fail a running automation). The entry shows that the part is being retried and a second request for the same part is refused while that mark is active (one hour). The retry cuts exactly the range recorded as missing, also when the chunk settings changed since the transcription ran. A failed transcription that gains usable text through a retry becomes completed. Transcriptions chunked before this change store their chunk results without a chunk index; the single-chunk retry is not offered for them (transcribe the file again instead).
- A chunked run that is started again on the same transcription no longer inherits the failed parts of the earlier run.
- A chunked transcription that produced no text because some parts failed and the rest contained no speech still fails, but the error no longer claims that "all chunks failed"; it says how many parts failed.
- The Retry button for a failed part is no longer offered when the source file is gone (deleted after transcription, by the user or by retention). A failed transcription that becomes completed through a retry now starts the matching automations, like a first run that completes with a failed part.
- A single-chunk retry stores its result only together with publishing it, after checking that the request still owns the part, so a retry that was taken over by a newer request stores neither a result nor failure details.
- Czech interface: missing translations of "Manual", "Provider" and two summary error messages, and the hardcoded "x speed" on the transcription detail
- English interface: the Secure Mode labels and hints on the settings page contained Czech words; the source strings are English now
- GPU memory stayed allocated in the `celery-local` worker after every Parakeet job (about 0.5 GB per job, up to about 2.6 GB), so a following Canary job could fail with CUDA out of memory on a 12 GB card. NeMo caches a method of its local-attention layers with `lru_cache`, which keeps the layers alive after the model is deleted; the cache is now emptied when a Parakeet or Canary job ends, also after a failure (#2)
- The `celery-local` worker process is replaced after 10 jobs (`--max-tasks-per-child=10` in `docker-compose.yml`) as a safeguard against GPU memory that model libraries do not release; about 60 MiB per Parakeet job still remains outside Python's control
- Transcription detail: the **Flagged only** filter appears as soon as the first sentence is flagged, without reloading the page
- The edit page and saving the full text no longer fail for a transcription whose recording was deleted

## [0.6.0] - 2026-12-08

### Added

- Configurable transcription languages: **Site Settings → Transcription Languages** selects which of 100 languages users are offered (Czech and English by default; nothing checked = all). The upload form, the Files page, live recording, the API and the live WebSocket use the list
- Per-model language support: a model that cannot transcribe the selected language (for example Japanese with Parakeet) is refused with a message. Parakeet and Canary accept their 25 European languages, Qwen3-ASR its 30 languages; the table is in `user_manual/docs/admin/languages.en.md`
- The form preselects the user's interface language when it is one of the enabled transcription languages
- English user manual: every page of `user_manual/docs/` has an English version next to it (`<page>.en.md`), built by `mkdocs-static-i18n` into `en/` with a language switcher that keeps the current page. Czech stays the default and keeps its URLs. `/manual/` opens the manual in the user's language (profile language, then browser preference); explicit paths are served as they are. Each language has its own search index (`user_manual/hooks/split_search.py`), the 404 page is bilingual. Localized screenshots are `<name>.en.png` next to the Czech `<name>.png`
- The manual is split into a user guide (`user_manual/docs/user/`) and an administration part (`user_manual/docs/admin/`), both in Czech and English, with a landing page for each audience. The operator guides moved there from `docs/guide/` and got a Czech translation; pages have directory addresses (`/manual/user/record/`) and the old flat addresses redirect
- New administration pages: Site Settings reference (every fieldset, retention levels, demo link, diagnostics, usage report, Celery panel) and Users (local and SSO accounts, per-user secure mode and retention caps). Operations gained services and queues, scheduled jobs, audit logs, management commands and SNMP monitoring; Configuration gained SSO group restrictions and troubleshooting, an nginx TLS example and cloud cost notes
- User guide additions: cancelling a transcription, renaming, flagged-only view and highlighted export, retrying a failed part, organisation SharePoint links, the 500 MB URL download limit, the dashboard, first password, summary template management and the local/cloud summary switch
- `scripts/manual_walkthrough.py` walks through a running instance from the first sign-in, checks every step and takes the manual screenshots in both languages; `scripts/walkthrough_instance.sh` starts a throwaway local instance for it. All screenshots were retaken this way, English ones included
- AI disclosure notice for AI Act art. 50: an admin-configured line ("Shrnutí vytvořila AI" by default) under the title of TXT, PDF and DOCX exports and at the top of clipboard copies, plus machine-readable metadata — PDF Title/Subject/Keywords and an XMP packet with the IPTC digital source type `trainedAlgorithmicMedia`, DOCX subject/keywords/comments and custom properties `AIGenerated` / `DigitalSourceType`, a `NOTE` block in WebVTT. Configured separately for summaries (on by default) and transcriptions (off by default) in admin SiteSettings → "AI Disclosure"

### Changed

- WhisperX: languages without a word-alignment model are transcribed with segment-level timestamps instead of failing
- WhisperX uses the Silero voice activity detector instead of WhisperX's default pyannote one, which treated whole passages of speech as silence (about 6 % of a one-hour Czech audiobook was missing; word error rate fell from 19.3 % to 13.6 %). `WHISPERX_VAD_METHOD=pyannote` restores the old detector, which is also used automatically when Silero cannot be loaded. Silero is downloaded once through torch.hub; `docker-compose.yml` now mounts the `torch_cache` volume into `celery-local` as well, so the download survives container rebuilds
- Google Cloud STT: the language is sent as a proper locale (for example `da-DK`, `cmn-Hans-CN`) instead of a constructed one
- Qwen3-ASR receives the language name for every language it supports
- Summaries are requested in the transcript's language for every language, not only Czech and English
- Transcription-completed email: shows when the media file and the transcription will be deleted under the retention policy (or that the file was deleted after transcription) instead of the processing time
- The manual build needs `mkdocs-static-i18n==1.3.1` (added to the Dockerfile and `requirements.txt`)
- The "Why do I need this?" link on the recording page opens the manual section in the interface language

### Fixed

- Qwen3-ASR transcribed only about the first minute of every chunk (the library's default output limit of 512 tokens); the limit now follows the length of the audio, so long recordings are transcribed in full
- Recordings whose length is an exact multiple of the chunk duration (for example exactly 60 minutes) failed with Parakeet and Canary because of an empty last chunk; a chunk that would only repeat the overlap is no longer created
- WhisperX and Qwen3-ASR on long recordings: a sentence that started in the overlap between two chunks and continued past it was dropped when the chunks were merged (up to 27 words at a chunk boundary in a test recording); the complete copy is now kept
- The live recording page offered the interface languages instead of the transcription languages
- Creating a transcription from the Files page and uploading a recording did not validate the language

## [0.5.0] - 2026-12-07

First release prepared for publication as open source (MIT).

### Added

- Optional shared GPU lock (`GPU_LOCK_DIR`): before local ASR, diarization and Ollama summaries the worker writes `<dir>/gpu.lock`, evicts all Ollama models (`keep_alive: 0`) and removes the lock afterwards, so other GPU projects on the same host can pause; `GPU_LOCK_HOST_DIR` compose mount, `GPU_LOCK_UNLOAD_OLLAMA`, `GPU_LOCK_SUMMARY`, `GPU_LOCK_STALE_SECONDS`, `GPU_LOCK_UNLOAD_TIMEOUT` (see README "Sharing the GPU with other projects")
- NVIDIA Canary 1B v2 as a local model (`nvidia-canary-1b-v2`): NeMo EncDecMultiTask, 25 EU languages incl. Czech, word-level timestamps, CC-BY-4.0. Unlike Parakeet it uses the language chosen at upload (`source_lang == target_lang`, transcription only, no translation). Shares the NeMo pipeline with Parakeet (WAV conversion, chunking by `chunk_duration_minutes`, overlap de-duplication, pyannote diarization). `CANARY_MODELS_DIR` (default `models/canary`), `DOWNLOAD_CANARY_MODEL=true` for the entrypoint download (`canary-1b-v2.nemo`, 6.4 GB) or `python scripts/download_canary_models.py`; enable in Site settings → Enabled Models
- `SiteSettings.audit_retention_days` (default 730, null = keep forever) + daily `cleanup_audit_logs` task (03:30): deletes auditlog `LogEntry` and `AuditEvent` rows older than the cutoff, blanks filenames in `TranscriptionLog`/`SummaryLog` (numbers kept for reports); logs `AuditEvent.AUDIT_LOG_CLEANUP` with counts
- Summary deletion date shown on each AI summary (earlier of summary retention and transcription retention)
- Data retention visibility: transcription detail shows when the media file and the transcription will be auto-deleted (amber within 7 days), the files list shows each file's deletion date, the transcription list flags transcriptions expiring within 7 days
- Deleted media files now record why and when (`Transcription.media_deleted_reason`: manual / retention / after_transcription, `media_deleted_at`); the transcription detail says e.g. "Automatically deleted on … under the data retention policy". Older deletions keep the generic message
- `AuditEvent.RETENTION_CLEANUP`: one event per user per cleanup run with retention days, counts and ids/filenames of deleted files and transcriptions (lists capped at 500, counts exact)
- Device API: optional `?format=` on `GET /api/device/recordings/{job_id}` and `/notes/{job_id}` — `segments` (timestamped segments with speakers, `language`, `duration_s`, `diarization`), `txt` (byte-identical to the web UI TXT export), `srt`, `vtt` (speaker as `<v SPEAKER_00>`). Default / `text` response unchanged; unknown value returns `400 {"error": "unsupported format", "supported": [...]}`; records without segments return `segments: []` + `diarization: false`
- Device API: optional `notify_on_completion` and `delete_after_transcription` boolean flags in upload meta — control per-recording email notification and post-transcription audio deletion from the device; accepts real JSON booleans or strings (`"true"`/`"1"`); when omitted, falls back to the user's profile defaults. Ignored for ephemeral notes (purged wholesale)
- Device API: optional `tags` field in upload meta (list or comma-separated string, max 10) + automatic tag derived from the API key name — recordings are filterable per device in the existing tag UI
- Device API: new ephemeral `/api/device/notes` endpoint — transcribe-and-return without persistence; `meta.save:true` promotes to a permanent recording; notes are hidden from the web UI, get no tags, and are purged after `note_retention_hours` (default 24h); transcript content excluded from auditlog

### Changed

- README rewritten for the public release; detailed guides moved to `docs/guide/` (installation, configuration, hardware, privacy and data flow, operations)
- New project files: `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `ROADMAP.md`, `THIRD_PARTY_NOTICES.md`, issue and pull request templates, CI workflow
- `docker-compose.cpu.yml`: override that removes the NVIDIA GPU reservation for hosts without one (experimental)
- `requirements-ci.txt`: light environment for running the test suite without the machine-learning stack

### Fixed

- The per-user interface language was never applied or saved (wrong related name)
- Deleting the media of another user's transcription returned a redirect instead of 404 (no data was affected)
- Unknown summarization providers are rejected with HTTP 400
- Test suite: removed an empty `core/tests.py` that broke test discovery, ML-only tests are skipped when PyTorch is not installed, two stale tests updated
- NVIDIA Parakeet TDT 0.6B is now usable in the Docker image (it was listed since 0.3 but every transcription failed with "NeMo not found"): NeMo transitive dependencies added to `requirements.txt` (image installs with `pip --no-deps`), `nemo_toolkit` bumped to 3.0.0 (drops the `protobuf~=5.29`/`fsspec==2024.12` pins that clashed with Google Cloud STT), `lightning`/`pytorch-lightning` pinned to 2.4.0 (NeMo's `nv_one_logger` `@override` check rejects the 2.5+ `Trainer.save_checkpoint` signature; pyannote only needs >=2.0.1). Local model is loaded with `ASRModel.restore_from(<.nemo>)` instead of `from_pretrained` (which only accepts HF repo ids), and input audio is converted to 16 kHz mono WAV before inference because NeMo's loader needs torchaudio FFmpeg bindings the image lacks. Long files are split into chunks (same `chunk_duration_minutes`/`chunk_overlap_seconds` as WhisperX, words de-duplicated in the overlap) and anything over 5 min runs with local attention, with a one-shot local-attention retry on CUDA OOM — a 12 GB GPU could not run even a 10 min pass with full attention (verified: 32 min Czech recording in 12 s + diarization, peak 10 GB VRAM). Model download fetches only the `.nemo` checkpoint (2.5 GB instead of 5.4 GB)
- Admin: `default_retention_summaries_days` relabelled to "Summary retention days" with clearer help text (it is a global rule, not a per-user default)
- GDPR: summary text (`AIToolResult.result`) and live transcript (`LiveSession.streaming_segments`) were stored in full in django-auditlog and outlived retention — now excluded from auditing; migration `0054` strips them from existing log entries (irreversible)
- GDPR: `LiveSession` rows (holding live transcript text) were never deleted — now CASCADE with their transcription; orphaned sessions purged after 2 days
- Data retention: users could save a retention above the admin maximum (it was only silently capped at cleanup time). The settings form now rejects values above the cap (lower of org-wide and per-user max), sets `max` on the input, shows the inherited default as placeholder and the currently applied value + max under each field; the misleading "No limit set" no longer appears when only a default is configured
- Retention cleanup never deleted transcriptions whose media file was already removed (filtered by `media_file__owner`, NULL after file retention) — now matched by `owner`; media metadata is snapshotted onto transcriptions before expired files are deleted
- Device API: idempotent re-upload of an already-finished job (`POST /api/device/recordings` or `/notes` with the same `device_id`+`recording_id`) returned `status:"done"` **without** the `transcript` field, so a device that re-uploaded a short clip after it had finished stored an empty file and stopped polling. Status responses now share one payload builder, enforcing the invariant: `status=="done"` always carries the final `transcript` in the same response (empty only for a genuinely silent recording)
- Migration 0037: `core_tag` table was never created on fresh databases (SeparateDatabaseAndState with empty database_operations) — unwrapped to real operations; existing databases unaffected
- MkDocs user manual search was broken by the site-wide CSP (Material's nonce-less inline scripts) — manual view now allows inline scripts via `@csp_replace`
- API Keys section on the settings page rendered outside the settings card
- Client IP attribution now uses the rightmost `X-Forwarded-For` entry (spoof-resistant behind appending proxies like Nginx Proxy Manager)

### Security

- Live transcription WebSocket now enforces secure mode and the live model allowlist on the server before any audio is accepted; previously a client could request a cloud engine regardless of secure mode. The default strategy when the client sends none is local
- Upload validates the selected model against the administrator's enabled models for the chosen strategy (previously only hidden in the interface)
- Upload by URL refuses destinations that resolve to private or internal addresses, validated on every redirect (SSRF). `URL_DOWNLOAD_ALLOW_PRIVATE=True` restores the old behavior for hosts on your own network. SharePoint / OneDrive links are recognized by host name instead of a substring match
- Admin Celery monitor escapes file names and task details (stored XSS reachable by any user through a file name)
- No open redirect through `next` after sign-in or through the Microsoft OAuth return URL
- The **SSO enabled** switch is now enforced by the OIDC backend, not only by hiding the button
- Rate limits use the trusted client address behind a reverse proxy instead of the proxy's address (one shared bucket for all users)
- The bundled nginx profile no longer serves `/media/` from disk; uploaded files are only available through the authenticated application views
- `DEBUG` now defaults to `False`, and the application refuses to start with a missing or placeholder `SECRET_KEY` unless `DEBUG=True`. **Upgrade note:** development setups that relied on the old default must set `DEBUG=True`
- The Docker entrypoint does not create the admin account while `DJANGO_SUPERUSER_PASSWORD` is still the `change-me` placeholder
- `/.well-known/security.txt` is published only when `SECURITY_CONTACT` is set (it previously contained a hard-coded contact)
- Patched releases of web-facing dependencies: Django 5.2.20, Daphne 4.2.3, Twisted 26.10.0, autobahn 26.7.1, cryptography 46.0.7, urllib3 2.8.0, requests 2.33.1, aiohttp 3.14.5, Pillow 12.3.0, sqlparse 0.6.1 and others
- Private environment backup files removed from the repository; `.gitignore` and `.dockerignore` now exclude every `.env*` file except `.env.example`

## [0.4.0] - 2026-08-05

### Added

- Device API for hardware recorders (`/api/device/ping`, `/api/device/recordings`, `/api/device/recordings/{job_id}`) with Bearer API-key auth
- Self-service API key management in user settings + Django admin
- Idempotent uploads via `device_id`+`recording_id` meta fields

### Security

- nginx now overwrites `X-Forwarded-For` (anti-spoofing for API rate limits and audit)

## [0.3.0] - 2026-04-10

### Added

- Demo magic link: time-limited signed URLs for auto-login as a demo user. Admin generates links in SiteSettings (Demo Access fieldset with link generator UI). Nonce-based so only one link is active at a time; revoke button invalidates it. Rate limited (5/min), `DEMO_LOGIN` / `DEMO_LOGIN_FAILED` audit events
- Async URL downloads: URL submissions now download in the background via Celery `download_url_task` instead of blocking the upload request. New `DOWNLOADING` status with per-file HTMX polling (`file_row_partial` endpoint), dashboard processing panel integration, and cancellable in-progress downloads
- Upload & URL download progress indicators: client-side upload progress bar (indeterminate animation on submit, upgrading to determinate percentage via `htmx:xhr:progress`); server-side URL downloads stream to a temp file and report live byte progress via shared `download_progress.html` partial on the files list and transcription detail pages
- Export branding uses the incoming request host instead of the static `SITE_URL` (correct domain in multi-host / reverse-proxy setups)

### Fixed

- Upload forms: added native `enctype="multipart/form-data"` so HTMX sends XHR as multipart — previously `request.FILES` was empty and validation failed with "provide file or URL"
- SharePoint download: retry logic for transient `BrokenPipe` errors
- Audio extraction: resolved 405 error by including the i18n prefix in the form action
- Long filenames: truncate in `upload_to` to prevent `SuspiciousFileOperation`; `FileField` `max_length` increased to 500
- Exports behind a reverse proxy: enabled `USE_X_FORWARDED_HOST` for the correct domain

### Security

- Enabled Content Security Policy header with SRI hashes for external scripts, `security.txt`, and `autocomplete` attributes on auth forms
- Always set the `Secure` flag on cookies in production
- Added `Permissions-Policy` header via middleware — disables unused browser features, allows microphone for live recording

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

[Unreleased]: https://github.com/michaelkalus/InkScriptio/compare/v0.8.1...HEAD
[0.8.1]: https://github.com/michaelkalus/InkScriptio/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/michaelkalus/InkScriptio/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/michaelkalus/InkScriptio/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/michaelkalus/InkScriptio/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/michaelkalus/InkScriptio/compare/v0.4.0...v0.5.0
[0.1.0]: https://github.com/michaelkalus/InkScriptio/releases/tag/v0.1.0

# API access

InkScriptio has an HTTP API (version 1, base path `/api/v1/`) for external devices and applications. It does two jobs:

- **Upload and poll** — a hardware voice recorder or an internal tool uploads audio and collects the finished transcription.
- **Read and search** — an application or an AI assistant (for example Claude through an MCP connector) lists your transcriptions, searches them on the server and reads their content page by page, without you copying text by hand. A machine-readable description of the whole API is served at `GET /api/v1/openapi.json`.

AI assistants can also be connected through the MCP standard, without programming: see [AI assistants (MCP)](mcp.md).

Access is authenticated with **API keys**.

## Before you start

- **The administrator must switch the API on** (Site Settings, section *API*). While it is off, every call returns `403 {"error": "api disabled"}` and the API keys page says so. See [Site Settings](../admin/site-settings.md).
- Every key has **permissions (scopes)**: `read` (list, search and read transcriptions) and `upload` (upload recordings and poll the jobs of that key), or `automation` alone (read only the transcriptions a webhook signal announced, see [Key for automations](#automation-key)). Choose them when you create the key; permissions cannot be changed in Settings afterwards, create a new key instead.
- **Secure mode for summaries** blocks reading: the text would otherwise reach an external AI assistant. An account in that mode cannot create a `read` or `automation` key, and an existing `read` or `automation` key gets `403 {"error": "secure mode"}` on every read endpoint. Uploading and polling your own jobs keep working.
- **Reading needs a recent web sign-in.** A `read` or `automation` key works only while you have signed in to the web application within the last 30 days (the administrator sets the limit). Otherwise read endpoints answer `403 {"error": "sign in again"}`; signing in to the web unlocks them again. Whoever loses SSO access thus also loses API read access. Uploads and jobs are not affected.

## API keys

An API key is a long secret string starting with `ink_` that stands in for your user account when communicating over the API. Everything an upload with the key creates appears in your account as an ordinary recording and transcription.

### Creating a key

1. Open **Settings → API keys** (the circle with your initials in the top bar → **Settings**, *Developers* group in the side menu).
2. Enter a name for the key (e.g. "AI Noter" or "Claude"), tick the permissions and click **Create key**. The permission **Read transcriptions announced by a webhook** is offered only when the administrator allows users to create such keys (and not in secure mode for summaries); otherwise the administrator creates the key for you.
3. The full key is shown with a yellow warning — **copy it straight away**. For security reasons the key is displayed only once; the application stores only its hash and the first 12 characters for identification.

!!! warning "The key is shown only once"
    If you lose the key, it cannot be displayed again. Simply revoke it and create a new one.

### Managing keys

The table in Settings shows the name, prefix, permissions, creation date and **when it was last used** for each key.

- **Revoke** — invalidates the key immediately and irreversibly. Applications using it lose access.
- The table also lists keys the administrator created in your name, and you can revoke them the same way.
- The number of keys is not limited — it is a good idea to have a separate key for each device or application so they can be revoked independently.

## Conventions

All requests need the header `Authorization: Bearer <your key>`. Paths are written **without a trailing slash**. Responses are always JSON in English, errors too, in the form `{"error": "<code>"}` with optional extra fields.

The examples assume `KEY=ink_...` and `BASE=https://your-server`.

| status | `error` | meaning |
|---|---|---|
| 400 | `bad request` (+ `detail`) | invalid parameter |
| 400 | `unsupported format` / `format disabled` (+ `supported`) | unknown format, or switched off by the administrator |
| 401 | `missing or invalid authorization header`, `invalid api key` | no or wrong key |
| 403 | `api disabled` | the administrator has the API switched off |
| 403 | `insufficient scope` (+ `required`) | the key lacks the permission |
| 403 | `automation disabled` | an `automation` key while the administrator has automations or webhooks switched off |
| 403 | `secure mode` | reading refused because of secure mode |
| 403 | `sign in again` | reading refused, the last web sign-in is older than the administrator's limit (30 days by default) |
| 404 | `not found` | unknown, malformed or inaccessible id (all look the same); on the read endpoints also an ephemeral note (`/jobs` returns your own notes) |
| 400 | `transcription method not allowed` (+ `detail`) / `no transcription method available` | see [transcription method](#transcription-method) |
| 405 | `method not allowed` | wrong HTTP method; the `Allow` header names the right one |
| 409 | `not ready` (+ `status`) / `revision changed` (+ `revision`) | see [content](#transcription-content) |
| 409 | `duplicate` (+ `job_id`) | see [uploading](#uploading-a-recording) |
| 413 | `file too large` | over the upload limit |
| 429 | `rate limited` | limit exceeded; the `Retry-After` header says how many seconds to wait |
| 503 | `queue unavailable` | the recording could not be queued and nothing was kept; repeat it with the same `device_id` + `recording_id` after `Retry-After` seconds |

When the administrator has the AI disclosure switched on (AI Act art. 50), the detail, every content format, search results and the job payload carry an `ai_disclosure` object, e.g. `{"transcript": "Přepis vytvořila AI", "summary": "Shrnutí vytvořila AI"}`. With the notice off the field is absent. Keep it when you store the output.

## Who am I

```bash
curl -H "Authorization: Bearer $KEY" $BASE/api/v1/me
```

Any scope. Returns the user (`username`, `name`; no e-mail address), the key (`name`, `prefix`, `scopes`), `sharing_enabled`, `read_blocked_by_secure_mode` and `read_blocked_by_sign_in_age` (`true` = reads wait for a web sign-in; both apply to `read` and `automation` keys). It replaces the former connection check.

## What the read API sees

- Your own transcriptions, and transcriptions **shared with you when the share allows export**. Shares without export are not visible.
- The summary of a shared transcription appears only when the share includes summaries; the template name is hidden for shared items. Tags are your own, so shared items have none.
- Ephemeral notes (see below) and deleted transcriptions are never visible.

## Key for automations (`automation`) { #automation-key }

A scenario in Make, Power Automate or a similar service that receives a [webhook signal](automations.md#picking-up-the-data) needs a key to fetch the announced transcription. The `automation` key is made for that and is much narrower than a `read` key:

- It reads only `GET /api/v1/transcriptions/<id>` (detail) and `GET /api/v1/transcriptions/<id>/content`, and only **your own** transcriptions that a webhook signal of one of your automations announced, for **7 days** after the signal (`readable_until` in the signal). A new signal for the same transcription opens a new window.
- `404 not found`: the transcription was not announced to you, its window is over, it belongs to somebody else (shared transcriptions included), it is an ephemeral note or it was deleted. All of these look the same as an id that does not exist.
- `403 insufficient scope`: the list and the search (`required: read`), uploads and jobs (`required: upload`). The key holds no other permission; a key combining `automation` with another permission cannot be created.
- `403 automation disabled`: the administrator has automations switched off, the webhook channel unticked or no allowed host listed. It is returned on the detail and the content; `GET /api/v1/me` and `GET /api/v1/openapi.json` keep answering `200` (`me` has no field for this state). `403 secure mode`, `403 sign in again` and `403 api disabled` apply as for a `read` key.
- The detail and the content show the transcription as it is when the scenario asks (current title, tags, speakers, latest summary, current revision), not a copy from the time of the signal.
- The paths in the signal are relative (`/api/v1/transcriptions/<id>`). Join them to the address of your server that you typed into the scenario yourself; the signal never carries the server's address.
- Through [MCP](mcp.md) the key can only call `whoami`, like a key without the `read` permission.
- **Who creates it:** the administrator, in your name (the key then appears in your list and you can revoke it), or you yourself in **Settings → API keys** when the administrator allows it. Switching that permission off later does not disable keys that already exist.

## Listing transcriptions

```bash
curl -H "Authorization: Bearer $KEY" \
  "$BASE/api/v1/transcriptions?scope=own&status=done&tag=meeting&from=2026-12-01&page_size=20"
```

Scope `read`. Query parameters:

| parameter | default | meaning |
|---|---|---|
| `scope` | `all` | `all`, `own` or `shared` |
| `tag` | — | exact name of one of your tags (own transcriptions only) |
| `status` | — | `queued`, `processing`, `done` or `error` |
| `from`, `to` | — | creation date range, `YYYY-MM-DD`, both inclusive |
| `page` | 1 | 1 to 10000 |
| `page_size` | 20 | 1 to 100 |
| `sort` | `-created_at` | `-created_at` or `created_at` |

```json
{
  "items": [{
    "id": "0b6f…", "title": "Board meeting", "status": "done",
    "created_at": "2026-12-10T09:12:00+01:00", "completed_at": "2026-12-10T09:14:31+01:00",
    "duration_s": 2903.0, "language": "cs", "access": "owner", "owner": null,
    "tags": ["meeting"], "speakers": ["SPEAKER_00", "SPEAKER_01"],
    "has_summary": true, "segments": 412, "characters": 38120, "revision": 3
  }],
  "page": 1, "page_size": 20, "total": 57, "next_page": 2
}
```

`next_page` is `null` on the last page. `access` is `owner` or `shared` (then `owner` holds the owner's name). `revision` grows with every edit.

## Transcription detail

```bash
curl -H "Authorization: Bearer $KEY" $BASE/api/v1/transcriptions/<id>
```

Scope `read`, or `automation` for an announced transcription. The same fields as in the list plus `summary` (`{"text", "created_at", "template"}` or `null`), `ai_disclosure` and, for a failed job, `error` (`failed` or `cancelled`).

## Transcription content

```bash
curl -H "Authorization: Bearer $KEY" "$BASE/api/v1/transcriptions/<id>/content?format=segments&offset=0&limit=200"
```

Scope `read`, or `automation` for an announced transcription. Works only for a finished transcription (`409 {"error": "not ready", "status": "processing"}` otherwise).

| `format` | what you get | paging |
|---|---|---|
| `segments` (default) | `segments` (`index`, `start`, `end`, `speaker`, `text`), `offset`, `limit`, `total`, `next_offset`, `revision` | `offset` = segment index; `limit` 1 to 1000, default 200; a page also ends at about 60 000 characters |
| `text` | `text`, `offset`, `limit`, `total`, `next_offset`, `revision` | `offset` = character offset; `limit` up to and by default 60 000 characters |
| `txt`, `srt`, `vtt` | `transcript` (one string), `format`, `revision` | whole document, no paging |

Follow `next_offset` until it is `null`. Pass the `revision` you got earlier as `?revision=N`: if somebody edited the transcription meanwhile, the call returns `409 {"error": "revision changed", "revision": M}` and you should start again, so you never stitch pages of two different versions.

`txt` is byte-identical to the TXT export of the web interface (with its header and footer). The formats offered depend on the share and on the administrator's export switches; a refused one returns `400` with `supported`. `end` and `speaker` of a segment may be `null` and are never inferred from neighbouring segments.

## Search

```bash
curl -X POST -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"q": "představenstvo", "scope": "own", "limit": 10}' $BASE/api/v1/search
```

Scope `read`, **POST with a JSON body**: `q` (2 to 200 characters, required), `limit` (1 to 50, default 10), `page`, and the filters `scope`, `tag`, `from`, `to` as in the list. `status` is ignored. Results are sorted by the number of hits, then newest first.

```json
{
  "items": [{
    "id": "0b6f…", "title": "Board meeting", "…": "as in the list",
    "match_count": 5,
    "matches": [
      {"field": "segment", "segment_index": 41, "start": 812.4, "end": 820.0,
       "speaker": "SPEAKER_01", "snippet": "…the board decided on…"}
    ]
  }],
  "page": 1, "limit": 10, "total": 3, "next_page": null, "truncated": false
}
```

- `matches` holds up to 3 hits, `match_count` the total. `field` is `segment`, `speaker`, `title` (also the file name), `summary`, or `text` (only when nothing else matched but the full text did, for example a phrase spanning two segments).
- Matching is **case-insensitive but accent-sensitive**: `predstavenstvo` does not find `představenstvo`. A client should try both spellings.
- At most the **newest 500** candidate transcriptions are scanned per search. When more match, `truncated` is `true` and `total` and the pages cover only those 500; narrow the query or add `from`, `to`, `tag` or `scope`.
- The query itself is never written to the audit log (only its length).

## Uploading a recording

From Claude Desktop you can upload a file without programming through the [Claude Desktop extension](mcp.md#claude-desktop), which uses this endpoint.

```bash
curl -X POST -H "Authorization: Bearer $KEY" \
  -F 'meta={"device_id":"noter-01","recording_id":"rec_0042","language":"cs","tags":["meeting"]};type=application/json' \
  -F "audio=@recording.wav;type=audio/wav" $BASE/api/v1/recordings
```

Scope `upload`, `multipart/form-data` with the parts `meta` (JSON, all fields optional) and `audio`.

- `device_id` + `recording_id` — when both are set, **duplicate protection** applies: sending the same recording again (e.g. after a connection drop) creates no second transcription but returns the original job (`200` instead of `201`) with the same payload as [polling](#polling-a-job). When the job was created by another key, in the web interface or before the upgrade to API v1, the answer is `409 {"error": "duplicate", "job_id": "<id>"}` without any content.
- `title`, `language` (an enabled transcription language; the default language if missing or invalid), `tags` (array or comma-separated text, max 10), `notify_on_completion`, `delete_after_transcription`. Invalid metadata does not fail the upload, with the exception of `model` and `strategy` (see [Transcription method](#transcription-method)).
- **Auto-tag:** every recording also gets a tag from the **name of the key** (key "AI Noter" → tag `ai noter`).
- **`"ephemeral": true`** (a JSON boolean) makes the upload a short-lived note: it is invisible in the application and in the read API, gets no tags, its audio is deleted as soon as the transcription ends and the whole record is purged after `note_retention_hours` (default 24 h). The text stays available through the job endpoint for that time. Duplicate protection of notes is separate from recordings.

Response: `201 {"job_id": "<id>", "status": "queued", "model": "turbo", "strategy": "local"}`; `model` and `strategy` (`local` or `cloud`) say which method the job will use. The file limit is 200 MB by default (about 1.5 h of WAV 16 kHz mono).

### Transcription method { #transcription-method }

Two more optional fields in `meta` choose the method:

- `model` — the key of a transcription model: local `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo`, `whisperx-large-v3`, `qwen3-asr-1.7b`, `nvidia-parakeet`, `nvidia-canary-1b-v2`, `parakeet-ultra`, `phonon-2.5`; cloud `openai-whisper`, `google-stt`, `elevenlabs-stt`, `deepgram-nova3` (descriptions on the [Models](models.md) page). Which of them you may use is decided by the administrator.
- `strategy` — only `local` or `cloud`; any other value (also `local_secure` or `cloud_fast` from the web form) is refused with `detail` `unknown_strategy`. With a strategy alone, your default model is used only when it belongs to that strategy, the organization allows it, it is installed and it can transcribe the language; otherwise another allowed model of that strategy that can transcribe the language.

**The organization's settings always win.** A chosen model or strategy is never quietly swapped: when the administrator does not allow it, when it is a cloud model and secure mode is on for you, when the model is not installed or cannot transcribe the language, the upload is refused with `400 {"error": "transcription method not allowed", "detail": "<reason>"}` and nothing is stored. `detail` is one of `unknown_strategy`, `unknown_model`, `secure_mode`, `model_not_allowed`, `model_missing`, `language_unsupported`, `none_available`. A value that is not a string (number, array, `null`…) is ignored as if it were missing.

Without both fields the default model and strategy from your preferences are used (secure mode is respected). When your default method cannot be used (the organization does not allow it, it is cloud and secure mode is on for you, or the model is not installed), an allowed local model that can transcribe the language takes its place. When there is no such model, the answer is `400 {"error": "no transcription method available"}`. When your default method can be used but its model cannot transcribe the language, the answer is `400 {"error": "The default model does not support the language \"<code>\""}`.

A retry with the same `device_id` + `recording_id` returns the existing job and ignores `model` and `strategy`, even when the job's method would be refused today.

!!! note "Device firmware"
    Nothing to change: a request without the new fields works as before unless your default method can no longer be used. The `201` response only has two more keys.

## Polling a job

```bash
curl -H "Authorization: Bearer $KEY" "$BASE/api/v1/jobs/<job_id>?format=segments"
```

Scope `upload`. **Only jobs created by the same key** are visible; any other id returns `404`. `status` is `queued`, `processing`, `done` (with `transcript` and, if one exists, `summary`) or `error` (with `error`). `?fields=status` returns only `{"job_id", "status"[, "error"]}`.

`format` (for `done` jobs): `text` (default), `segments` (adds `language`, `duration_s`, `diarization` and the `segments` array), `txt`, `srt`, `vtt`. An unknown value returns `400 unsupported format`; with the administrator's *metadata formats only* switch, `txt` and `srt` return `400 format disabled`. To read finished transcriptions of your account in general, use a `read` key and the endpoints above.

## Limits

| what | limit (per user) |
|---|---|
| Upload | 20 per hour |
| Job polling, list, detail, content | 120 per minute each |
| Search | 30 per minute |
| `me`, `openapi.json` | 30 per minute |
| Requests with an invalid key | 30 per minute per IP address |

An exceeded limit returns `429` with `Retry-After`.

## Migrating from the Device API

The old `/api/device/*` routes were removed. Upgrade the server and the device firmware together. Jobs uploaded before the upgrade are not reachable through `/api/v1/jobs` (read them in the web interface); sending them again returns `409 duplicate`.

| before | now |
|---|---|
| `GET /api/device/ping` | `GET /api/v1/me` (different body) |
| `POST /api/device/recordings` | `POST /api/v1/recordings` |
| `GET /api/device/recordings/<id>` and `/api/device/notes/<id>` | `GET /api/v1/jobs/<id>` |
| `POST /api/device/notes` | `POST /api/v1/recordings` with `meta.ephemeral: true` (`meta.save` is gone) |

Existing keys keep working with the `upload` permission, and the API is switched on automatically when an active key exists. New: jobs are visible only to the key that created them, the `api disabled` and `insufficient scope` errors, and `Retry-After` on `429`.

## Security

- Keys are stored in the database only as a hash (SHA-256) — a database leak does not mean a leak of keys.
- Uploads over the API follow the same rules as ordinary recordings: secure mode, retention, audit.
- Creating and revoking a key, every upload, every read of a transcription and every search are recorded in the audit log, with identifiers only — never text or the search query.

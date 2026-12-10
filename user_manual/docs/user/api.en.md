# API access

InkScriptio offers a simple HTTP API through which external devices and applications — a hardware voice recorder or an internal company tool, for example — can upload audio and download finished transcriptions. Access to the API is authenticated with **API keys**.

## API keys

An API key is a long secret string starting with `ink_` that stands in for your user account when communicating over the API. Everything a device uploads with the key appears in your account as an ordinary recording and transcription.

### Creating a key

1. Open **Settings → API keys** (the circle with your initials in the top bar → **Settings**, *Developers* group in the side menu).
2. Enter a name for the key (e.g. "AI Noter" or "internal application") and click **Create key**.
3. The full key is shown with a yellow warning — **copy it straight away**. For security reasons the key is displayed only once; the application stores only its hash and the first 12 characters for identification.

!!! warning "The key is shown only once"
    If you lose the key, it cannot be displayed again. Simply revoke it and create a new one.

### Managing keys

The table in Settings shows the name, prefix, creation date and **when it was last used** for each key — so you can easily tell which keys are active and which you can safely remove.

- **Revoke** — invalidates the key immediately. Devices using it lose access. Revocation cannot be undone (create a new key instead).
- The number of keys is not limited — it is a good idea to have a separate key for each device or application so they can be revoked independently.

## Endpoints

All requests require the header `Authorization: Bearer <your key>`. Responses are always JSON (errors too, in the form `{"error": "..."}`), in English. Paths are written **without a trailing slash**.

### Connection check

```
GET /api/device/ping
```

Returns `200 {"status": "ok"}` if the key is valid. Anything else means an invalid key or a connection problem.

### Uploading a recording

```
POST /api/device/recordings
Content-Type: multipart/form-data
```

| part | type | content |
|---|---|---|
| `meta` | `application/json` | metadata (see below), all fields optional |
| `audio` | `audio/wav` | the audio file |

```json
{
  "device_id": "noter-01",
  "recording_id": "rec_0042",
  "title": "optional title",
  "language": "cs",
  "tags": ["meeting", "project-x"]
}
```

- `language` — `cs` or `en`; Czech is used if omitted.
- `tags` — optional transcription tags (an array of strings or comma-separated text, max 10);
  they behave exactly like tags from the web interface and you can filter by them straight away.
- **Auto-tag:** every recording uploaded over the API also automatically gets a tag based on the
  **name of the API key used** (key "AI Noter" → tag `ai noter`). When each
  device has its own key, you get filtering by device for free — without
  configuring anything on the device.
- `device_id` + `recording_id` — if both fields are filled in, **duplicate protection** applies: sending the same recording again (e.g. after a connection drop) does not create a second transcription but returns the `job_id` of the original one.
- Invalid or missing metadata does not make the upload fail — default values are used.

Response: `201 {"job_id": "<id>", "status": "queued"}`. The transcription runs with the default model and strategy from your preferences in Settings (secure mode is respected — it enforces local processing).

### Transcription status

```
GET /api/device/recordings/{job_id}
```

The response contains a `status` field with one of these values:

| status | meaning |
|---|---|
| `queued` | waiting in the queue |
| `processing` | being transcribed |
| `done` | finished — the response contains `transcript` with the full text (and `summary`, if a summary exists) |
| `error` | failed — the response contains `error` with the reason |

#### Output format (`format`)

The optional `format` query string parameter determines the form in which the finished transcription is returned. It applies only when `status: done`; for other states the response does not change. Without the parameter the response is **the same as before** (plain text).

```
GET /api/device/recordings/{job_id}?format=segments
```

| `format` | response content when `status: done` |
|---|---|
| *(missing)* / `text` | unchanged — `transcript` as plain text |
| `segments` | `transcript` (plain text) + `language`, `duration_s`, `diarization` and a `segments` array with times and speakers |
| `txt` | `transcript` as a string **byte-identical to the TXT export from the web interface** |
| `srt` | `transcript` as SRT subtitles; the speaker as a prefix `SPEAKER_00: text` |
| `vtt` | `transcript` as WebVTT subtitles; the speaker as `<v SPEAKER_00>` |

The `summary` field (if a summary exists) is included in the response for all formats.

When the administrator has the AI disclosure switched on (AI Act art. 50), a `status: done` response in every format also has an `ai_disclosure` field with the notice for the transcript and/or the summary, e.g. `"ai_disclosure": {"transcript": "Přepis vytvořila AI", "summary": "Shrnutí vytvořila AI"}`. With the notice off the field is absent. Keep it when you store the output in a file (e.g. as file metadata).

**`format=segments`:**

```json
{
  "status": "done",
  "transcript": "The end. Hello, can you hear me?",
  "language": "en",
  "duration_s": 2903.0,
  "diarization": true,
  "segments": [
    {"start": 22.0, "end": 24.1, "speaker": "SPEAKER_00", "text": "The end."},
    {"start": 52.0, "end": 55.3, "speaker": null, "text": "Hello, can you hear me?"}
  ]
}
```

- `start` / `end` — seconds (float) from the start of the recording. `end` may be `null` if the model does not return it.
- `speaker` — the same identifier as in the TXT export (`SPEAKER_00`, `SPEAKER_01`…, or a name if you renamed the speaker in the web interface). `null` if no speaker was recognised for the segment — the value is **not inferred** from the previous segment.
- Segments are in chronological order; several segments may share the same `start`.
- `diarization` — `true` if at least one segment has a speaker. A record that has only plain text (e.g. older transcriptions) returns `segments: []` and `diarization: false` — not an error.
- `duration_s` — the length of the recording in seconds, or `null` if it is not known.

**`format=txt`** returns exactly what you download with the *Export → TXT* button on the transcription detail: a header (title, duration, and the list of renamed speakers if any), a separator and then the segments in the form

```
[00:00:22] SPEAKER_00:
The end.

[00:00:52]
Hello, can you hear me?
```

Each segment starts with a `[HH:MM:SS]` line (optionally with ` <speaker>:`), followed by the text and an empty line. If the server has a public address configured, the text ends with the footer `Generated by InkScriptio • <address>`, separated by an empty line. The API keeps the header and footer so that the output stays identical to the web export; skip them when processing by machine (take only the lines starting with a timestamp and the text after them).

**An unknown value** returns `400`:

```json
{"error": "unsupported format", "supported": ["text", "segments", "txt", "srt", "vtt"]}
```

When the administrator turns on **metadata formats only**, `format=txt` and `format=srt` (formats without room for metadata) return `400`:

```json
{"error": "format disabled", "supported": ["text", "segments", "vtt"]}
```

The `format` parameter works the same way for `GET /api/device/notes/{job_id}`. It has no effect on rate limits.

### Quick note (ephemeral)

```
POST /api/device/notes
Content-Type: multipart/form-data
```

The same request format as `/api/device/recordings` (`meta` + `audio` parts), with one extra field in `meta`:

```json
{
  "device_id": "noter-01",
  "recording_id": "note_0007",
  "save": false
}
```

- `save` — `true`/`false`, default `false`.

**Default behaviour (`save` missing or `false`) — the note is ephemeral:**

- The note is **not shown** on `/transcriptions/` or `/files/` — it is completely invisible in the application, even to the owner of the key.
- It gets no tags (neither meta `tags` nor the automatic tag based on the API key name).
- As soon as the transcription is finished (or fails), the audio file is deleted immediately — only the transcription text remains.
- The transcription text itself is available via `GET /api/device/notes/{job_id}` for **`note_retention_hours`** (default **24 hours**, configurable by the administrator in `SiteSettings`). After that the whole record is permanently removed and the `job_id` no longer returns anything (`404`).

**`meta.save: true` — the note becomes an ordinary recording:**

- It behaves identically to `/api/device/recordings` — a permanent transcription, visible in `/transcriptions/`, with tags (meta `tags` + the automatic tag based on the key), with no automatic deletion.

**Duplicate protection is separate from `/recordings`:** the same `device_id` + `recording_id` pair sent to `/notes` and to `/recordings` creates two independent transcriptions — the idempotency scope is separate for each endpoint.

Response: `201 {"job_id": "<id>", "status": "queued"}` — the same as for `/recordings`.

### Note status

```
GET /api/device/notes/{job_id}
```

Exactly the same contract as `GET /api/device/recordings/{job_id}` (`queued` / `processing` / `done` with `transcript` / `error`), including the [`format`](#output-format-format) parameter. For ephemeral notes the endpoint stops returning `200` once `note_retention_hours` have passed — the record no longer exists.

## Limits

| what | limit |
|---|---|
| File size | 200 MB (≈ 1.5 h of WAV 16 kHz mono) |
| Uploads | 20 files per hour |
| Status requests | 120 per minute |
| Connection check | 30 per minute |

When a limit is exceeded, the API returns `429 {"error": "rate limited"}` — wait and try again.

## Security

- Keys are stored in the database only as a hash (SHA-256) — a database leak does not mean a leak of keys.
- Recordings uploaded over the API are subject to the same rules as ordinary recordings: secure mode, retention, audit.
- Creating a key, revoking it and every upload over the API are recorded in the audit log.

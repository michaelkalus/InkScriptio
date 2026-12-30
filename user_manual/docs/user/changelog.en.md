# Version history

## 0.8.1 — December 2026

### Added

- **Windows 11** — the installation with Docker Desktop and an NVIDIA GPU is tested and described in the [administrator guide](../admin/installation.md#windows)

### Changed

- **Live recording offers Whisper Large v3 only once.** Two entries used the same model live. The menu lists only models that can start right away. See [Live recording](record.md)

### Fixed

- Version 0.8.0 could not be newly installed, the build ended with an error
- Live transcription with WhisperX answered *Model is not enabled for live transcription* although the administrator had enabled it
- Speakers were not filled in after a live transcription
- Flags added during a live transcription were not saved. They now mark the sentence spoken at that moment

## 0.8.0 — December 2026

### Added

- **Sharing transcriptions inside the organization** — share a completed transcription with a colleague as a **Viewer** (read and play) or an **Editor** (also correct the text), with or without summaries and the recording. A share can have an end date and allow export, the **Manager** role may share further, and a transcription can also be shared with a directory group or through a link for the whole organization. The list of transcriptions shows what you share right now and with whom. Sharing and each of its parts are turned on by the administrator. See [Sharing transcriptions](sharing.md)
- **Edit history** — every saved change of a sentence, a speaker or the title is recorded with its author, time and the wording before and after. A change is undone with **Restore the earlier wording**. See [Transcriptions](transcriptions.md)
- **SRT and VTT subtitle export** in the web interface. The administrator decides which formats are offered. See [Export](export.md)
- **Webhooks in automations** — the **Call webhook** step sends a signed, content-free signal after a transcription completes, for example to Make, Zapier or Power Automate. The scenario then picks the transcription up through the API with a key of the `automation` permission, which reads only what a webhook announced. See [Automations](automations.md#webhook-endpoints)
- **Email notification without content** — the automation step **Send notification by email** sends only a link to the transcription, not the summary text
- **Parakeet Ultra 0.6B** — a new local model, a post-trained variant of Parakeet with the same speed and, in our Czech measurements, higher accuracy. See [Models](models.md)
- **Single sign-on with any OpenID Connect provider** (Entra ID, Google Workspace, Keycloak, AD FS and others). Set up by the administrator, see [Single sign-on (SSO)](../admin/sso.md)
- **Measuring model accuracy** — the manual contains a repeatable measurement of Czech transcription on an audiobook, a meeting and speeches from the Chamber of Deputies, with the steps to measure your own model. See [Measuring model accuracy](../admin/benchmark.md)
- **Private remote access over Tailscale** — an optional part of the installation for administrators. See [Tailscale](../admin/tailscale.md)
- **API: choose the transcription method on upload** — `POST /api/v1/recordings` accepts the optional `meta` fields `model` and `strategy` (only `local` or `cloud`); the organization's settings always win and a choice that is not allowed returns `400 transcription method not allowed`. The `201` response now reports the `model` and `strategy` used. See [Transcription method](api.md#transcription-method)
- **API version 1 (`/api/v1/`)** — besides uploading, the API can list your transcriptions, search them on the server and read their content page by page, for example for an AI assistant (such as Claude through MCP). Keys have the permissions `read` and `upload`, the administrator turns the API on with a master switch, and secure mode for summaries blocks reading. Reading works only while you have signed in to the web within the last 30 days. The API is also described in machine-readable form (`/api/v1/openapi.json`). See [API access](api.md)

- **Claude Desktop extension** — the file `inkscriptio.mcpb` (you get it from your administrator) connects Claude Desktop to InkScriptio with a double-click. The assistant lists, searches and reads transcriptions and can also upload an audio or video file from folders you allow (Downloads and Desktop by default), wait for the transcription and work with it in the same conversation. It uploads only to your own account and keeps to the allowed transcription methods. See [Claude Desktop](mcp.md#claude-desktop)

- **Phonon 2.5 on a Mac** — a new local model for servers running on an Apple Silicon Mac, once the administrator installs it. The fastest model there and the most accurate one on formal speech; for meetings Whisper is still better. See [Models](models.md#phonon-25)

- **AI assistants through MCP** — InkScriptio has an `/mcp` endpoint through which an AI assistant (for example Claude Code or a local model in opencode) lists your transcriptions, searches them and reads them page by page. Read-only, same visibility as the read API, switch `mcp_enabled` in the site settings. See [AI assistants (MCP)](mcp.md)

### Changed

- **Settings are split into sections** with a side menu: General, Transcription, Privacy & data, Automations, Summary templates and API keys. Each section has its own Save button. Summary templates moved under Settings
- **An account linked to SSO can no longer sign in with a password**, administrators included. An organization therefore keeps one local administrator without SSO
- **SSO accounts are bound to the identity at the provider, not to the email address.** A sign-in through SSO with the address of an existing account that is not linked to that identity is refused; the administrator allows the link
- **SSO sessions without a successful check at the provider end** after a time set by the administrator (8 hours by default), and when the provider refuses the silent check you are signed out
- **Saving an edit no longer overwrites a change somebody else saved in the meantime** (or you in another window). The editor shows the current wording of the sentence and asks which one to keep
- **The email with the summary and cloud summaries started by automations** need you to have signed in to the web within the last 30 days (the administrator sets the time). Otherwise the step is skipped and you get one content-free notice
- **Emails from the application have a new look** that matches the application
- **Uploads through the API keep to the allowed transcription methods.** A default method that cannot be used (the organization does not allow it, it is cloud while secure mode is on, or the model is not installed) is replaced by an allowed local model that can transcribe the language. A disallowed default used to be used as stored; only a local model that is not installed ended in a job that failed. When no allowed local model can transcribe the language, the upload ends with `400 no transcription method available`. A request without `model` and `strategy` whose default method cannot be used and whose default model lacks the language now succeeds with another allowed local model that supports it (before: `400`); when there is none, the error is now `no transcription method available` instead of the language message. The `model` and `strategy` fields in `meta` used to be ignored and are now read. Device firmware needs no change unless the account's default method can no longer be used
- **A queued cloud transcription is checked again before it starts.** When the administrator turned on secure mode or switched the cloud model off in the meantime, the transcription fails and no audio goes to the provider
- **A recording from a live session without live text** is transcribed only with an allowed method. Otherwise the recording of a session started as local is always transcribed by an allowed local model; the recording of a session started in the cloud by your default method when it is allowed and supports the language, else by an allowed local model. When the browser sends the recording again after a lost response, it gets the same answer as the first time and nothing is stored twice; when the job cannot be queued, the upload fails, nothing is kept and it can be repeated
- **The check before start also covers a transcription without a recorded owner:** the owner of the uploaded file decides; a transcription without any owner or profile does not go to the cloud
- **A queued local transcription is checked again before it starts too:** when the administrator switched the model off in the meantime, the transcription fails with *This model is no longer enabled.* and the model is not run
- **Live transcription keeps to the allowed transcription methods while it runs.** Start checks the chosen model (and for WhisperX also the model live transcription really loads). When the organization's settings stop allowing the method during the recording (secure mode for cloud, a model switched off, live transcription switched off), live transcription ends at once, recording continues and the whole recording is transcribed by an allowed method when you finish. See [Live recording](record.md)
- **The recording of a live session can be uploaded even when the organization disallowed its method in the meantime.** The upload used to fail (for example after secure mode was turned on during a cloud live session) and the recording could not be stored. Now the live text is dropped and the whole recording is transcribed by an allowed method. For a cloud session whose model the administrator switched off (without secure mode) that may be your cloud default. When you chose local transcription on the recording page and live transcription did not start, the recording is transcribed locally
- **Two overlapping uploads of the recording of one live session** no longer start two transcriptions: the second is told the recording is still being processed until the first has queued its job; a failed upload undoes only its own changes (including tags it created) and releases the session for a retry
- **Breaking:** the old `/api/device/*` routes were removed. `ping` is replaced by `GET /api/v1/me`, the job status by `GET /api/v1/jobs/<id>` (only jobs of the same key are visible), ephemeral notes are uploaded with `POST /api/v1/recordings` and `meta.ephemeral: true`. Existing keys keep working with the `upload` permission. See [Migrating from the Device API](api.md#migrating-from-the-device-api)

### Fixed

- **Live transcription after a lost connection.** A session whose connection dropped stayed "active" for up to two days; you could neither reconnect nor start a new live transcription. The slot is now freed right away, the live text continues after the reconnect and the final transcript is made from the complete recording
- The recording page no longer hangs on "Uploading" when you were signed out before the upload: it says that the recording was not uploaded and offers it for download
- The **New Template** button on the summary templates page did nothing and the confirmation for deleting a template never appeared
- Saving Settings no longer switches off your email notification preference when notifications are disabled for the whole site; changing the interface language reloads the page in the new language
- Retrying a failed part of a WhisperX transcription follows the allowed transcription methods
- The deletion date shown with a transcription follows the retention of its owner
- **The Canary 1B v2 model dropped passages of meetings.** With quick turn-taking the model sometimes ended its output early and whole passages were missing (about 7 of 58 minutes on the benchmark meeting), although the transcription looked complete. Canary now transcribes short pieces of speech (at most 20 s). The error rate on the benchmark meeting fell from 29.6 % to 12.5 % and transcription is about twice as fast. (issue #9)
- An upload through the API that the server refuses no longer leaves a stored file behind

## 0.7.0 — December 2026

### Added

- **Automations** (**Settings → Automations**) — after a transcription completes, the application creates a summary with a chosen template and can email it to you. A run can be limited by tags and by the source of the recording, automations can be chained and each keeps a run history. See [Automations](automations.md)
- **Several files at once** — the dashboard, the upload form and the Files page accept up to 10 files in one go; each has its own progress and a **Try again** button
- **The administration in Czech** with a language switch
- **Application version** in the footer and on the **About** page
- Tags can be entered on the recording page and when creating a transcription from a file
- Search in a transcription also finds speaker names

### Changed

- **A new look for the whole application**: a top bar with the dashboard, transcriptions and files, a dashboard with a panel for a new transcription and the processing queue, a transcription detail grouped by speaker with a pinned player and a side panel
- **Editing a transcript** keeps the layout of the detail; a sentence is edited in place with a click
- **macOS on Apple Silicon** (experimental) — local transcription on the Mac's graphics chip
- Upload limit raised from 10 to 30 files per hour

### Fixed

- The list of transcriptions did not refresh the processing status
- Processing step messages were shown in English to Czech users
- A part of a long recording for which the model returned no text was silently left out of the transcript; it is now listed as a missing range
- A part recovered by a retry could be dropped from the final transcript

## 0.6.0 — December 2026

### Added

- **Configurable transcription languages** — in the site settings the administrator decides which languages users are offered (100 languages to choose from, including non-European ones; Czech and English by default). The list applies to file upload, the Files page, live recording and the API. See [Uploading a file](upload.md)
- **Language check per model** — a model that cannot transcribe the chosen language (for example Japanese with Parakeet) refuses the transcription with a clear message instead of producing a poor result. An overview of languages per model is on the [Models](models.md) page
- The form preselects the interface language when it is one of the enabled transcription languages
- **Labelling AI-generated text** — summary exports (TXT, PDF, DOCX) and text copied to the clipboard now contain the sentence "Shrnutí vytvořila AI" ("Summary created by AI"); the same information is written to the file properties (PDF and DOCX metadata) so that it is machine-readable. The administrator sets the wording and turns it on, and can optionally label transcripts as well. Details on the [Export](export.md#labelling-ai-generated-text) page

### Changed

- WhisperX also transcribes languages for which it has no word-alignment model — timestamps are then per sentence instead of per word
- **WhisperX no longer leaves out parts of a recording** — the model uses a more reliable detection of speech and silence. Previously it could treat some passages as silence and not transcribe them (about 6 % of the text was missing in a one-hour test recording)
- AI summaries are written in the language of the transcript for every language, not only Czech and English
- **The transcription-completed email** shows when the recording and the transcript will be deleted automatically (according to the retention period in force) instead of the processing time, or that the recording was deleted right after transcription

### Fixed

- The live recording page offered the interface languages instead of the transcription languages
- In long recordings transcribed with the WhisperX and Qwen3-ASR models a sentence could be lost at the boundary of the ten-minute chunks
- The **Qwen3-ASR** model transcribed only about the first minute of every ten-minute chunk of longer recordings; it now transcribes the whole recording
- Recordings whose length was an exact multiple of the chunk length (for example exactly 60 minutes) failed with the Parakeet and Canary models

## 0.5.0 — December 2026

The first version prepared for release as open source (MIT licence).

### Added

- **New local model NVIDIA Canary 1B v2** — 25 European languages including Czech, accurate word-level timestamps. Unlike Parakeet, it follows the language chosen at upload (it does not detect it itself). The administrator makes it available once the model has been downloaded, see [Models](models.md#nvidia-canary-1b-v2)
- **Transcripts with timestamps and speakers through the API** — the status endpoints `GET /api/device/recordings/{job_id}` and `/api/device/notes/{job_id}` accept an optional `format` parameter: `segments` (an array of segments with timestamps and speakers), `txt` (identical to the TXT export from the web interface), `srt` and `vtt` (subtitles). Without the parameter the response is unchanged. Details are on the [API access](api.md#transcription-content) page
- **Clearer automatic deletion (retention)** — Settings show the retention period that currently applies and the maximum; the transcription detail and the Files page show the planned deletion date (in yellow when fewer than 7 days remain); a deleted recording says whether it was deleted by retention, by the user, or by the "delete after transcription" option. Details in [Settings](settings.md#automatic-deletion-retention)
- **Data protection in the audit log** — AI summaries show their deletion date; the content of summaries and live transcripts is no longer stored in the audit log (and has been removed from it); audit log entries are deleted after the period set by the administrator, and file names are removed from the statistics. See the overview on the [Data security and privacy](privacy.md#how-long-inkscriptio-keeps-data) page
- **Capturing meeting audio during live recording** — a new "Capture meeting / system audio" switch on the [Live recording](record.md) page. As well as the microphone, you can now record the voices of the other participants in an online meeting or the sound of a video being played; the audio of the shared screen/tab is mixed with the microphone automatically (in both the recording and the live transcript). Availability and the steps differ by operating system and browser — see [Capturing meeting audio](record.md#capturing-meeting-audio)

### Fixed

- The **NVIDIA Parakeet TDT 0.6B** model is now actually usable — until now it was offered, but every transcription failed because of libraries missing from the installation. The administrator makes it available once the model has been downloaded (see [Models](models.md#nvidia-parakeet-tdt-06b))
- The data retention period can no longer be set longer than the administrator allows (previously a higher value was saved and silently capped only at deletion time)
- Automatic deletion of transcripts now also works for transcripts whose recording has already been deleted
- Live recording and the Beta live transcription previously recorded only the user's microphone — with the new switch turned on they also capture meeting audio (web meetings on macOS and Windows, system audio on Windows)

### Security

- **Secure mode also applies to live transcription** — the server itself checks that a user in secure mode cannot start a cloud live transcription, and checks the list of enabled models
- **Upload from URL rejects internal addresses** — a link that leads into the server's internal network is not downloaded
- After signing in you can no longer be redirected to a third-party website
- The limit on sign-in attempts is counted per user address, not jointly for everyone
- Updated libraries in the web part of the application

### Fixed (interface)

- The interface language chosen in Settings is now actually saved and used

---

## 0.4.0 — August 2026

### Added

- **API for devices and applications** — upload audio and download transcripts over an HTTP API with Bearer authentication (the `ping`, recording upload and transcription status endpoints). Details are on the [API access](api.md) page
- **API keys in Settings** — create and revoke your own API keys (a key is shown only once, and only its hash is stored in the database); management is also available in the administration
- Protection against duplicate recordings from devices — sending the same recording again returns the original transcript instead of creating a copy
- Tags through the API: a `tags` field in the recording metadata + an automatic tag named after the API key (for filtering by device)
- **Quick notes through the API** (`/api/device/notes`) — by default a note is not shown anywhere in the application: the audio is deleted immediately after transcription and the transcript text is available for download only temporarily (24 hours by default, configurable by the administrator), after which it is removed permanently. The `meta.save: true` field turns the note into an ordinary permanent recording with tags. Details are on the [API access](api.md) page

### Security

- The bundled nginx configuration (`--profile nginx`) now overwrites the `X-Forwarded-For` header — this prevents IP address spoofing for API limits and the audit log. If you use your own reverse proxy (e.g. Nginx Proxy Manager), you need to make the equivalent setting in its configuration

---

## 0.3.0 — April 2026

### Added

- **Demo access** — time-limited magic links for signing in automatically as a demo user; they are generated in the administration, only one link is active at a time and it can be revoked at any moment
- **URL downloads in the background** — submitting a URL no longer blocks the page; download progress is shown next to the file and on the dashboard, and a download in progress can be cancelled
- **Progress indicators** for file uploads (a progress bar with percentages) and for URL downloads

### Fixed

- Upload forms send files correctly — fixes the "provide a file or URL" error
- More reliable downloads from SharePoint (automatic retry on transient network errors)
- Audio extraction from video: fixed the 405 error
- Very long file names no longer cause an error on upload
- Exports behind a reverse proxy use the correct domain

### Security

- Content Security Policy header and other security headers (Permissions-Policy) turned on
- In production, cookies are always sent over HTTPS only (Secure flag)
- Added a `security.txt` file and `autocomplete` attributes on sign-in forms

---

## 0.2.1 — March 2026

### Fixed

- WhisperX: automatic `batch_size` fallback on a CUDA out-of-memory error — the batch size is reduced step by step (up to 3 attempts)
- Summarisation through Anthropic: the output language is explicitly enforced with a system instruction — previously it depended on the model's implicit behaviour

---

## 0.2.0 — March 2026

### Added

- Queue status on the dashboard — cards for local transcription, cloud transcription and local summarisation
- The processing widget on the dashboard shows waiting and running transcriptions and summaries
- Queue display split into "X processing, Y waiting" for both transcription and summarisation
- An information banner about queue status on the new transcription page
- A "Waiting in queue" indicator while a summary is being generated in the transcription detail
- Summary queue status shown in the Summary tab for all transcriptions
- A [Processing queues](queues.md) page with screenshots in the user manual

### Fixed

- The tag field on the new transcription page and in the transcription detail now visually matches the other form fields
- Stuck summarisations are automatically marked as failed after a server restart
- The waveform player now also works for WebM/Opus recordings from the microphone
- Microphone recordings (WebM) are shown correctly with a waveform instead of the video player
- Visibility of the text in the user manual's search field

---

## 0.1.0 — March 2026

This is the first public beta version of InkScriptio, ready for testing.

### Added

**Transcription**

- Upload an audio/video file or download it from a URL (including SharePoint/OneDrive)
- Local transcription with Whisper (faster-whisper, WhisperX, Qwen3-ASR)
- NVIDIA Parakeet TDT 0.6B — implemented, unavailable in this version because of dependencies
- Cloud transcription through OpenAI, Google Cloud, ElevenLabs or Deepgram
- Automatic speaker identification (diarisation) and speaker renaming
- Long recordings are split into chunks automatically for reliable processing

**Live recording**

- Recording through the microphone directly in the browser
- "Record only" mode (voice recorder) or "live transcription" with the text shown in real time
- Speakers are assigned automatically in the background once recording has ended

**Transcription management**

- A transcription list with filtering by status, language, model and tags
- Transcription detail with a synchronised player (click a segment → jump to that point in the recording)
- Inline editing of the text in individual segments
- Renaming a speaker for one segment or for all of their segments
- Flagging segments so that key points are easy to find
- Export to TXT, PDF and DOCX

**File management**

- An overview of all recordings with an inline player
- Audio extraction from a video file (download as MP3 or save to the library)
- The option to delete only the recording (the transcript text is kept)

**Tags**

- Your own tags for organising transcriptions
- Autocomplete as you type
- Filtering the transcription list by tag

**AI summaries**

- Generate a structured summary from a completed transcript
- Three predefined templates: Key Points & Actions, Comprehensive Summary, Quick Brief
- Custom summary templates
- A history of all generated summaries
- Export summaries to TXT, PDF and DOCX

**User settings**

- Choice of interface language (Czech / English)
- Default model and processing strategy
- Email notifications when a transcription is finished
- Configurable automatic management of stored data

**Sign-in**

- Sign-in with a username and password
- Single Sign-On through Azure AD (Microsoft accounts)

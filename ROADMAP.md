# Roadmap

InkScriptio is in public beta. This page lists known limitations and the work
that is planned. It is a statement of intent, not a commitment to dates.
Feedback on priorities is welcome in the issue tracker.

## Already available

Often-requested features that exist today:

- Per-user data isolation, local accounts and single sign-on through any
  OpenID Connect provider (Entra ID, Google Workspace, Keycloak, AD FS...)
- Secure mode: server-enforced blocking of cloud transcription and cloud
  summarization, site-wide or per user
- Shared processing queues with one GPU job at a time, queue position and
  wait estimate
- Retention policies with automatic deletion, and an audit log
- Summary templates (global and per user)
- Export to TXT, PDF, DOCX, SRT and VTT in the web interface; the
  administrator chooses which formats are offered
- A notice that a text was created by AI (AI Act, article 50) in exports,
  set by the administrator
- Sharing transcripts inside the organization (off by default): with
  a colleague as a viewer, an editor or a manager, with a directory group,
  or through a link for signed-in users of the organization; optional end
  date, export and playback of the recording. No public links
- Edit history of a transcript, with restore of an earlier version
- Transfer of a user's transcripts to another owner by the administrator
- User automations: when a transcription with given tags is completed,
  create a summary with a chosen template and optionally email it to the
  user; administrators decide whether automations and outgoing channels are
  available, and every delivery is audited
- Upload of several files at once
- Local transcription on the Apple GPU on macOS (native worker next to the
  Docker stack)
- HTTP API with per-user API keys: upload a recording, follow the job and
  fetch the transcript as text, segments, TXT, SRT or VTT. It is used by
  scripts and by recording devices (for example ESP32-based recorders)
- Tags, search and filters
- 100 transcription languages, enabled per installation by the administrator

## Known limitations

- Models other than Whisper cover only part of the 100 transcription
  languages (see [Transcription languages](user_manual/docs/admin/languages.en.md)); the
  form reports an unsupported combination only after it is submitted.
- SSO supports one OpenID Connect provider per installation; plain LDAP is
  not spoken directly (put Keycloak or AD FS in front).
- Sharing works inside one organization per installation; there are no
  sub-organizations, and group membership is read at SSO sign-in only.
- The API covers uploading recordings and listing, searching and reading
  transcripts with their summaries. Changing or deleting transcripts,
  creating summaries and managing tags through the API, and webhooks, are not
  available yet.
- No Markdown export.
- Recording in the browser depends on what the browser allows (the tab must
  stay open, and background recording on phones is unreliable).
- Front-end libraries are loaded from public CDNs.
- On macOS the GPU is used only by the native worker, not inside Docker;
  CPU-only operation is experimental.
- Accuracy (WER) has been measured on one Czech audiobook only (see
  [Hardware and platforms](user_manual/docs/admin/hardware.en.md)). There are no
  results yet for meetings with several speakers, for speaker diarization or
  for other languages, and no published load benchmarks.
- Data is not encrypted at rest by the application.

## Planned

Near term:

- Bundle front-end assets with the application (no CDN, stricter Content
  Security Policy)
- Filter the language list by the selected model in the upload form
- Markdown export
- An explicit "cloud transcription enabled" switch that is off by default
- Health-check endpoint and time limits for background jobs
- Published container images
- Published results of the load benchmark (`scripts/benchmark_load.py`)

Later:

- Wider API (managing transcripts, summaries, tags) and webhooks,
  and automation steps that deliver results to other systems (webhooks, HTTP
  requests, Redmine, Monday)
- Native recording clients for desktop (Windows, macOS), mobile and watches,
  to get past the limits of recording in a browser
- Custom vocabulary (names, technical terms, abbreviations)
- Sharing across several organizations and sub-organizations on one
  installation, and an API for sharing
- Chat over transcripts
- Progressive web app
- Non-root containers
- Meeting bots and MCP integration

## Not planned

- A mandatory cloud service or account

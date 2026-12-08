# Roadmap

InkScriptio is in public beta. This page lists known limitations and the work
that is planned. It is a statement of intent, not a commitment to dates.
Feedback on priorities is welcome in the issue tracker.

## Already available

Often-requested features that exist today:

- Per-user data isolation, local accounts and Microsoft Entra ID SSO
- Secure mode: server-enforced blocking of cloud transcription and cloud
  summarization, site-wide or per user
- Shared processing queues with one GPU job at a time, queue position and
  wait estimate
- Retention policies with automatic deletion, and an audit log
- Summary templates (global and per user)
- Export to TXT, PDF and DOCX
- HTTP API with per-user API keys: upload a recording, follow the job and
  fetch the transcript as text, segments, TXT, SRT or VTT. It is used by
  scripts and by recording devices (for example ESP32-based recorders)
- Tags, search and filters

## Known limitations

- The transcription language can be set to Czech or English only, although the
  models support more languages.
- SSO supports Microsoft Entra ID only.
- No sharing of transcripts between users.
- The API covers uploading recordings and fetching transcripts. Listing and
  managing existing transcripts, summaries and tags through the API, and
  webhooks, are not available yet.
- SRT and VTT export is available through the API only, not in the web
  interface. No Markdown export.
- Recording in the browser depends on what the browser allows (the tab must
  stay open, and background recording on phones is unreliable).
- Front-end libraries are loaded from public CDNs.
- No GPU acceleration on macOS; CPU-only operation is experimental.
- No published accuracy (WER) or load benchmarks.
- Data is not encrypted at rest by the application.
- Screenshots in the user manual show the Czech interface, also in the
  English version.

## Planned

Near term:

- Bundle front-end assets with the application (no CDN, stricter Content
  Security Policy)
- More transcription languages in the interface
- SRT, VTT and Markdown export in the web interface
- Generic OpenID Connect SSO (Keycloak, Authentik and others), with accounts
  bound to the provider's subject identifier instead of the email address
- An explicit "cloud transcription enabled" switch that is off by default
- Health-check endpoint and time limits for background jobs
- Published container images and a reproducible benchmark script

Later:

- Wider API (listing and managing transcripts, summaries, tags) and webhooks
- Native recording clients for desktop (Windows, macOS), mobile and watches,
  to get past the limits of recording in a browser
- Custom vocabulary (names, technical terms, abbreviations)
- Sharing transcripts within a team
- Chat over transcripts
- Progressive web app
- Non-root containers
- Meeting bots and MCP integration

## Not planned

- A mandatory cloud service or account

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
- Device upload API with API keys, with TXT, SRT and VTT output
- Tags, search and filters

## Known limitations

- The transcription language can be set to Czech or English only, although the
  models support more languages.
- SSO supports Microsoft Entra ID only.
- No sharing of transcripts between users.
- No REST API for general automation beyond the device upload API, and no
  webhooks.
- SRT and VTT export is available through the device API only, not in the web
  interface. No Markdown export.
- Front-end libraries are loaded from public CDNs.
- No GPU acceleration on macOS; CPU-only operation is experimental.
- No published accuracy (WER) or load benchmarks.
- Data is not encrypted at rest by the application.
- The user manual is in Czech only.

## Planned

Near term:

- Bundle front-end assets with the application (no CDN, stricter Content
  Security Policy)
- More transcription languages in the interface
- English user manual
- SRT, VTT and Markdown export in the web interface
- Generic OpenID Connect SSO (Keycloak, Authentik and others), with accounts
  bound to the provider's subject identifier instead of the email address
- An explicit "cloud transcription enabled" switch that is off by default
- Health-check endpoint and time limits for background jobs
- Published container images and a reproducible benchmark script

Later:

- General REST API and webhooks
- Custom vocabulary (names, technical terms, abbreviations)
- Sharing transcripts within a team
- Chat over transcripts
- Progressive web app
- Non-root containers
- Meeting bots and MCP integration

## Not planned

- A desktop application
- A mandatory cloud service or account

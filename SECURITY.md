# Security policy

## Reporting a vulnerability

Please report security issues **privately**, not in public issues, discussions
or pull requests.

Use GitHub's private vulnerability reporting: open the repository's
**Security** tab and choose **Report a vulnerability**. This creates a private
advisory that only the maintainers can see.

Please include:

- the affected version or commit,
- a description of the issue and its impact,
- steps to reproduce or a proof of concept,
- your deployment details if they matter (reverse proxy, SSO, enabled
  providers).

Do not include real recordings, transcripts or other personal data in a
report.

This is a small project maintained on a best-effort basis. You can expect an
acknowledgement within about a week. Please allow a reasonable time for a fix
before disclosing an issue publicly; we are happy to credit you in the release
notes.

## Supported versions

Security fixes are made on the latest release only. There are no backports to
older versions during the beta period.

## Scope

In scope: the InkScriptio application code and its default Docker Compose
configuration.

Out of scope: vulnerabilities in third-party dependencies and models without a
demonstrated impact on InkScriptio (report those upstream), issues that require
administrator or host access, and the security of your own reverse proxy,
operating system or cloud accounts.

## Security model and known limitations

Operators should know the following before exposing an instance:

- **Run it behind a TLS-terminating reverse proxy** and do not expose the web
  port directly. The application trusts the last `X-Forwarded-For` entry for
  rate limiting and audit logging (see
  [Configuration](user_manual/docs/admin/configuration.en.md#reverse-proxy-and-https)).
- **Data is not encrypted at rest by the application.** Use encrypted volumes
  and backups.
- **Staff users can read all content** through the admin interface.
- **Front-end libraries are loaded from public CDNs** (Tailwind CSS, HTMX,
  Alpine.js, wavesurfer.js, Google Fonts). HTMX and Alpine.js are pinned with
  integrity hashes; Tailwind's CDN build and wavesurfer.js are not, and the
  Content Security Policy therefore allows `unsafe-eval`. Bundling the assets
  is planned.
- **SSO trusts the provider's email address.** Accounts are bound to the
  identity at the provider (issuer + subject), and an existing account with
  the same email is bound only once an administrator allows it. Allowed email
  domains rely on the email claim: Google's is used only when
  `email_verified` is true, while Entra ID and AD FS send no such flag and
  their address is trusted because the tenant controls it, so use a
  tenant-specific issuer. Empty allowed groups and domains admit everybody who
  can sign in at the provider (Google requires a domain). Removing a user at the provider takes effect
  within 15 minutes for a browsing user, but only after
  `OIDC_MAX_UNCHECKED_SECONDS` (default 8 hours) for a tab that never loads a
  page; deactivate the account for immediate effect. See
  [Single sign-on](user_manual/docs/admin/sso.en.md).
- **Model files are trusted code.** Speech and diarization models are
  downloaded from Hugging Face (and the Silero VAD model from GitHub) and
  loaded with PyTorch, which can execute code contained in a checkpoint. Only
  use model sources you trust.
- **Containers run as root** and the worker containers have GPU access. Treat
  the Docker host as part of the trusted computing base.
- **Rate limits are kept in process memory** and reset when the web container
  restarts.
- **Upload by URL** refuses private and internal addresses, but the check is
  made before the connection (DNS rebinding is not fully prevented). Disable
  outbound access at the network level if this matters in your environment.
- Several Python dependencies of the machine-learning stack are pinned to
  versions with known advisories because newer releases are incompatible with
  the models. They process only files that authenticated users upload. The
  web-facing dependencies are kept patched.

See also [Privacy and data flow](user_manual/docs/admin/privacy-and-data-flow.en.md).

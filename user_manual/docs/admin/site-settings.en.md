# Site Settings

**Site Settings** is the one page in Django admin (`/admin/` → **Site Settings**)

![The Site Settings page in Django admin](../assets/screenshots/admin-site-settings.png)
that holds the settings you can change while the application is running. There
is exactly one record; it cannot be added or deleted. Changes apply as soon as
you save, without a restart.

Settings that are read only when the containers start (secrets, database,
model paths, provider API keys, SMTP, SSO credentials) are in `.env`; see
[Configuration](configuration.md).

The sections below follow the groups on the page and use the labels as the
admin interface shows them in English. The admin interface is available in
English and Czech; switch the language in the account menu at the bottom left.
The choice is saved to your profile, the same as in the application.

## Default Values for New Users

Used whenever a user has not chosen their own value in **Settings**.

| Field | Default | Meaning |
|---|---|---|
| `default_model` | `base` | Model pre-selected in the upload form. Pick one that is installed and enabled. |
| `default_strategy` | Local Secure | Processing strategy pre-selected in the upload form. A user in secure mode always gets the local strategy. |
| `default_retention_files_days` | empty | Days a recording is kept when the user set nothing. Empty means never delete. |
| `default_retention_transcriptions_days` | empty | The same for transcripts. |

The retention defaults are **not** limits. See
[Organization-wide Limits](#organization-wide-limits).

## Enabled Models

`enabled_local_models` and `enabled_cloud_models` decide which models appear in
the upload form. The built-in models are shown as checkboxes; a text field
below them takes extra model keys, separated by commas.

- **Nothing checked means every model is offered**, not none.
- A checked model still needs its files or its API key. A local model whose
  files are missing is offered and then fails; check **Whisper Models** in
  [System Diagnostics](#system-diagnostics).
- Cloud models are hidden from users in secure mode whatever is checked here.

## Transcription Languages

`enabled_transcription_languages` decides which languages a user can choose
when starting a transcription: in the upload form, on the Files page, for live
recording and through the API. Czech and English are checked by default.

- **Nothing checked means every language is offered**, not none.
- Not every model supports every language. A combination the model does not
  support is refused with a message. The table is in
  [Transcription languages](languages.md).

## Organization-wide Limits

| Field | Default | Meaning |
|---|---|---|
| `max_retention_files_days` | empty | The longest file retention any user may have. Empty means no limit. |
| `max_retention_transcriptions_days` | empty | The same for transcripts. |
| Summary retention days (`default_retention_summaries_days`) | empty | AI summaries older than this are deleted, for all users. Empty means summaries live as long as their transcript. A summary is always deleted with its transcript. |
| `audit_retention_days` | 730 | Audit log entries older than this are deleted, and file names are removed from usage statistics of the same age. Empty means keep forever. |

### How retention is decided

There are three levels, and the default is not a cap:

1. **Site default** (`default_retention_*_days`): used when the user left the
   field empty.
2. **Site maximum** (`max_retention_*_days`): the longest period anyone may
   have.
3. **Per-user maximum** (`max_retention_*_days` under **Admin Controls** on the
   user's page): a stricter limit for one account. See
   [Users](users.md#admin-controls).

The value that applies to a user is their own setting, or the site default if
they set none, cut down to the lower of the two maximums.

!!! warning "A default without a maximum does not limit anyone"
    With a default of 60 days and no maximum, a user can enter 3650 days in
    their settings and it applies. To make a period binding, set the
    **maximum**. Setting the maximum alone is enough: when the default is empty
    or higher than the maximum, the maximum is used.

Deletion runs once a day; see
[Scheduled jobs](operations.md#scheduled-jobs).

## Chunking Configuration

| Field | Default | Meaning |
|---|---|---|
| `chunk_duration_minutes` | 10 | Long recordings are split into parts of this length for local transcription. Shorter parts need less GPU memory. |
| `chunk_overlap_seconds` | 5 | Overlap between neighbouring parts so that words at the boundary are not cut. |
| `note_retention_hours` | 24 | How long an ephemeral note uploaded through the API (`POST /api/v1/recordings` with `meta.ephemeral: true`) is kept before it is purged. The check runs every hour. |

## AI Summarization (Ollama)

| Field | Default | Meaning |
|---|---|---|
| `ollama_base_url` | `http://localhost:11434` | Address of the Ollama server. |
| `ollama_model` | `qwen3-8b-120k` | Model used for summaries. |
| `ollama_model_large` | empty | Model with a larger context window, used automatically for long transcripts. Empty means always use `ollama_model`. |
| `enabled_summary_providers` | empty | Not read by the current version. Cloud summaries are controlled by **Cloud Summarization Enabled** below. |

!!! note "`.env` only seeds these values"
    `OLLAMA_BASE_URL`, `OLLAMA_MODEL` and `OLLAMA_MODEL_LARGE` from `.env` are
    copied here once, when the Site Settings record is first created. After
    that the application reads the values on this page. To move Ollama to
    another address later, change it here.

The large model is chosen when the transcript is longer than about 45,000
estimated tokens (the text length divided by 2.5). See
[Summaries with Ollama](configuration.md#summaries-with-ollama).

## Cloud Summarization (Anthropic)

| Field | Default | Meaning |
|---|---|---|
| Cloud Summarization Enabled | off | Lets users choose Claude for a summary. Also needs `ANTHROPIC_API_KEY` in `.env`. |
| Anthropic Model | `claude-haiku-4-5-20251001` | Model name sent to the Anthropic API. |

The API key itself is not stored here; it is read from `.env` only. Users in
secure mode for summarisation never see the cloud option.

## Security

Secure mode turns cloud processing off. It has two independent switches:

| Field | Effect when on |
|---|---|
| `secure_mode_transcription` | Cloud transcription models are hidden and refused for everyone. |
| `secure_mode_summarization` | Cloud summaries are hidden and refused for everyone. |
| Secure Mode (přepis + sumarizace) | A shortcut that sets both switches above at once. Only the two switches are stored. |

- **Superusers are exempt** from secure mode, site-wide and per-user. Do not
  use a superuser account for everyday work if you rely on secure mode.
- Secure mode for one account is set on the user's page; see
  [Users](users.md#admin-controls). A user can also turn it on for themselves,
  and can never turn off what an administrator enforced.

## Live Transcription

| Field | Default | Meaning |
|---|---|---|
| `live_streaming_enabled` | on | Turns live transcription on or off for everyone. |
| `max_concurrent_live_sessions` | 3 | The most live sessions that can run at the same time across all users. A further session is refused. |
| `enabled_live_local_models` | empty | Local models offered for live transcription. Only `large-v3`, `turbo` and `whisperx-large-v3` can stream. Empty means all enabled local models that can. A model must be enabled in `enabled_local_models` too, otherwise it is not offered and the page says so next to it. `large-v3` and `whisperx-large-v3` use the same model live, so users see one entry. |
| `enabled_live_cloud_models` | empty | Cloud models offered for live transcription. Only `deepgram-nova3` can stream; it must be enabled in `enabled_cloud_models` too. |

Each user can have one live session at a time, independent of the site limit.
Local live transcription runs in the `web` container, which is why that
container also needs the GPU.

## Email Notifications

| Field | Default | Meaning |
|---|---|---|
| `email_notifications_enabled` | off | Global switch for all email: welcome messages, password links and "transcription finished" messages. Off means nothing is sent. |
| `sso_admin_notification_enabled` | on | Sends every superuser an email when a new account is created through SSO. |

Email also needs `EMAIL_HOST` and the other SMTP values in `.env`; see
[Email](configuration.md#email). Test delivery with **SMTP Email** in
[System Diagnostics](#system-diagnostics).

## Automations

User automations (**Settings → Automations**): after a transcription completes
they create a summary and can email it to the owner. The user-facing description
is on the [Automations](../user/automations.md) page.

| Field | Default | Meaning |
|---|---|---|
| `automations_enabled` | off | Main switch. Off means automations do not run and users cannot create, edit or enable them; they can still delete them. |
| `automation_external_channels` | empty | Channels through which automations may send content out. `email` (**Email with summary**) and `email_notification` (**Email notification (no content)**: a short message with links, no text, file name, automation name or template name) are available. The existing `email` channel keeps working. An empty list means automations cannot send any content out; they can still create summaries. Exception: the notice about skipped steps (see below) is a service message to the owner's own address and is not governed by this list. |
| `automation_summaries_per_hour` | 20 | How many summaries the automations of one user may create per hour. Emails are not counted. |
| `automation_webhook_allowed_hosts` | empty | Hosts a **Call webhook** step may send to, one per line: an exact host (`hook.eu2.make.com`) or a leading wildcard (`*.logic.azure.com`: any sub-domain, never the bare domain). ASCII only (enter an IDN as punycode); no scheme, path, port, IP address or trailing dot. Webhooks work only when the `webhook` channel (**Webhook (signal only)**) is ticked **and** this list is not empty. |
| `automation_webhook_allow_private` | off | Off: a webhook goes only to public addresses; a listed host that resolves to an internal address is refused. On: listed hosts may be internal (for example a self-hosted n8n on the LAN). |

Sending by email also needs `email_notifications_enabled` and working SMTP (see
[Email Notifications](#email-notifications)). The email always goes only to the
address in the profile of the automation's owner.

Outgoing steps (the email with the summary, the webhook signal) and cloud summaries started by an
automation also depend on `api_read_sign_in_max_age_days` (API section): when
the owner has not signed in to the web application within that limit, the email
with the summary is not sent (and never sent later), a summary in Cloud mode
fails (and is not made later) and a summary in Automatic mode is made by the
local model, nothing is skipped and no notice is sent; the check is repeated
right before the text is sent. For the email and a refused cloud summary together
the owner gets one notice without content for each period without a sign-in (audit event `AUTOMATION_SKIP_NOTICE`) when
`email_notifications_enabled` is on and mail works. The notice is sent at most once per period without a sign-in; if that one email cannot be delivered it is not repeated. In Automatic mode the local model is chosen when the step starts; a cloud summary that was already queued when the limit passed fails at send time and counts toward the notice. The email notification
(`email_notification`) is not blocked by this.

**Webhooks.** A webhook step sends a content-free signal (identifiers, relative
API paths, times) to an endpoint the user added under **Settings → Webhook
endpoints**; the user's scenario then reads the data through the API with the
user's own key (the API must be on, see [API](#api)). Before every single try the
application checks again the channel, the allowed host list, the owner's sign-in
age, the endpoint and the address rules; it resolves the host once, refuses
internal addresses unless `automation_webhook_allow_private` is on, follows no
redirects and reads no response body. At most 3 tries, 10 seconds each.
Unticking the channel or removing a host stops the next try at once and deletes
nothing; the users' steps fail with a fixed reason until it is allowed again.
Unticking the channel, emptying the host list or switching `automations_enabled`
off also stops every `automation` API key at once: reading a transcription
(detail and content) answers `403 automation disabled`, while `/api/v1/me` and
`/api/v1/openapi.json` keep answering so the scenario can still tell which key
it holds. Removing one host while others stay listed does not stop the keys.
The endpoint URL (its path and query are a credential of the outside service)
and the signing secret are stored encrypted with a key derived from
`SECRET_KEY`; the URL is never shown again after it was entered, only the host
name. **After `SECRET_KEY` is rotated the endpoints cannot be decrypted:**
their steps and tests fail with *The endpoint must be created again.* and users
have to delete and add them again (their scenarios need the new signing
secret). Users can have 10 endpoints each and send 5 test signals per minute.
Delivery rows (status only, no content) are deleted 30 days after their pick-up
window ends. Audit events: `AUTOMATION_EXTERNAL_SEND` with `channel: webhook`
and the host as `destination`, `WEBHOOK_ENDPOINT_CREATED`, `_DELETED`,
`_TESTED` (ids, host, status; never the path, query or secret).

Summaries from automations follow the same rules as manual ones: secure mode and
disabled cloud summarization apply here too. Every run and every send outside
the system is written to the audit log (`AUTOMATION_*` events); the record of a
send is written before the send itself. The one exception is the notice about
skipped steps: it is a service message to the owner's own address, the channel
list does not apply to it and it is audited (`AUTOMATION_SKIP_NOTICE`) after it
is sent. A webhook test signal (**Send test** on the endpoints page) is the other
exception: it is audited (`WEBHOOK_ENDPOINT_TESTED`) after it was sent, and it
creates no delivery row and no pick-up window. The audit log holds identifiers and
names only, never transcript or summary text.

## Sharing { #sharing }

Sharing of transcriptions between users of the same organization. Off by
default, and then the application behaves as before: everybody sees only their
own transcriptions.

| Field | Meaning |
|-------|---------|
| `sharing_enabled` | Switches sharing on. When switched off, existing shares stop working too (the records stay and work again once it is switched back on) |
| `sharing_max_role` | Highest role that can be granted: *Viewer*, *Editor* (default) or *Manager* (may share the transcription further and manage other people's shares). Lowering it applies to existing shares as well |
| `sharing_recipient_lookup` | *Exact email address only* (default): the user has to know the whole address and the application does not reveal who has an account. *Suggest while typing*: active accounts of the organization are offered by name or address |

| `sharing_org_links_enabled` | An owner may create a **link for the organization**: any signed-in user of the same organization who has the link can open the transcription. Default: off. Switching it off stops existing links as well |
| `sharing_org_link_max_role` | Highest role a link gives: *Viewer* (default) or *Editor*. A link never gives the Manager role |
| `sharing_groups_enabled` | An owner may share with a **group** from the directory (see below). Default: off. Switching it off stops existing shares with groups as well |
| `sharing_group_max_role` | Highest role of a share with a group: *Viewer* (default) or *Editor* |
| `sharing_default_expiry_days` | End date pre-filled for a new share (days from today). Empty = nothing is pre-filled |
| `sharing_max_expiry_days` | Longest time a share may last. Applies when a share is created or changed; it does not shorten shares made earlier |
| `sharing_default_allow_export` | "May export" is pre-checked for a new share. Default: off |
| `sharing_email_notifications` | The recipient of a new share gets an email (name of the person sharing and a link to the application, no title and no text). Needs email notifications to be on and goes only to users who have them on in their settings. Default: off |

Link for the organization: the address holds a random token (256 bits), the
database only its SHA-256 hash, and the owner sees the address once. The token
is in the part of the address after `#`, which a browser does not send to the
server, so it is not in the access log, the Referer header or the address of
the sign-in page. The link by itself opens nothing – signing in with an
account of the same organization and confirming with a button is required;
every first opening goes to the audit log (`Share Link Opened`)
and the share in the administration shows who opened the link. A
transcription has at most one valid link. An invalid, expired and foreign
link all get the same answer (404).

Export by a recipient (when the share allows it) uses the same generators as
the owner's export, so it carries the same AI notice and follows the same list
of enabled formats. While the notice for transcriptions is on, a recipient
does not get the SRT format, which cannot carry it. Every such export is in the audit log (`Shared
Transcription Exported`).

### Overview of shares

All shares of the installation are in the administration under **Shares**:
the transcription, its owner, with whom (a colleague, a group, a link), the
role and the end date. The **State** filter keeps only the running, the expired or the ended
shares (a running share can still be suspended, for example after its
owner's account is deactivated); a share can be ended here, not created. An
owner has their own overview in the list of their transcriptions (the
*shared* badge and the *Sharing* filter).

### Sharing groups

![Sharing groups in the administration](../assets/screenshots/admin-sharing-groups.en.png)

The groups that can be shared with are listed by the administrator in the
administration under **Sharing groups**: the organization, the name shown to
users and the identifier of the group at the identity provider (for Entra ID
the *Object ID* of the group). Users are offered only the groups of their
organization.

- The application does not manage membership. It takes it from the `groups`
  claim the provider sends at SSO sign-in and keeps it with the SSO identity
  of the account. A change of membership therefore shows after the user's
  next sign-in; local accounts are in no group.
- Entra ID leaves the `groups` claim out when a user is in too many groups
  (roughly above 200). For the application such a user is then in no group.
  Configure the app registration to emit only the groups assigned to the
  application.
- When an account has several SSO identities, the groups of the one it
  signed in with last apply.
- The identifier of a group and its organization cannot be changed once the
  group exists – that would open the existing shares to other people. For
  another group, add a new row.
- Deleting a group in the administration ends the shares with it.

### Transfer of ownership

![Confirmation of a transfer of ownership](../assets/screenshots/admin-transfer-ownership.en.png)

When an owner leaves, their shares are suspended once the account is
deactivated. A superuser can transfer the transcriptions to another active
account:

- **Users** → tick one user → action *Transfer all transcriptions of the
  selected user to another owner*, or
- **Transcriptions** → tick transcriptions → action *Transfer the selected
  transcriptions to another owner*.

The next step asks for the new owner. What applies:

- A transcription moves together with its recording and with the other
  transcriptions of that recording. Summaries and the edit history stay with
  the transcription, tags are given to the new owner by name.
- From the transfer on, the **retention of the new owner** applies. If it is
  shorter, older transcriptions may be deleted at the next cleanup.
- Shares stay when both owners are in the same organization; otherwise they
  end. A share the new owner had ends (they are the owner now).
- Transcriptions that are being processed (including a download from an
  address and a retry of a part) or have an automation running (and their
  whole recording with them), device notes and files without a transcription
  stay where they are. So does a recording that a third person also has
  a transcription of, with its transcriptions. Usage statistics stay with the
  original account.
- Every transferred transcription is in the audit log (`Transcription
  Ownership Transferred`: who, from whom, to whom).

Who takes part in sharing:

- Only accounts with an **organization** in their profile (Users → profile).
  SSO accounts get it at sign-in, local accounts get it from the administrator.
  The owner and the recipient must be in the same organization.
- The **demo account** (Demo Access) never takes part, not even as a recipient.
- Deactivating a recipient's account ends the shares it received for good.
  Shares of a deactivated owner are suspended until the account is active
  again or until you transfer the transcriptions to another owner.

All shares are listed in the administration under **Shares** (read-only, with
the action *End the selected shares*). Sharing events and recipients' accesses
are in the audit log (`Share Created`, `Share Revoked`, `Shared Transcription
Opened`…), never with transcript text. The roles and what each may do are
described in the [user guide](../user/sharing.md).

## API { #api }

| Field | Default | Meaning |
|---|---|---|
| `api_enabled` | off | Master switch of the API (`/api/v1/`). While off, every call returns `403 api disabled`, even with a valid key, and users see in Settings that the API is off. The migration turns it on when an active key with an active owner exists at upgrade time, so devices do not stop working. |
| `api_read_sign_in_max_age_days` | 30 | A key with the `read` or `automation` scope works only while its owner has signed in to the web within this period; otherwise reads answer `403 sign in again`. A person removed from the SSO group can no longer sign in, so after this period they also stop reading through the API, even if their account is still active. Empty = no limit. Uploads (`upload`) are not affected. |
| `mcp_enabled` | off | Turns on the MCP endpoint (`/mcp`) through which AI assistants with personal API keys list, search and read transcriptions (read-only). Needs the API switched on; otherwise the server answers `403 mcp disabled`. An installation can be checked with `scripts/mcp_conformance.py` (the official MCP Python client; the key is passed in the environment variable `INK_API_KEY`). Plain `http://` on a LAN sends the key unencrypted, prefer HTTPS; a private certificate authority must be trusted on the client side. Behind your own reverse proxy, limit the request body for `/mcp` to 64 kB (nginx: `client_max_body_size 64k;`, the bundled `docker/nginx.conf` does this) and make the proxy overwrite the `X-Forwarded-Host` header instead of passing on the client's value (the application trusts it in production). See [AI assistants (MCP)](../user/mcp.md). |
| `automation_keys_self_service` | off | **Users may create automation keys.** Off: only an administrator creates keys with the `automation` scope (read only the transcriptions a webhook announced) in the admin interface and hands them over (see [Users → API keys](users.md#api-keys)). On: users create them in **Settings → API Keys**, except users in secure mode for summaries. The server checks this when the form is submitted, not only when it is shown. Switching it off later leaves existing keys working; deactivate them in the admin interface if wanted. |

The read API (scope `read`) sends the content of transcriptions and summaries to
whatever application holds the key, for example an AI assistant. Secure mode for
summaries therefore blocks it. See [Privacy and data flow](privacy-and-data-flow.md#api).

An `automation` key reads only the detail and the content of its owner's own
transcriptions that a webhook signal announced, for 7 days after the signal; it
cannot list or search. It works only while `automations_enabled` is on, the
`webhook` channel is ticked and the list of allowed hosts is not empty;
otherwise reading a transcription (detail and content) with such a key answers
`403 automation disabled`. `/api/v1/me` and `/api/v1/openapi.json` keep
answering; they return no transcription content.
Secure mode for summaries and `api_read_sign_in_max_age_days` apply to it as to
a `read` key.

## SSO (OpenID Connect) { #sso }

| Field | Default | Meaning |
|---|---|---|
| `sso_enabled` | off | Shows the SSO button on the sign-in page and lets the server accept SSO sign-ins. |
| `sso_provider_name` | Microsoft | Text on the button: "Sign in with …". |
| `sso_auto_create_users` | on | Creates an account on the first SSO sign-in. When off, only people whose account is already bound to their identity, or whose binding the administrator allowed (`sso_link_allowed`), can sign in. |
| `sso_allowed_group_ids` (Allowed groups) | empty | Groups or roles allowed to sign in, as a JSON list, exactly as the provider sends them (Entra ID: group Object ID, Keycloak and AD FS: group name), without leading or trailing spaces. **Empty allows everybody who can sign in at the provider.** |
| `sso_allowed_email_domains` (Allowed email domains) | empty | Email domains allowed to sign in, separated by commas (`example.com, example.org`); exact match only and ASCII domains only. Empty = no restriction. **Required for Google.** |

Groups and domains are checked on every SSO sign-in and every silent session
check, not only when the account is created. If you turn `sso_enabled` on while
`OIDC_ISSUER`, `OIDC_CLIENT_ID` or `OIDC_CLIENT_SECRET` (for Entra ID the
`AZURE_SSO_*` variables) is missing in `.env`, the page shows a warning after
saving and the button does not appear; it also warns for Google without an
allowed domain. Setup steps are in [Single sign-on (SSO)](sso.md).

## Demo Access

A demo link signs a visitor in as one chosen account without a password, for a
limited time. Use it to show the application to someone without creating an
account for them.

| Field | Default | Meaning |
|---|---|---|
| `demo_user` | empty | The account visitors are signed in as. Empty turns demo links off. |
| `demo_link_default_days` | 7 | Validity offered when generating a link. |

To create a link:

1. Create an ordinary (non-staff) account for the demo and, on its page, turn
   on both **enforced** secure mode switches so that visitors cannot send data
   to cloud providers. See [Users](users.md#admin-controls).
2. Choose it as `demo_user` and save.
3. In the **Demo Link Generator** panel at the top of the page set
   **Expiration (days)** (1 to 365) and click **Generate New Link**. Copy the
   link; it has the form `https://<your-domain>/demo/<token>/`.

Things to know:

- **Only one link is valid at a time.** Generating a new link invalidates the
  previous one. **Revoke** invalidates the current link without creating a new
  one.
- Everyone who has the link works in the same account and sees the same files
  and transcripts. Do not put real data there.
- The link stops working when it expires, when it is revoked, when
  `demo_user` is changed or deactivated, and when `SECRET_KEY` changes.
- Opening demo links is limited to 5 attempts per minute per IP address.
  Successful and failed attempts are recorded in the audit log as
  `Demo Login` and `Demo Login Failed`.

## Panels on the page

Three tools sit on the Site Settings page next to the form. They are available
to superusers.

### Celery Workers & Queues

A live view of background processing, refreshed every 10 seconds:

- **Workers**: which workers are connected.
- **Queues**: how many jobs wait in each queue.
- **Active Transcriptions**: jobs running right now.

If a worker is missing here, jobs for its queue stay waiting. See
[Services and queues](operations.md#services-and-queues).

### System Diagnostics

Each test checks one dependency and reports the result on the page. All except
the email test run automatically when the page opens.

| Test | What it checks |
|---|---|
| SMTP Email | Sends a test message to your own account's address. Run it by hand. |
| Ollama (AI Summarization) | The Ollama server answers and the configured model exists. |
| OpenAI API, Anthropic Claude, Google Cloud STT, ElevenLabs STT, Deepgram STT | The provider's key or credentials are configured; some of the tests also contact the provider. A provider you do not use reports that it is not configured. |
| Redis / Celery | The broker is reachable and workers respond. |
| Whisper Models | Which local model files are present. |
| SSO (OpenID Connect) | The provider settings in `.env` are present, the provider's configuration document is reachable and valid, the JWKS holds signing keys, the stored allowed groups and domains are not malformed, and whether SSO is turned on here. See [Diagnostics](sso.md#diagnostics). |

### Usage Report

![Usage Report](../assets/screenshots/admin-usage-report.png)

**Usage Report** (button on the page, also in the admin sidebar; address
`/admin/core/sitesettings/usage-report/`) summarises transcriptions and
summaries for **All Time**, **This Year**, **This Quarter** or **This Month**:

- totals: number of transcriptions, completed and failed, audio time and
  processing time;
- the same broken down **By Strategy**, **By Model** and **By User**, with the
  local and cloud count for each user;
- summaries **By Provider** (count, tokens, generation time) and by user.

The report counts audio time and tokens, not money. It keeps counting
recordings that were deleted since, because it reads a separate usage log.
File names in that log are blanked after `audit_retention_days`.

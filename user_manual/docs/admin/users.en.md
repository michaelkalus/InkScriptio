# Users

Accounts are managed in Django admin under **Users** (`/admin/auth/user/`).

![User list in Django admin](../assets/screenshots/admin-users.png)
The list shows how each account signs in (**Auth**: `Local` or `SSO`) and can
be filtered by it.

There is no self-registration and no "forgot password" link on the sign-in
page. Every local account is created by an administrator, and a lost password
is replaced by a link the administrator sends.

## Creating a local account

1. **Users → Add user**. Enter a username, the email address and a password.
2. Save. The profile with the user's settings is created automatically.

If email is working, the user gets a welcome message with a link to set their
own password. The link is valid for 3 days. The page tells you after saving
whether the message was queued, and if not, why:

- the account has no email address;
- **Email Notifications** are turned off in
  [Site Settings](site-settings.md#email-notifications);
- `EMAIL_HOST` is not configured;
- no worker is running, in which case the message is sent when one starts.

Without email, give the user the password you entered some other way.

The username is what the user types on the sign-in page. Accounts created
through SSO use the email address as the username.

## Sending a new password link

Open the user's page. The **Password Reset** panel sends a link for setting a
new password to the user's email address. The panel is shown only for accounts
that have an email address and a local password; it is not offered for SSO
accounts, and the action is refused for them.

## Accounts created through single sign-on

With SSO turned on (setup in [Single sign-on (SSO)](sso.md)) and
**`sso_auto_create_users`** enabled, an account is created the first time a
person signs in through SSO, provided they meet the allowed groups and
domains:

- the username and email address are the address from the identity provider
  (claim `OIDC_EMAIL_CLAIM`, default `email`);
- the account has no local password and is marked `is_sso_user`;
- the name is updated from the identity provider on every sign-in;
- the user gets a welcome message without a password link, and every
  superuser gets a notice about the new account (unless
  `sso_admin_notification_enabled` is off).

Every account that signs in through SSO is bound to one identity at the
provider (**SSO Identities** in the admin menu). The account is found by that
identity, so a changed email address does not create a second account, and
the same email address at another identity does not open the account.
Accounts signed in through SSO are also put into the **organization** of the
installation.

### Binding an existing account to SSO

A person who already has an account with the same email address (a local
account, or an SSO account whose identity changed, for example after a new
App registration) is **not** signed in to it automatically. The sign-in is
refused and the audit log records `SSO Link Refused`. To let them in:

1. Open the user's page, **Profile & Settings → Admin Controls**.
2. Tick **`sso_link_allowed`** and save.
3. Ask the person to sign in through SSO. The account is bound to their
   identity, the switch turns itself off and the audit log records
   `SSO Identity Linked`.

Linking **removes the account's local password**: from then on it signs in
through SSO only, on the sign-in page and in `/admin/`, superusers included,
and a password cannot be set on the user page. Accounts linked before this
change lose the password at their next SSO sign-in.

**Emergency account.** Keep at least one local administrator that is not
linked to SSO; it must exist before you upgrade. Without it you cannot reach
the administration while the identity provider is down.

**Unlinking.** Delete the account's row in **SSO Identities**, then set a
temporary password on the user page (**Change password**). A reset email alone
does not work, because the account has no usable password.

Tick the switch only when you know the person at the provider is the owner of
the account. Deleting a row in **SSO Identities** unbinds the account again.

Accounts created through SSO before this version have the switch ticked by
the upgrade, so their next sign-in binds them without any action.

## Profile & Settings

Below the standard account fields the user's page has **Profile & Settings**.

### User Preferences

Values the user can also change themselves under **Settings**: default model
and strategy, retention for files and transcripts, deleting the file after
transcription, email notifications, and their own secure mode switches. Empty
means "use the site default".

### Admin Controls

Values only an administrator can set. The group is collapsed by default.

| Field | Meaning |
|---|---|
| `secure_mode_transcription_enforced` | Cloud transcription is off for this account and the user cannot turn it back on. |
| `secure_mode_summarization_enforced` | The same for cloud summaries. |
| `max_retention_files_days` | The longest file retention this user may have. Empty means the site maximum applies. |
| `max_retention_transcriptions_days` | The same for transcripts. |
| `organization` | Organization of the account. Set automatically for SSO accounts at every sign-in. Local accounts have none until you choose one; an account without an organization cannot take part in sharing. |
| `is_sso_user` | Read-only: the account was created through SSO. |
| `sso_link_allowed` | Lets the next SSO sign-in with this account's email address bind to it; see [Binding an existing account to SSO](#binding-an-existing-account-to-sso). |

- The stricter of the per-user maximum and the site maximum applies. See
  [How retention is decided](site-settings.md#how-retention-is-decided).
- A value the user already saved above a new maximum is not rewritten, but the
  maximum is what applies from then on.
- Secure mode does not apply to superusers, even when enforced here.

## Permissions

| Flag | Effect |
|---|---|
| **Active** | The account can sign in. |
| **Staff status** | The account can open `/admin/`. What it can do there depends on its permissions and groups. |
| **Superuser status** | Full access to the admin interface, including Site Settings panels, the usage report and demo links. Exempt from secure mode. |

Ordinary users need neither staff nor superuser status. In the application
itself every user sees only their own files, transcripts, summaries and
templates, whatever their admin permissions.

## Deactivating and deleting an account

For offboarding, **untick Active** rather than deleting the account:

- the user can no longer sign in, with a password or through SSO, and a
  session that is still open stops working with the next request;
- API keys of the account stop working;
- files and transcripts stay in place and are still removed by retention.

**Deleting** a user also deletes their files (from disk as well), transcripts,
summaries, tags, own templates and API keys. This cannot be undone. The audit
log records the deletion with the number of files removed.

Removing a person from the directory does not deactivate their InkScriptio
account or their API keys. Deactivate the account here as part of offboarding.
With SSO, a session that is already open can also keep running for up to
8 hours after the account is blocked at the provider (see
[Offboarding a user](sso.md#offboarding-a-user)); deactivation ends it at once.
Read keys also stop reading on their own once the owner has not signed in to
the web for longer than `api_read_sign_in_max_age_days` (30 days by default);
upload keys (`upload`) keep working until the account is deactivated.

The same limit applies to the outgoing steps of automations: the email with the
summary and a Cloud-mode summary started by an automation need the owner to
have signed in within the limit. Otherwise the email is not sent and the cloud
summary fails (neither is delivered or made later) and the owner gets one notice
without content for each period without a sign-in (if that one email cannot be delivered it is not repeated); in Automatic mode the summary
is made by the local model, nothing is skipped and no notice is sent (`Automation Skip Notice` in the audit log). The notice is tracked in
the `automation_skip_notified_at` column of the profile.

## API keys

Users create and revoke their own keys under **Settings → API Keys**.
Administrators see all keys under **API Keys** in the admin interface (name,
owner, prefix, whether it is active, last use):

- to block a key, untick **Is active**;
- **Scopes** decide what the key may do: `read` (list, search and read
  transcriptions) and `upload` (upload recordings and poll its own jobs), or
  `automation` alone (read only the user's own transcriptions a webhook signal
  announced, for 7 days after the signal; see
  [API access](../user/api.md#automation-key)). Keys from before API v1 have
  `upload`. A key combining `automation` with another scope is refused;
- a key created in the admin interface is displayed once, on the list page
  right after saving. Only its hash is stored, so it cannot be shown again.
  **Save and add another** and **Save and continue editing** also lead to that
  list, so a second key never replaces the first one before you saw it;
- **owner** and **scopes** of an existing key cannot be changed (a key must not
  move to another person or gain a permission quietly). To change them, untick
  **Is active** and create a new key.

**Automation keys.** By default only an administrator creates `automation`
keys: add a key here with the user as **owner** and the scope
**Read transcriptions announced by a webhook**, then hand the key over to the
user, who puts it into the scenario (Make, Power Automate...). Hand it over by a
channel you would use for a password. The user sees the key in **Settings → API
Keys** and can revoke it. When `automation_keys_self_service` is on
([Site Settings → API](site-settings.md#api)), users create such keys
themselves, except users in secure mode for summaries. Switching it off later
does not disable keys that already exist; untick **Is active** for those you
want to stop. A user who has a webhook step but no active `automation` key (and is
not in secure mode for summaries) is told on the API keys page to ask the
administrator.

Creating a key in the admin interface writes `API Key Created` with the acting
administrator as the user and the details `key_id`, `name`, `key_prefix`,
`scopes`, `owner_id` and `created_by_admin` (never the key itself), in the same
transaction as the key: if the audit row cannot be written, no key is created
and none is displayed.

Keys that users create or revoke in their settings are recorded in the audit
log (`API Key Created`, `API Key Revoked`). Use of a key is logged as `API Upload`,
`API Read` and `API Search` events (identifiers only, no text).

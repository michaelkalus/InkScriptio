# Single sign-on (SSO)

InkScriptio can sign users in through any identity provider that speaks
**OpenID Connect**: Microsoft Entra ID, Google Workspace, Keycloak, AD FS,
Authentik, Okta and others. SSO works alongside local accounts (username and
password).

This page describes what to set up at the provider, in the `.env` file and in
**Site Settings**, how the application treats signed-in users, and how to find
problems.

## What is supported

- **One provider per installation.** The sign-in page offers one SSO button;
  several providers at once cannot be configured.
- **Any OpenID Connect provider** that publishes its configuration document at
  `<issuer>/.well-known/openid-configuration`. The application reads the
  sign-in, token and signing-key addresses from it; you do not enter them by
  hand.
- **Plain LDAP or on-premises Active Directory is not spoken directly.** Put an
  OpenID Connect provider in front of it, see
  [LDAP and on-premises Active Directory](#ldap-and-on-premises-active-directory).

## Settings in the `.env` file

The provider details are read from `.env` when the application starts.
**Restart the application after every change** (`docker compose up -d`),
otherwise the change has no effect.

| Variable | Default | Meaning |
|---|---|---|
| `OIDC_ISSUER` | empty | Issuer address of the provider, for example `https://keycloak.example.com/realms/acme`. Must match the `issuer` value in the provider's configuration document exactly. |
| `OIDC_CLIENT_ID` | empty | Client (application) ID issued by the provider. |
| `OIDC_CLIENT_SECRET` | empty | Client secret. |
| `OIDC_SCOPES` | `openid email profile` | Scopes the application asks for. Change only when a provider recipe says so (AD FS). |
| `OIDC_SIGN_ALGO` | `RS256` | Signing algorithm of the ID token. Exactly one is accepted. |
| `OIDC_GROUPS_CLAIM` | `groups` | Claim in which the provider sends groups or roles. A nested claim is written with a dot, for example `realm_access.roles`. Needed only when you restrict access by group. |
| `OIDC_EMAIL_CLAIM` | `email` | Claim holding the user's email address. For AD FS without an `email` claim, for example `upn`. |
| `OIDC_ALLOW_INSECURE_HTTP` | `false` | Allows a provider on unencrypted `http://`. For tests on your own machine only, never in production. |
| `OIDC_MAX_UNCHECKED_SECONDS` | `28800` (8 hours) | Longest time an SSO session may run without a successful check at the provider, in seconds. The lowest possible value is `4500`; a smaller value is raised to the minimum, a non-numeric one falls back to the default. See [Session checks](#session-checks-and-sign-out). |

Shortcut for **Microsoft Entra ID**. `AZURE_SSO_CLIENT_ID` and
`AZURE_SSO_CLIENT_SECRET` are used whenever the matching `OIDC_*` variable is
empty (also when `OIDC_ISSUER` is set); `AZURE_SSO_TENANT_ID` applies only
while `OIDC_ISSUER` is empty:

| Variable | Meaning |
|---|---|
| `AZURE_SSO_CLIENT_ID` | Used when `OIDC_CLIENT_ID` is empty. |
| `AZURE_SSO_CLIENT_SECRET` | Used when `OIDC_CLIENT_SECRET` is empty. |
| `AZURE_SSO_TENANT_ID` | Tenant ID (GUID), only while `OIDC_ISSUER` is empty. The application builds the issuer `https://login.microsoftonline.com/<tenant id>/v2.0` from it and also refuses tokens of another tenant (`tid` claim). |

Register exactly this **redirect URI** at the provider:

```text
https://<your-domain>/oidc/callback/
```

with the trailing slash and without a language prefix (`/cs/`, `/en/`).

The SSO button appears on the sign-in page only when all three values
(issuer, client ID, client secret) are set and `sso_enabled` is on in Site
Settings.

## Settings in Site Settings

**Administration → Site Settings → SSO (OpenID Connect)**:

| Field | Default | Meaning |
|---|---|---|
| `sso_enabled` | off | Shows the SSO button on the sign-in page. While it is off, the server refuses SSO sign-ins. |
| `sso_provider_name` | Microsoft | Text on the button: "Sign in with …". Use a name your users know (Microsoft, Google, Keycloak…). |
| `sso_auto_create_users` | on | Creates a new account on the first sign-in. When off, only people whose account is already bound to their identity (or whose binding you allowed) can sign in. |
| `sso_allowed_group_ids` (**Allowed groups**) | empty | Groups or roles allowed to sign in, as a JSON list, for example `["transcribers"]`. Enter the values **exactly as the provider sends them** (Entra ID: group Object ID; Keycloak: group name; AD FS: group name), without leading or trailing spaces; case matters. Empty list = everybody who can sign in at the provider. |
| `sso_allowed_email_domains` (**Allowed email domains**) | empty | Email domains allowed to sign in, separated by commas, for example `example.com, example.org`. Only an exact match counts: `example.com` does not admit `jan@sub.example.com`. Empty = no restriction. **Required for Google.** |

Both restrictions are checked on every sign-in and every silent session check,
not only when the account is created. When both are filled in, a user has to
meet both.

Only Google is recognised as a shared issuer for many organisations. With any
other public identity provider where anyone can register, empty **Allowed
groups** and **Allowed email domains** admit everybody who can sign in there.
In that case always fill in one of the two lists.

Keep at least one local superuser with a password (not an SSO-only account). A
wrong value in **Allowed groups** or a provider outage would otherwise lock out
every administrator, including the one who saved the value: their session
ends at the next check.

The domain field accepts plain ASCII domains only; an internationalised domain
(IDN) cannot be matched, so the form refuses it.

If you turn on `sso_enabled` while a value is missing in `.env`, the page warns
after saving and the button does not appear.

## Provider recipes

Providers rename their menus from time to time; look for the closest matching
option. In all examples replace `example.com` with your domain.

### Microsoft Entra ID

**At Microsoft** (Microsoft Entra admin center):

1. **App registrations → New registration.** Supported account types:
   **Accounts in this organizational directory only** (single tenant).
   Redirect URI: type **Web**, `https://<your-domain>/oidc/callback/`.
2. On the **Overview** page note the **Application (client) ID** and the
   **Directory (tenant) ID** (a GUID like `00000000-0000-0000-0000-000000000000`).
3. **Certificates & secrets → New client secret.** Copy the **Value**; you
   will not see it again. Note when it expires.
4. **API permissions:** delegated Microsoft Graph permissions `openid`,
   `email` and `profile`.
5. To restrict access by group:
    1. **Token configuration → Add groups claim** and choose **Groups assigned
       to the application**.
    2. **Enterprise applications → your application → Users and groups → Add
       user/group**, select the group and **Assign**. Without the assignment
       the group does not appear in the token.
    3. **Groups → your group** and copy its **Object ID**.

    **Security groups** works too (it sends the Object IDs of all of a user's
    groups), but when a user is in more than about 200 groups Entra ID leaves
    the claim out and sends only a pointer to Microsoft Graph. The application
    does not support that case: such a user is in no group as far as it can
    see and is refused. That is why **Groups assigned to the application** is
    recommended.

**In `.env`** (Entra ID shortcut), then restart:

```ini
AZURE_SSO_CLIENT_ID=<Application (client) ID>
AZURE_SSO_CLIENT_SECRET=<secret Value>
AZURE_SSO_TENANT_ID=<Directory (tenant) ID, GUID>
```

Always enter the GUID as the tenant ID, not a domain name and not `common` or
`organizations`. With any other value the issuer in the configuration document
does not match and the diagnostic reports `issuer_mismatch`.

**In Site Settings:** turn on `sso_enabled`, leave `sso_provider_name` as
`Microsoft`, and put the Object IDs into **Allowed groups**, for example
`["11111111-2222-3333-4444-555555555555"]`.

**How to verify:** run the **SSO (OpenID Connect)** diagnostic in Site
Settings (see [Diagnostics](#diagnostics)); it must be green. Then sign in from
a private browser window with **Sign in with Microsoft** using an account from
an allowed group.

### Google Workspace

**At Google** (Google Cloud console, a project owned by your organization):

1. **APIs & Services → OAuth consent screen** (now **Google Auth Platform**):
   user type **Internal**, so only people of your Google Workspace
   organization can sign in.
2. **Credentials → Create credentials → OAuth client ID**, application type
   **Web application**. Under **Authorized redirect URIs** enter
   `https://<your-domain>/oidc/callback/`.
3. Copy the **Client ID** and **Client secret**.

**In `.env`**, then restart:

```ini
OIDC_ISSUER=https://accounts.google.com
OIDC_CLIENT_ID=<Client ID>
OIDC_CLIENT_SECRET=<Client secret>
```

**In Site Settings:**

- **Allowed email domains are mandatory**, for example `example.com`. Google
  serves accounts of every organization as well as private Gmail accounts;
  without an allowed domain nobody can sign in. Saving Site Settings warns
  about it and the diagnostic fails.
- If your Google Workspace uses secondary domains, list the primary domain of
  the organization and every domain your users have addresses in.
- **Leave Allowed groups empty.** Google does not send groups in the token;
  with groups filled in nobody would get through.
- Set `sso_provider_name` to `Google`.

The application accepts Google's email address only when Google marks it as
verified (`email_verified`), and refuses the sign-in when the token has no
`hd` claim (the Google Workspace domain of the organization) or when `hd` is
not among the allowed domains. Private Gmail accounts have no `hd` claim, so
they do not get through.

**How to verify:** the **SSO (OpenID Connect)** diagnostic must be green (it
also shows the number of allowed domains). Then sign in from a private window
with an account of your domain, and as a check with a private Gmail account,
which must be refused.

### Keycloak

**In Keycloak** (admin console, your own realm, not `master`):

1. **Clients → Create client.** Client type **OpenID Connect**, Client ID for
   example `inkscriptio`.
2. **Capability config:** **Client authentication** on, **Standard flow** on,
   the other flows off.
3. **Login settings:** **Valid redirect URIs**
   `https://<your-domain>/oidc/callback/`; if you want to use sign-out at the
   provider, also **Valid post logout redirect URIs**
   `https://<your-domain>/en/accounts/login/` (see [Sign-out](#sign-out)).
4. On the **Credentials** tab copy the **Client secret**.
5. Groups in the token: **Clients → inkscriptio → Client scopes →
   inkscriptio-dedicated → Configure a new mapper → Group Membership**. Name
   and **Token Claim Name** `groups`, **Full group path off**, **Add to ID
   token** on. Allowed groups then hold group names, for example
   `["transcribers"]`. (With the full path on, the value would be
   `/transcribers` and has to be entered that way.) This group mapper setup
   is verified by the automated test against Keycloak 26.8.

    Instead of groups you can use realm roles: set
    `OIDC_GROUPS_CLAIM=realm_access.roles` in `.env` and turn on **Add to ID
    token** in **Client scopes → roles → Mappers → realm roles**. Allowed
    groups then hold role names. The roles variant was not verified against
    a live Keycloak installation; the SSO diagnostic and a test sign-in show
    whether the roles arrive in the token.

6. Users need an email address in Keycloak marked as verified (**Email
   verified**). Keycloak sends `email_verified`; the application does not use
   an unverified address, so no new account is created and allowed domains do
   not match.

**In `.env`**, then restart:

```ini
OIDC_ISSUER=https://keycloak.example.com/realms/<realm>
OIDC_CLIENT_ID=inkscriptio
OIDC_CLIENT_SECRET=<Client secret>
```

**In Site Settings:** turn on `sso_enabled`, set `sso_provider_name` for
example to `Keycloak`, and fill in Allowed groups if needed.

**How to verify:** the **SSO (OpenID Connect)** diagnostic must be green. Then
sign in from a private window as a user of an allowed group, and as a check as
a user outside it, who must be refused.

### AD FS

Applies to AD FS 2016 and later.

!!! note "Not verified"
    This recipe was not tried against a live AD FS installation. The SSO
    diagnostic and a test sign-in show whether sign-in works and the groups
    arrive.

**In AD FS Management:**

1. **Application Groups → Add Application Group**, template **Server
   application accessing a web API**.
2. **Server application:** copy the **Client Identifier** and add the
   **Redirect URI** `https://<your-domain>/oidc/callback/`.
3. **Configure Application Credentials:** **Generate a shared secret** and
   copy it.
4. **Configure Web API:** enter the same Client Identifier as in step 2 as the
   **Identifier**. Choose an access control policy, for example permit only a
   given group.
5. **Configure Application Permissions:** tick `openid`, `email`, `profile`
   and `allatclaims`. The `allatclaims` scope makes AD FS put the claims of
   the rules below into the ID token. This step, too, was not verified
   against a live AD FS installation; the SSO diagnostic and a test sign-in
   show whether the groups arrive.
6. In the Web API properties, **Issuance Transform Rules → Add Rule → Send LDAP
   Attributes as Claims**, attribute store **Active Directory**:
    - `E-Mail-Addresses` → type `email` as the outgoing claim type,
    - `User-Principal-Name` → `upn`,
    - `Token-Groups - Unqualified Names` → type `groups`.

**In `.env`**, then restart:

```ini
OIDC_ISSUER=https://adfs.example.com/adfs
OIDC_CLIENT_ID=<Client Identifier>
OIDC_CLIENT_SECRET=<shared secret>
OIDC_SCOPES=openid email profile allatclaims
# only when AD FS sends no email claim:
# OIDC_EMAIL_CLAIM=upn
```

With `OIDC_EMAIL_CLAIM=upn` the user's UPN is used as the email address; it
should therefore match their email, otherwise allowed domains and binding of
existing accounts do not match.

**In Site Settings:** turn on `sso_enabled`; enter the group names in Allowed
groups as the `Token-Groups - Unqualified Names` rule sends them (for example
`["Transcribers"]`, case matters).

**How to verify:** the **SSO (OpenID Connect)** diagnostic must be green. Then
sign in from a private window with a domain account of an allowed group.

### Other providers (Authentik, Okta…)

The steps are always the same:

1. At the provider create a **confidential web application** with the
   **authorization code** flow and the redirect URI
   `https://<your-domain>/oidc/callback/`.
2. Copy the issuer address, client ID and secret. The issuer looks for
   example like this: Authentik
   `https://authentik.example.com/application/o/<application>/`, Okta
   `https://example.okta.com/oauth2/default`.
3. To restrict access by group, configure the provider to put groups into the
   **ID token** (claim `groups`, or another name that you then set in
   `OIDC_GROUPS_CLAIM`).
4. Fill in `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, restart and
   turn on `sso_enabled` in Site Settings.

**How to verify:** the **SSO (OpenID Connect)** diagnostic, then a test
sign-in.

## LDAP and on-premises Active Directory

The application does not connect to LDAP or to an Active Directory domain
controller directly. If your users live only in an on-premises directory, put
an OpenID Connect provider in front of it and connect the application to that:

- **Keycloak** with LDAP user federation (**User federation → Add LDAP
  provider**), then the [Keycloak](#keycloak) recipe;
- **AD FS** on top of Active Directory, the [AD FS](#ad-fs) recipe;
- or **Authentik** with an LDAP source.

## Upgrading from an earlier version (Entra ID)

Installations that already sign in through Entra ID **need no change in
`.env`**: the `AZURE_SSO_CLIENT_ID`, `AZURE_SSO_CLIENT_SECRET` and
`AZURE_SSO_TENANT_ID` variables keep working and the redirect URI stays the
same.

After the upgrade check:

1. `AZURE_SSO_TENANT_ID` is the **tenant GUID**. If it holds a domain name
   (for example `example.onmicrosoft.com`), replace it with the GUID from the
   Overview page and restart; otherwise the diagnostic reports
   `issuer_mismatch` and nobody can sign in.
2. The server still has outbound HTTPS to `login.microsoftonline.com` (the
   configuration document and signing keys are fetched from there).
3. Run the **SSO (OpenID Connect)** diagnostic in Site Settings; it must be
   green.
4. Sign in once with an existing SSO account.

Have the password of a local superuser at hand during the upgrade, in case
SSO sign-in does not work right away.

Users signed in during the upgrade stay signed in. The new **Allowed email
domains** field is empty, i.e. no restriction, so behaviour does not change
until you fill it in.

A stored **Allowed groups** list that contains a blank entry now refuses every
sign-in. The SSO diagnostic reports it; run it right after the upgrade.

First name, last name and email of an account are now taken from the ID token
first, and from the userinfo endpoint only where the ID token lacks them
(before, the userinfo answer took precedence). Where the two differ, the
account's email (stored in lower case) and name change once, at the user's
first sign-in or silent check after the upgrade. The username does not change.

What changes for users: a silent check that the provider refuses now ends the
session (it used to keep running), and a session that has not passed a check
for a long time ends after `OIDC_MAX_UNCHECKED_SECONDS`. See
[Session checks and sign-out](#session-checks-and-sign-out).

## Accounts and binding

- An account is bound to the **identity at the provider** (issuer and subject
  `sub` of the ID token), **not to the email address**. A changed email at the
  provider does not create a new account, and the same email under another
  identity does not open somebody else's account. Bound identities are listed
  under **SSO Identities** in the administration.
- A new account is created on the first sign-in when `sso_auto_create_users`
  is on. Username and email are the address from the `OIDC_EMAIL_CLAIM` claim;
  without a usable address no account is created.
- **An existing account with the same email** (for example a local account) is
  **not bound automatically** on the first SSO sign-in. An administrator has to
  allow it once: the user's page → **Profile & Settings → Admin Controls** →
  tick **`sso_link_allowed`** → save. The next SSO sign-in with that address
  binds the account and the switch turns itself off. Details in
  [Users](users.md#binding-an-existing-account-to-sso).
- First name, last name and email of the account are updated from the provider
  on every sign-in.
- Deactivating an account in the administration ends its running SSO sessions
  as well, immediately.

## Session checks and sign-out

### Session checks

- The application silently re-checks a signed-in SSO user at the provider
  every **15 minutes**, on a normal page load. The user sees nothing; the
  browser briefly bounces to the provider and back.
- When the provider refuses the check (the user was blocked, removed from an
  allowed group, or their session at the provider ended), the application
  **signs the user out**. It also signs them out when the check comes back as a
  different user than the one signed in.
- When the provider is **unreachable** from the application server, the
  session is kept and the check is retried after a minute, but for at most
  **60 minutes** since the last successful check; then the user is signed out.
  (When the provider is down for the browser as well, the check ends on the
  provider's error page; the application works again as soon as the provider
  is back.)
- **Cap `OIDC_MAX_UNCHECKED_SECONDS`** (default 8 hours): a session that has
  had no successful check for that long is no longer served. A plain page load
  goes through the silent check first; any other request (saving an edit,
  uploading a recording, background requests) ends the session and the user
  has to sign in again; a new live-transcription connection is refused. The cap
  matters mainly for a tab that only saves in the background and never loads a
  page, and for long live recordings.

What this means in practice:

- Removing a user at the provider takes effect **within 15 minutes** for
  someone browsing the application, and **at the latest after the cap**
  (default 8 hours) for a tab that never loads a page.
- **Do not lower the cap below the length of the longest recording you
  expect.** Live recording does not load pages; when a recording runs longer
  than the cap, its upload after the recording is refused and the user is
  signed out. The recording page then offers the recording for download, so
  it can be uploaded after signing in again.
- Immediate removal of access is done by deactivating the account in the
  administration. Removing a user at the provider does not revoke API keys
  they created; read keys stop working after `api_read_sign_in_max_age_days`,
  see [Site Settings](site-settings.md).

What removing a user at the provider does **not** end:

- The password of a local account that was bound to SSO keeps working.
  Deactivate the account, or set an unusable password for it.
- A live-transcription connection that is already open runs until it closes;
  only a new connection is checked.
- If the SSO variables (`OIDC_*`, or `AZURE_SSO_*`) are removed from `.env`,
  existing SSO sessions are no longer checked at all and last until the normal
  session expiry.

### Offboarding a user

Blocking the account at the provider is not enough on its own: an open tab
that never loads a page can keep working up to the cap (8 hours by default).
When a user leaves, do both:

1. Block or remove the account at the provider.
2. Right after that, **deactivate the account in InkScriptio** (untick
   **Active**, see [Users](users.md#deactivating-and-deleting-an-account)).
   Deactivation is immediate: a running session stops working with the next
   request, and the local password and all API keys of the account stop
   working too.

The only thing deactivation does not interrupt is a live-transcription
connection that is already open; it runs until it closes, but its recording
is no longer saved.

### Sign-out

- **Sign out** in the application menu ends only the InkScriptio session. The
  session at the provider continues, so the next click on the SSO button signs
  the user in without a password.
- The application also has the address `/oidc/logout/` (a POST request),
  which after signing out sends the browser to the provider, if it publishes
  an `end_session_endpoint`, to end the session there too. The application
  menu does not link to it. To use it, register exactly this post-logout
  redirect URI at the provider:

    ```text
    https://<your-domain>/en/accounts/login/
    ```

    The address is always in the site's default language (`en`), whatever the
    user's language, so a single registration is enough. Some providers ask
    the user to confirm the sign-out.

## Whose email address the application trusts

Allowed domains and binding an existing account rely on the email address in
the token, so where it comes from matters:

- **Google:** the address counts only when Google marks it as verified
  (`email_verified` is true). Always set allowed domains; without them nobody
  can sign in (saving Site Settings warns, the diagnostic fails, the server
  refuses the sign-in).
- **Entra ID and AD FS** do not send `email_verified`. The address is trusted
  because your tenant or directory controls it. So always use a **tenant-specific
  issuer** (`https://login.microsoftonline.com/<GUID>/v2.0`), never a shared
  issuer for several organizations. Restrict guest accounts, and accounts that
  can set their own address, with groups.
- **Other providers** (Keycloak…): when the provider sends `email_verified`
  as false, the application does not use the address. When the flag is
  missing, the address is trusted. When `OIDC_EMAIL_CLAIM` is a claim other
  than `email` (for example `upn`), it is used without a verification check.

SSO sign-in is protected by a limit of 30 attempts per minute from one IP
address (the `/oidc/authenticate/` address).

## Supported protocol details

- **Authorization code flow with PKCE.**
- Client authentication with `client_secret_post`; `client_secret_basic` only
  when the provider offers that one and not the other.
- The ID token must be signed with `OIDC_SIGN_ALGO` (default `RS256`) by a key
  from the provider's JWKS. The application checks the issuer, the subject,
  the expiry (with 60 s leeway) and the audience: the token must be issued
  **for this client only** (a single `aud` value).
- The userinfo endpoint is used only when the provider publishes one, and only
  for the same subject; ID token claims take precedence.
- The configuration document is fetched without following redirects, with a
  5 s timeout, kept for an hour, and during a provider outage the last known
  copy (at most 24 hours old) is used. Every address in it must be `https://`.
- An authorization endpoint with a query string (`?…`) is not supported.

## Diagnostics

**Site Settings → System Diagnostics** has the **SSO (OpenID Connect)** test,
which runs by itself when the page opens. It always fetches a fresh
configuration document and checks:

- that `OIDC_ISSUER`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` are set (or
  the Entra ID shortcut);
- the configuration document (a failure is reported with a code, see the table
  below);
- the JWKS signing keys: the endpoint must answer and contain at least one
  key;
- that the stored Allowed groups and domains are not malformed;
- that at least one allowed domain is set for Google.

A successful test lists the provider, the number of keys, whether the provider
offers userinfo and sign-out, and the number of allowed groups and domains
("all" = no restriction). A failed test does not affect real sign-ins.

## Audit records

A refused user always sees only a general message. Look for the reason under
**Audit Events** in the administration. The records hold only the provider
host and a fixed reason code, never token content or error text.

**SSO Login Failed** (`reason` field):

| Reason | What happened |
|---|---|
| `discovery_unavailable` | The provider's configuration document could not be loaded or is invalid. Run the diagnostic. A session whose check is due also ends with this reason when the document has been unavailable for more than 60 minutes since the last successful check. |
| `provider_http_error` | The provider did not answer, answered with a server error (5xx), throttled requests (429), or sent an answer that is not JSON (for example a maintenance page). An outage, not a refusal. |
| `token_invalid` | The provider refused the code exchange (wrong or expired secret, invalid code), or the ID token failed a check (signature, issuer, audience, expiry, a different subject in userinfo). The application log names the failed check (`check=aud`, `iss`, `sub`, `azp`, `exp`, `userinfo`). |
| `not_allowed` | Sign-in at the provider worked but the application did not let the user in: not in an allowed group or domain, no usable email, account deactivated, account creation switched off, or an existing account could not be bound. The exact reason is in the application log (see below) or in an **SSO Link Refused** record. |
| `subject_changed` | A silent session check came back as a different user than the one signed in (somebody else signed in at the provider in that browser). The session was ended. |
| `session_expired` | The session was ended because it passed the `OIDC_MAX_UNCHECKED_SECONDS` cap without a successful check. |

**SSO Link Refused** (the identity was not bound to an account):

| Reason | What happened |
|---|---|
| `no_email` | The token has no usable (for Google: verified) email address. |
| `link_not_allowed` | An account with this address exists but binding was not allowed (`sso_link_allowed`), or the account is deactivated. |
| `ambiguous_email` | Two or more accounts have this address. |
| `username_taken` | Another account uses this address as its username. |

Other events: **SSO Login Success** (with the account's email), **SSO Identity
Linked** (an account was bound to an identity).

For `not_allowed`, the application log (`inkscriptio.log`) has a warning
`SSO sign-in refused: <reason>` (with account creation switched off:
`SSO auto-create disabled, new user refused`):

| Reason in the log | What happened |
|---|---|
| `group_not_allowed` | None of the user's groups is in Allowed groups. |
| `domain_not_allowed` | The email domain is not in Allowed domains (or the email is missing or unverified). |
| `hd_not_allowed` | Google: the `hd` claim is missing (private account) or not among the allowed domains. |
| `shared_issuer_needs_domain` | Google without a single allowed domain. |
| `policy_invalid` | The stored Allowed groups or domains are malformed; nobody can sign in until you fix them. |
| `SSO is disabled in Site Settings` | The `sso_enabled` switch is off. |
| `ID token of another tenant` | Entra ID: a token of another tenant than `AZURE_SSO_TENANT_ID`. |
| `SSO auto-create disabled, new user refused` | The user has no account and `sso_auto_create_users` is off. |
| `inactive account` | The account is deactivated. |
| `ID token without issuer or subject` | The ID token has no issuer (`iss`) or subject (`sub`). |

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| The SSO button is missing on the sign-in page | `OIDC_ISSUER`, `OIDC_CLIENT_ID` or `OIDC_CLIENT_SECRET` (or `AZURE_SSO_*`) is missing, the application was not restarted, or `sso_enabled` is off. |
| The provider reports a redirect URI mismatch (Microsoft: `AADSTS50011`) | The provider must have exactly `https://<your-domain>/oidc/callback/`, with the trailing slash. |
| Diagnostic: `not_configured` | `OIDC_ISSUER` is not a valid address (missing `https://` or host name). |
| Diagnostic: `unreachable` | The server cannot reach `<issuer>/.well-known/openid-configuration`, or that address does not answer with status 200 (redirects are not followed). Check the issuer address, DNS, firewall and outbound HTTPS from the server. |
| Diagnostic: `invalid_document` | The document is not a valid OpenID Connect configuration document: a required address is missing, an address is invalid, or the authorization endpoint has a query string. |
| Diagnostic: `issuer_mismatch` | The `issuer` value in the document differs from `OIDC_ISSUER`. Copy it exactly from the document. Entra ID: `AZURE_SSO_TENANT_ID` must be the GUID, not a domain name or `common`. |
| Diagnostic: `insecure_endpoint` | The issuer or an address in the document uses `http://`. Production requires HTTPS. |
| Diagnostic: JWKS without keys or unreachable | The provider publishes no signing keys, or the server cannot reach them. |
| "SSO sign-in failed due to a configuration error" | The audit log has `discovery_unavailable` or `provider_http_error`: the provider is unreachable or misconfigured. Run the diagnostic. |
| A user is refused with the general message | Check the audit log and the application log (tables above). Most often the groups are missing from the token (Entra ID: group not assigned; Keycloak: mapper without **Add to ID token**), a group is entered differently from what the provider sends, or the email in the token is missing or unverified. |
| Entra ID: `no_email` in the audit log | The user has no email in Entra ID, or the token does not contain it. Add the optional claim `email` for the ID token under **Token configuration**. |
| `token_invalid` right after signing in at the provider | Wrong or expired secret, a token issued for several audiences, a signing algorithm other than `OIDC_SIGN_ALGO`, or a wrong server clock. |
| Users are signed out in the middle of their work | The provider refused the silent check (for example their provider session ended), the provider was unreachable for more than 60 minutes, or the session passed `OIDC_MAX_UNCHECKED_SECONDS`. Look for `session_expired` and `subject_changed` in the audit log. |
| Error page 429 when signing in | More than 30 SSO sign-in attempts per minute from one IP address. Behind a reverse proxy, make sure the application sees the real client addresses. |

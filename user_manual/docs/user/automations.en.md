# Automations

An automation does the routine work after a transcription completes: it creates a summary with a template you choose and can email it to you. It suits recordings you always handle the same way — for example, every meeting should end up as a short summary in your inbox. Of the summary modes only Cloud needs a recent sign-in to the web application (the email with the summary does too).

Every automation has three parts:

1. **What starts it** — a completed transcription, or another of your automations completing.
2. **Under which conditions** — only transcriptions with certain tags or from a certain source; without conditions it runs for every transcription.
3. **Actions** — one to five steps that run in the given order.

Automations are your own: they work only with your transcriptions and other users do not see them.

!!! info "Availability"
    An administrator has to switch automations on. While they are off, the page says so in a yellow banner: automations do not run and cannot be created, edited or enabled (you can still delete them). Sending by email and calling webhooks are allowed by the administrator separately.

## Where to find automations

Go to **Settings → Automations** (*Tools* group in the side menu).

![List of automations](../assets/screenshots/automations.en.png)

For each automation the list shows:

- the name and the state **On** / **Off**,
- a short description — what starts it, the conditions and the steps, separated by arrows,
- **Last run** — how it ended and when,
- the buttons **Disable** / **Enable**, **Edit** and **Delete**.

Until you create an automation the list is empty:

![Empty list of automations](../assets/screenshots/automations-empty.en.png)

## Creating an automation

1. Click **New automation**.
2. Enter a **Name** that you will recognize in the list and in the email. Leave **Enabled** checked if it should start working right away.
3. In the **What starts the automation** card keep **Transcription completed**.
4. In the **Under which conditions** card fill in **Tags** or check a **Source** if it should not run for every transcription.
5. In the **Action** card choose the **Action type**. Add another action with **Add step**; remove one you do not need with **Remove**.
6. Click **Save automation**.

![Editing an automation](../assets/screenshots/automation-edit.en.png)

The automation in the picture starts after every transcription tagged `meeting` completes, creates a summary with a template and sends it by email.

## What starts the automation

- **Transcription completed** — the automation starts as soon as a transcription completes. This covers an uploaded file, a download from a URL, a live recording and a recording sent through the API.
- **Another automation completed** — the automation follows another of your automations and runs on the same transcription after that one finished successfully. You pick it from a list; the option is available once you have at least one other automation. Automations can be chained at most three levels deep and cannot start each other in a loop.

## Conditions

**Tags** — enter one or more tags separated by commas (at most 20). **Match** decides whether **Any of the tags** is enough or the transcription must have **All of the tags**. An empty field means tags do not matter.

Conditions are evaluated at the moment the transcription completes. Add the tag when you upload the file, start a live recording or create a transcription on the Files page. A tag added to a finished transcription does not start the automation.

**Source** — check where the recording comes from: **File Upload**, **URL Download**, **Live Recording**, **Device / API**. Nothing checked means any source.

When you set both tags and a source, the transcription has to match both.

## Actions

An automation can have at most five actions. They run from top to bottom and the next one starts only after the previous one has finished.

### Create summary

Creates a summary of the transcription, the same one you would generate by hand on the transcription detail.

- **Template** — decides what the summary contains. You can choose from the global templates and your own; see [AI summaries](summaries.md#summary-templates).
- **Processing** — where the summary is created:
    - **Automatic** — the application chooses by what is available and allowed on the server.
    - **Local (Ollama)** — a model on your server creates the summary; the transcript text does not leave the server.
    - **Cloud** — the transcript text is sent to a provider (Claude). The option is available only when the administrator has enabled cloud summarization; otherwise the reason is shown next to it.

You find the finished summary on the transcription detail, in the **Summary** tab, with the note **Created by automation** and the name of the automation.

### Send notification by email

Sends a short notice to the email address in your profile saying that the automation has finished, with a link to the transcription and to the automations. The email contains **no** text, file name, automation name or template name. It suits you when you want to know the result is ready but do not want content sent by mail. It does not need a summary.

Tip: put this action **first**. It is then sent even when a later step fails, and it does not wait for the summary. It is then sent before the later steps run, so it does not confirm that they succeeded.

### Send summary by email

Sends the nearest preceding summary to the email address in your profile. The recipient cannot be changed — an automation never sends anything to anyone else.

That is why a **Create summary** action has to come before it (in the same automation, or in the automation this one follows). Without it the application does not save the automation.

The action is available only when the administrator has allowed emailing automation results (channel **Email with summary**; the notice without content has its own channel, **Email notification (no content)**, allowed separately), email works on the server and your account has an email address. Otherwise the reason is shown next to it.

### Call webhook

Sends a short signal to one of your [webhook endpoints](#webhook-endpoints), for example a scenario in Make, Zapier or Power Automate. The signal contains **no** text, file name, automation name or summary: only identifiers and the API paths where your scenario reads the transcription with your API key (see [Picking up the data](#picking-up-the-data)). It does not need a summary; when a **Create summary** action comes before it, the signal names the summary's id.

- **Endpoint** — choose one of your endpoints. The list shows the name and the host only.
- The action is available only when the administrator has allowed webhooks (channel **Webhook (signal only)** and a list of allowed hosts) and you have at least one endpoint. Otherwise the reason is shown next to it.
- With secure mode for summaries switched on the signal still goes out, but reading the transcription with an API key is refused; the editor shows a note.

### When outgoing steps are skipped

The email with the summary, a webhook signal and a cloud summary started by an automation need you to have signed in to the web application within the limit set by the administrator (default 30 days). If you have not:

- **The email with the summary** is not sent and the step ends with a message that you need to sign in again. A skipped step is **not delivered later**, not even after you sign in; this only affects later runs. It counts toward the single notice below.
- **The webhook signal** is not sent either, not even later, and counts toward the same notice.
- **A summary in Cloud mode**: the step fails and the summary is not made later. The check is repeated right before the text is sent to the provider. It counts toward the single notice below.
- **A summary in Automatic mode** is made by the local model. Nothing is skipped and no notice is sent. The local model is chosen when the step starts; a cloud summary that was already queued when the limit passed fails at send time and counts toward the notice.
- You get **one** email notice (without content) for each period without a sign-in; after you sign in the automations work again and another notice comes only when the limit is exceeded again. One notice is sent per sign-in period; if that one email cannot be delivered it is not repeated. The notice is not sent while email notifications are switched off on the server.

## Webhook endpoints { #webhook-endpoints }

A webhook endpoint is the address a service such as Make, Zapier or Power Automate gives you for a scenario ("Custom webhook", "When an HTTP request is received"). You find the endpoints under **Settings → Webhook endpoints** (below **Automations** in the side menu; the item appears once the administrator has allowed webhooks).

1. Enter a **Name** you will recognize, paste the **Webhook address (URL)** and click **Add endpoint**.
2. The page shows the **signing secret**. Copy it now: it is shown **only once**; the application keeps it encrypted to sign the signals and never displays it again. You need it only if your scenario verifies the signature (optional, see below). If you lose it, delete the endpoint and add it again.
3. Click **Send test**. The application sends a test signal (`"event": "ping"`) with the same checks as a real step and tells you the result: delivered, the HTTP status the receiver answered, or a fixed reason (time-out, connection refused, the host resolves to an internal address...). A test is never counted as a delivery. You can send at most 5 tests per minute.

What you need to know:

- **The address is shown only when you type it in.** It often contains a secret of the service (Power Automate puts a signature into the query string), so the application stores it encrypted and afterwards shows only the host name: in the list, in the editor and in the audit log. To change an address, delete the endpoint and add it again.
- **Only hosts the administrator allowed** can be used (the list of allowed hosts is shown below the form). The address must start with `https://`, must not contain a user name, password, a port other than 443 or a `#` part. A refused address is not shown back on the page.
- You can have at most **10** endpoints.
- The list shows for each endpoint when the latest real signal was sent and how it ended (**Delivered**, **Failed** with the HTTP status, **Unknown** when the outcome could not be confirmed) and how many automations use it.
- **Deleting** an endpoint disables the automations that use it; they show **Cannot run** until you choose another endpoint and enable them again.
- When the administrator later removes the host from the allowed list or switches webhooks off, nothing is deleted, but the step fails with a fixed reason until it is allowed again.

## Picking up the data { #picking-up-the-data }

### What the signal contains { #what-the-signal-contains }

The step sends `POST` with a JSON body like this:

```json
{
  "event": "transcription.ready",
  "delivery_id": "0b6f9c1e-...",
  "sent_at": "2026-12-15T19:20:11Z",
  "automation_id": "7c1e...",
  "run_id": "a94d...",
  "transcription": {
    "id": "5f0c...",
    "path": "/api/v1/transcriptions/5f0c...",
    "content_path": "/api/v1/transcriptions/5f0c.../content"
  },
  "summary": {"id": "e2aa..."},
  "transcript_incomplete": false,
  "readable_until": "2026-12-22T19:20:11Z"
}
```

- `summary` is `null` when no summary comes before the step.
- `transcript_incomplete` is `true` when a part of a long recording could not be transcribed.
- The paths are **relative**: your scenario joins them to the address of your Inkscriptio server, which you type into the scenario yourself (for example `https://inkscriptio.example.com`). The signal never carries the server's address, so the API key is only sent where you decided.
- `readable_until` is 7 days after the signal. Until then the scenario reads the transcription with an `automation` key (see below); after that the key gets `404` for it. A new signal for the same transcription opens a new 7-day window.

Headers: `Content-Type: application/json`, `User-Agent: Inkscriptio-Webhook`, `X-Inkscriptio-Event` (`transcription.ready`, or `ping` for a test), `X-Inkscriptio-Delivery` (the same `delivery_id`) and `X-Inkscriptio-Signature`.

### Delivery and repeats

- One step tries at most **3 times** (waiting a few seconds in between) when the connection fails, the receiver does not answer within 10 seconds, or it answers `429` or `5xx`. Any `2xx` answer counts as delivered; any other status (including a redirect, which is never followed) ends the step as failed.
- The step itself runs at most once. A receiver can still get the same signal twice (for example when its answer was lost), so **keep the `delivery_id` and ignore a signal you already processed**.
- Answer quickly with `200`; do the work after answering.

### Reading the transcription

The scenario reads the data through the [API](api.md) with an API key of yours with the permission **Read transcriptions announced by a webhook** (an `automation` key, see [API access](api.md#automation-key)). Such a key reads only the detail and the content of your own transcriptions that a signal announced, and only until `readable_until`; it cannot list or search your transcriptions, and nothing else. If the key leaks, it reveals much less than a key with the **Read transcriptions** permission.

- **Where to get it:** usually from your administrator, who creates the key in your name and hands it over to you. When the administrator allows users to create such keys, you create it yourself in **Settings → API keys**. Users in secure mode for summaries are not offered it. Either way the key is listed in your **Settings → API keys** and you can revoke it there. While one of your automations calls a webhook and you have no such key (and are not in secure mode for summaries), the API keys page tells you to ask the administrator.
- The API has to be switched on by the administrator.

```bash
curl -H "Authorization: Bearer $KEY" "https://inkscriptio.example.com/api/v1/transcriptions/5f0c..."
curl -H "Authorization: Bearer $KEY" "https://inkscriptio.example.com/api/v1/transcriptions/5f0c.../content?format=text"
```

The first request returns the detail including the latest summary, the second the text (see [Transcription content](api.md#transcription-content) for formats and paging). Both show the transcription as it is when the scenario asks, not a copy from the time of the signal. The usual rules of the read API apply: secure mode for summaries refuses reading, and reading needs a recent sign-in to the web application. Both requests are also refused (`403 automation disabled`) while the administrator has automations or webhooks switched off; `/api/v1/me` keeps answering. `404` means that the transcription was not announced to you, its 7 days are over, or it was deleted. Keep the key in the scenario's secure storage (a connection or a secret variable), not in plain text.

### Example: Make

1. In Make create a scenario starting with **Webhooks → Custom webhook**, add a webhook and copy its address.
2. In Inkscriptio add it as an endpoint and click **Send test** to check the connection (and the signature, if you verify it). The test signal carries only `event`, `delivery_id` and `sent_at`, so Make cannot learn the structure of a real signal from it. Set the data structure of the webhook from the `transcription.ready` sample in [What the signal contains](#what-the-signal-contains) (paste it as the JSON sample when you add the data structure), or let Make learn it from a real run (**Redetermine data structure**, then let the automation run once).
3. Add a filter `event` = `transcription.ready` (the test signal has `ping`).
4. Optionally keep `delivery_id` in a **Data store** and stop when it is already there.
5. Add **HTTP → Make a request**: method `GET`, URL = your server address followed by `transcription.content_path` and `?format=text`, header `Authorization` = `Bearer <your key>`.
6. Continue with the text as you need (a document, a message, a task...).

### Example: Power Automate

1. Create a flow with the trigger **When an HTTP request is received** (who can trigger: anyone). After saving, copy the generated address and add it in Inkscriptio as an endpoint. The administrator has to allow its host (for example `*.logic.azure.com`).
2. Click **Send test** to check the connection (and the signature, if you verify it). The test signal carries only `event`, `delivery_id` and `sent_at`, so do not generate the schema from it: in the trigger choose **Use sample payload to generate schema** and paste the `transcription.ready` sample from [What the signal contains](#what-the-signal-contains), or use the body of a real run (the flow's run history).
3. Add a **Condition** `event` is equal to `transcription.ready`.
4. Add the **HTTP** action: method `GET`, URI = your server address followed by `content_path` and `?format=text`, header `Authorization: Bearer <your key>`.

### Verifying the signature (optional)

The address of the endpoint is itself a secret, so a simple scenario works without verification. When your receiver can compute an HMAC (an n8n Code node, an Azure Function, your own service), verify that the signal really comes from your Inkscriptio:

`X-Inkscriptio-Signature: t=<unix seconds>,v1=<hex>`, where `<hex>` is HMAC-SHA256 with the signing secret as the key over the text `<t>.<raw body>` (the timestamp, a dot and the body bytes exactly as received).

```python
import hashlib, hmac, time

def verify(secret: str, header: str, body: bytes, tolerance=300) -> bool:
    parts = dict(item.split("=", 1) for item in header.split(","))
    t = int(parts["t"])
    if abs(time.time() - t) > tolerance:          # older than 5 minutes: reject
        return False
    expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"])
```

Compare in constant time, reject a timestamp more than 5 minutes off, and take the event and the ids from the verified body, not from the headers.

## Recent runs

Below the form for editing an automation there is an overview called **Recent runs**. For each run you see how it ended, when it started and which transcription it belongs to (the link opens the transcription detail). A failed run shows the step and the reason.

- Each automation runs at most once for one transcription.
- When a step fails, the automation ends and the remaining steps do not run. The transcription itself is not affected — it stays completed and you can generate a summary by hand.
- When a part of a long recording could not be transcribed, the automation still runs. The overview marks such a run as made on an incomplete transcript and the summary email carries a warning.

The most common reasons for a failure:

| Reason | What to do |
|---|---|
| Hourly limit of automated summaries reached | The administrator limits how many summaries your automations may create per hour. Generate the summary by hand, or wait. |
| The summary template was deleted | Open the automation and choose another template. |
| The transcription has no text to summarize | The recording had no recognizable speech; there is nothing to summarize. |
| Cloud summarization is not enabled | Change **Processing** to **Automatic** or **Local (Ollama)**. |
| The email could not be delivered | Check the address in your profile; if it is correct, contact the administrator. |
| The webhook could not be delivered | Send a test from **Settings → Webhook endpoints**; check that the scenario is switched on and answers with `2xx`. |
| The webhook address is not allowed | The administrator removed the host from the allowed list; contact them or use another endpoint. |
| The endpoint must be created again | The server's secret key changed; delete the endpoint, add it again and update the scenario with the new secret. |
| The scenario gets `404` when reading | The transcription was not announced by a signal to the key's owner, `readable_until` has passed, or the transcription was deleted. A key of another user never reads your transcriptions. |
| The scenario gets `403` | `automation disabled`: the administrator switched automations or webhooks off. `insufficient scope`: the key is not an `automation` (or `read`) key, or the scenario calls the list or search, which an `automation` key cannot use. `secure mode` / `sign in again`: see [API access](api.md). |

## Editing, disabling and deleting

- **Edit** — changes apply to future runs only. A run that has already started finishes with the original settings.
- **Disable** / **Enable** — a disabled automation stays saved together with its history; it just does not run.
- **Delete** — removes the automation including its run history. Summaries it created stay with the transcriptions.

An automation is disabled automatically when you delete the template or the webhook endpoint it uses. The list then shows **Cannot run** with the reason; open the automation, fix the settings and enable it again.

A tag used by the condition of an automation is not deleted even when you remove it from the last transcription (see [Tags](tags.md#automatic-deletion-of-tags)).

## Limits

| Limit | Value |
|---|---|
| Automations per user | 10 |
| Webhook endpoints per user | 10 |
| Tries of one webhook step | 3 |
| Test signals per minute | 5 |
| Actions in one automation | 5 |
| Tags in a condition | 20 |
| Chaining levels | 3 |
| Summaries created by automations per hour | set by the administrator (20 by default) |

## Privacy

An automation does nothing you could not do by hand. The same rules apply as for a manual summary: when secure mode is on or cloud summarization is not enabled, the summary is always created locally. The summary email goes only to your own address, only when the administrator has allowed it, and only when you have signed in to the web application within the limit. A webhook tells the listed host only that a transcription of yours is ready and when; the content stays on the server until your scenario reads it with your API key. See [Security and privacy](privacy.md) for details.

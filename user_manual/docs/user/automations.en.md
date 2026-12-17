# Automations

An automation does the routine work after a transcription completes: it creates a summary with a template you choose and can email it to you. It suits recordings you always handle the same way — for example, every meeting should end up as a short summary in your inbox. Of the summary modes only Cloud needs a recent sign-in to the web application (the email with the summary does too).

Every automation has three parts:

1. **What starts it** — a completed transcription, or another of your automations completing.
2. **Under which conditions** — only transcriptions with certain tags or from a certain source; without conditions it runs for every transcription.
3. **Actions** — one to five steps that run in the given order.

Automations are your own: they work only with your transcriptions and other users do not see them.

!!! info "Availability"
    An administrator has to switch automations on. While they are off, the page says so in a yellow banner: automations do not run and cannot be created, edited or enabled (you can still delete them). Sending by email is allowed by the administrator separately.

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

### When outgoing steps are skipped

The email with the summary and a cloud summary started by an automation need you to have signed in to the web application within the limit set by the administrator (default 30 days). If you have not:

- **The email with the summary** is not sent and the step ends with a message that you need to sign in again. A skipped step is **not delivered later**, not even after you sign in; this only affects later runs. It counts toward the single notice below.
- **A summary in Cloud mode**: the step fails and the summary is not made later. The check is repeated right before the text is sent to the provider. It counts toward the single notice below.
- **A summary in Automatic mode** is made by the local model. Nothing is skipped and no notice is sent. The local model is chosen when the step starts; a cloud summary that was already queued when the limit passed fails at send time and counts toward the notice.
- You get **one** email notice (without content) for each period without a sign-in; after you sign in the automations work again and another notice comes only when the limit is exceeded again. One notice is sent per sign-in period; if that one email cannot be delivered it is not repeated. The notice is not sent while email notifications are switched off on the server.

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

## Editing, disabling and deleting

- **Edit** — changes apply to future runs only. A run that has already started finishes with the original settings.
- **Disable** / **Enable** — a disabled automation stays saved together with its history; it just does not run.
- **Delete** — removes the automation including its run history. Summaries it created stay with the transcriptions.

An automation is disabled automatically when you delete the template it uses. The list then shows **Cannot run** with the reason; open the automation, fix the settings and enable it again.

A tag used by the condition of an automation is not deleted even when you remove it from the last transcription (see [Tags](tags.md#automatic-deletion-of-tags)).

## Limits

| Limit | Value |
|---|---|
| Automations per user | 10 |
| Actions in one automation | 5 |
| Tags in a condition | 20 |
| Chaining levels | 3 |
| Summaries created by automations per hour | set by the administrator (20 by default) |

## Privacy

An automation does nothing you could not do by hand. The same rules apply as for a manual summary: when secure mode is on or cloud summarization is not enabled, the summary is always created locally. The summary email goes only to your own address, only when the administrator has allowed it, and only when you have signed in to the web application within the limit. See [Security and privacy](privacy.md) for details.

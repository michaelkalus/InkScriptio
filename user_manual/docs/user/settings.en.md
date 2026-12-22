# User profile and settings

In the **Settings** section (the circle with your initials on the right of the top bar → **Settings**) you can adapt the application's behaviour to your needs.

Settings are split into sections that you switch between in the side menu (on a phone in the **Section** picker above the content). Each section has its own **Save** button and saves only its own values:

| Group | Section | What it holds |
|---|---|---|
| Personal | **General** | account details, interface language, email notifications |
| Personal | **Transcription** | default strategy and model, delete the file after transcription |
| Personal | **Privacy & data** | automatic deletion (retention), Secure mode |
| Tools | **Automations** | see [Automations](automations.md) |
| Tools | **Summary templates** | see [AI summaries](summaries.md#summary-templates) |
| Developers | **API keys** | keys for devices and applications |

![Profile settings](../assets/screenshots/settings.png)

## Personal preferences

In the **General** and **Transcription** sections you can set the default values that are pre-filled automatically when you upload new files:

- **Default language**: Set Czech or English as the preferred language of your recordings.
- **Default Model**: If you mostly use the **WhisperX** model, for example, save it here as your default.
- **Interface Language**: Switch between Czech and English with the language switcher in the account menu (the circle with your initials in the top bar; on a phone in the ☰ menu). The choice is saved to your profile, so it also applies after your next sign-in and on another device, and emails from the application are sent in the same language.

## Email notifications

InkScriptio can let you know by email when a transcription is finished. This is especially useful for long recordings, which can take a while to process.

- **Receive notifications**: Turn email delivery on or off.
- **Notifications for individual recordings**: Even with notifications turned off globally, you can turn them on for a particular recording by ticking the option when you upload it.

## Secure Mode

Secure mode prevents data from being sent to cloud providers. It can be set **independently for transcription and summarisation**.

- **Secure Mode (transcription + summarization)** — a shortcut that turns on both of the switches below at once.
- **Secure Mode transcription** — when on, only the local transcription strategy is available; cloud models (OpenAI, Google, ElevenLabs, Deepgram) are hidden.
- **Secure Mode summarization** — when on, only local summarisation (Ollama) is available; cloud summary providers (Claude, OpenAI) are hidden.

!!! warning "Administrator restrictions"
    The administrator can enforce Secure mode globally or for your account. In that case the relevant switch is shown as disabled (greyed out) and cannot be changed. You can only make your Secure mode stricter, not relax it beyond what the administrator allows.

## API Keys

The **API keys** section (*Developers* group) is for connecting external devices and applications (e.g. a hardware voice recorder) to your account through the API.

- **Create key**: enter a name, tick the permissions (**Read transcriptions** and/or **Upload recordings**) and click the button — the key is shown **only once**, so copy it straight away. A key that should read transcriptions (for example for an AI assistant) needs `read`; a voice recorder needs only `upload`.
- **Secure mode**: if you have secure mode for summaries, the read permission is not offered (the text could reach an AI assistant).
- **Key table**: for each key you can see its name, prefix, permissions, creation date and when it was last used.
- If the administrator has switched the API off, the page says so and keys do not work.
- **Revoke**: invalidates the key immediately and irreversibly; a device using that key loses access.

Details of the API itself (endpoints, limits, security) are on the [API access](api.md) page.

## Automatic deletion (retention)

To protect privacy and save space on the server, data is deleted automatically after a certain time. In the **Privacy & data** section you set the number of days after which:

- **Keep files for (days)** — the original recording (audio/video) is deleted. The transcript is kept.
- **Keep transcriptions for (days)** — the transcript itself is deleted.

Below each field you can see what **currently applies** to you and the **maximum** allowed by the administrator.

- An **empty field** means "use the organisation's default" — it is shown in grey inside the field (e.g. *Default: 60 days*). So empty does **not** mean "never delete".
- With your own value you can **only shorten** the retention period. The form rejects a value above the maximum.

!!! info "When the data is actually deleted"
    Deletion runs once a day, at night. You will find the planned deletion date in the **transcription detail** (for both the file and the transcript) and next to each file on the [Files](files.md) page. Less than 7 days before deletion the date is highlighted in yellow and a warning also appears in the transcription list — if you need the recording, download it in time.

**AI summaries** are deleted together with the transcript (or earlier, if the administrator has set a shorter period for summaries); the date is shown with each summary. An overview of all retention periods is on the [Data security and privacy](privacy.md#how-long-inkscriptio-keeps-data) page.

When retention deletes a recording, the transcription detail says so (e.g. *Automatically deleted on 6 Dec 2026 under the data retention policy.*). Manual deletion and deletion after transcription chosen at upload are distinguished in the same way.

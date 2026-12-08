# Processing queues

InkScriptio processes transcriptions and summaries in the background using work queues. The server does not handle all requests at once — jobs are placed in queues and processed one after another. This page explains how the queues work and where in the application you can see their current state.

---

## How the queues work

The application uses **three separate queues**:

| Queue | Job | Concurrency | Description |
|---|---|---|---|
| **Local transcription** | Transcribing recordings with Whisper | 1 at a time | Only one file is processed at a time. The others wait in the queue. |
| **Cloud transcription** | Transcription via OpenAI, Google, ElevenLabs, Deepgram | 4 at a time | Sent to the cloud provider — usually faster, and the queue rarely fills up. |
| **Local summarization** | Generating summaries with local AI (Ollama) | 1 at a time | Summaries are generated one after another. They do not block transcriptions, and vice versa. |

!!! tip "The queues do not block each other"
    Each queue works independently. While you wait for a local transcription you can generate a summary — and vice versa. Local summarisation also runs on a separate server, so it does not slow transcription down.

!!! info "Cloud transcription is usually faster"
    The cloud queue can process up to 4 files at once, and the processing runs on the provider's powerful servers. If you need a quick result and data privacy is not critical, consider the cloud strategy. See [Models and strategies](models.md).

---

## Where to see the queue status

### Dashboard

The main page (Dashboard) has two areas showing the state of the queues:

**Queue cards** — three cards are shown at the top of the dashboard. For each queue you can see separately how many jobs are being processed and how many are waiting:

- **Local transcription** — the number of files being processed and waiting for local transcription, with an estimated time.
- **Cloud transcription** — the number of files in the cloud queue.
- **Local summarization** — the number of summaries in the queue. Shown only if a local AI model is configured.

**Processing widget** — below the cards is a list of the jobs currently in progress. Here you will see:

- Transcriptions in the "Waiting in queue" or "Processing" state — with a link to the detail.
- Summaries in the "Waiting in queue" or "Generating" state — with the template name and a link to the transcription detail.

The widget refreshes automatically every 3 seconds, so you see the current state without reloading the page.

![Dashboard — queue cards and processing widget](../assets/screenshots/dashboard-queues.png)

### New transcription page

On the **New Transcription** page, an information banner appears above the form whenever at least one job is waiting in the queue. That way you can see whether you will have to wait before you submit a file.

![Queue status banner on the new transcription page](../assets/screenshots/upload-queue-banner.png)

### Transcription detail

The **Summary** tab shows the current state of the summarisation queue — how many summaries are being processed and how many are waiting. While a summary is being generated you can follow its progress:

- **"Waiting in summary queue..."** — the summary is waiting for capacity to free up.
- **Progress bar** — once processing starts, you will see the progress with the number of tokens generated.

![Summarisation queue status in the transcription detail](../assets/screenshots/summary-queue-banner.png)

*This one screenshot shows the Czech interface.*

---

## Frequently asked questions about queues

**What happens if I upload 5 files at once?**
They are all placed in the queue. Local transcription processes them one by one. On the dashboard you will see how many files are waiting and the estimated time.

**Do I have to wait at the screen?**
No. Processing runs in the background on the server. You can close the browser and come back later — if you have [email notifications](settings.md#email-notifications) turned on, you will be notified.

**Why is local transcription slower?**
Local transcription runs on a single GPU server and processes one file at a time so that it does not run out of memory. The advantage is that your data never leaves the server.

**Can I cancel a waiting transcription?**
Yes — open the detail of a transcription in the "Pending" state and click **Delete**. The file stays in the Files section.

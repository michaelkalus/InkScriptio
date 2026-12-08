# First steps in InkScriptio

If this is your first time in the application, this guide walks you through creating your first transcription.

## 1. Upload your first file
On the **Dashboard** click **Choose file** (or drag the recording onto the **New transcription** area) and pick any short audio recording (an MP3, for example). The transcription starts with your default choices, shown under the heading. To pick another model or language, click **New Transcription** in the top bar — that opens the full form.

## 2. Watch the processing progress
Once the file is uploaded, the system takes you to the transcription detail. There you will see **Waiting in queue** or the processing step that is running. For short files (up to 1 minute) the transcription should be ready within a few tens of seconds.

## 3. Look at the result
As soon as the transcription is ready, the page refreshes by itself and shows the text. You will also find it on the Dashboard under **Recent transcriptions**.

## 4. Try the player
Click the play button in the player bar (or press the space bar). You will see the application highlight the sentences as you hear them.

## 5. Fix a mistake in the text
AI is not perfect. Click the **Edit text** button, click a sentence, rewrite one word and save the change.

## 6. Rename a speaker
If the recording contained several people and you used the **WhisperX** model, click the name **SPEAKER_00** above their sentences and rename it to your own name.

## Dashboard

After you sign in, the **Dashboard** opens:

- **New transcription** — at the top. Drag a recording anywhere onto this area, click **Choose file**, or use **Paste a link** to enter an address to download from. Under the heading you can see which model and language the transcription will use, that it runs on this server, and whether the file is deleted afterwards; **Change** leads to the full form. The line below shows the state of the server queue (details on the [Processing queues](queues.md) page).
- If your default processing is in the cloud, or your default model or language is not available right now, you upload through the **Open upload form** button instead — so a recording is never sent to a provider without you seeing which one.
- **In progress** — your transcriptions and summaries that are still running, with their progress; shown only while something is running. When the last job finishes, the page refreshes once by itself.
- **Recent transcriptions** — name, tags, a *summary* badge (only when a finished summary exists), number of speakers, duration and when the transcription finished; **All transcriptions** leads to the full list.
- At the bottom, one line with your storage (number and size of files, **Manage files** link) and the total number of transcriptions and length of audio. The numbers come from a permanent log, so deleting a transcription does not lower them.

The **Record** and **New Transcription** buttons in the top bar lead to live recording and to the full upload form.

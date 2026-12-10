# Managing transcriptions

You will find all your transcriptions in the **Transcriptions** section, where you can manage, search and process them further.

## Transcription list

![Transcription list](../assets/screenshots/transcription-list.png)

This is an overview of all your recordings.

- **Status**: Every transcription has a status (**Pending**, **Processing**, **Completed**, **Failed**).
- **Filtering**: Filter by status, language, model or assigned tags.
- **Search**: Search by file name.

Each row of the list also shows:

- a **sparkle icon** (tooltip *Has summary*) when the transcription has an AI summary,
- at most **three tags**; if the transcription has more, the rest is shown as a number (e.g. **+2**),
- a warning when the transcription will be deleted automatically within 7 days.

## Transcription detail

Click a name in the list to open the detailed view. The transcript itself takes the main area; the panel on the right holds the summary, speakers, tags and processing details (on a phone the panel sits below the transcript, and the **Summary ↓** link next to the tabs jumps to it).

![Transcription detail](../assets/screenshots/transcription-detail.png)

Under the name there is one line of facts: the file, duration, model, language, whether it was processed on this server or in the cloud, and when the transcription was made. On the right are the **Edit text** and **Export** buttons and **More actions** (⋯) with **Copy text**, **Delete media file only** and **Delete transcription**.

### Renaming a transcription

In the list and in the detail a transcription is named after the uploaded file. Once it is completed, you can give it a name of its own:

1. Click the pencil icon (**Rename**) next to the name in the header of the detail.
2. Type the name and confirm with **Enter** or the **Save** button.

The transcription name is independent of the file name — the file in the **Files** section is not renamed. If you clear the name, the file name is shown again. The file name then stays visible in the line of facts under the name.

### Player and synchronisation

The player bar stays pinned to the top while you read. It has a play/pause button, the time, the waveform, **playback speed** (0.75× to 2×) and volume. For a video the picture sits above the transcript and a position slider replaces the waveform.

- Click a sentence (or its time) to move playback there. The sentence being played is highlighted and the text scrolls along.
- Click the waveform to jump to that point of the recording. Flagged sentences are marked in the waveform with an orange line — click it to jump straight to the flagged spot.
- **Keyboard shortcuts**: the space bar starts and stops playback, the left and right arrows skip 5 seconds. They work for video too, as long as you are not typing in a field.

### Searching the transcript

The **Search in transcript** field above the text highlights every sentence that contains the term and shows the number of matches (for example *2/6*). Use the arrows next to the field or **Enter** (back: **Shift+Enter**) to move between matches; the rest of the text stays visible. The search also covers speaker names: typing the exact name or label of a speaker (for example *SPEAKER_03*) highlights only that speaker's sentences. **Esc** clears the search.

The **Transcript** and **Full Text** tabs switch between sentences with times and continuous text (which you can copy with **Copy to clipboard**). As soon as the transcription has a finished summary, a **Summary** tab appears.

### Editing the text

You can correct an AI-generated transcript at any time:

1. Click the **Edit text** button in the header of the detail.
2. Click the sentence you want to correct and edit the text in the field.
3. Confirm the changes by clicking **Save** (or Ctrl+Enter); **Cancel** or Esc discards the edit.
4. Click **Done** when you are finished.

The edit page looks like the detail: sentences are grouped by speaker, the time on the left plays the recording from there, and each sentence lets you change its speaker or flag it. Every sentence is saved on its own. The **Full Text** tab lets you rewrite the text as a whole; this replaces all sentences with a single one, so times and speakers are lost.

![Editing a sentence on the edit page](../assets/screenshots/transcription-edit.png)

#### Edit history

Every saved change of a sentence, a speaker or the title is recorded: who made
it, when, and the wording before and after. Once a transcription has been
edited, the detail shows below the title who edited it last and a link
**Edit history** (the same link is on the edit page).

- The history lists changes newest first. Each shows the earlier wording
  struck through and the new one below it.
- **Restore the earlier wording** writes the earlier text back. That is a new
  entry in the history, so a restore can be undone as well.
- An edit of one sentence can no longer be undone once the whole text was
  replaced later on the **Full Text** tab; undo the replacement itself and
  the sentences come back.
- Flags are not recorded in the history.
- The history is deleted together with the transcription.

If somebody else (or you in another window) changed the same sentence in the
meantime, your change is not saved silently over theirs. The editor shows the
current wording and offers **Keep the current text** or **Save my version**.

### Working with speakers

![Sentences grouped by speaker](../assets/screenshots/transcription-segments.png)

If the model recognised speakers, consecutive sentences of one speaker are grouped under their name. Each speaker has a colour of their own, but the name is always written out. The list of speakers with their sentence counts is also in the panel on the right.

- **Rename a speaker in all sentences**: click their name (above a group of sentences or in the **Speakers** panel) and type the real name, for example instead of **SPEAKER_00**.
- **Change the speaker of one sentence**: click the person icon at the end of the sentence row. If that speaker also talks elsewhere, you can choose whether to apply the change to this sentence only or to all their sentences. An empty name removes the speaker from the sentence.
- **Assign a speaker** to a sentence that has none: click **+ Speaker** at the end of the row.

The page reloads after saving.

## Tags

You can attach any tags to each transcription to keep things organised. In the transcription detail the panel on the right has a **Tags** section with an **Add tag** field — start typing, pick one of the suggested tags or type a new one and press **Enter**. Tags can also be added right when uploading a file. In the transcription list you can filter by clicking any tag.

For details see [Tags](tags.md).

## Segment flags

While recording or when viewing the detail you can mark important spots with a flag — the icon at the end of a sentence row. This makes it easier to find key information in long recordings later. Flagged sentences are highlighted.

As soon as a transcription has at least one flagged sentence, a **Flagged only** switch appears above the text and hides the other sentences; **Show all** brings back the whole transcript. Flagged sentences can also be highlighted in PDF and DOCX exports (see [Export](export.md)).

## Cancelling a running transcription

While a transcription is waiting in the queue or being processed, the header of the detail shows a **Cancel transcription** button. Above it you can see which processing step is running and how much is left; the page refreshes by itself when it is done. Clicking it stops the processing and the transcription moves to the **Cancelled** status. Only pending or processing transcriptions can be cancelled; the uploaded file stays in the **Files** section and you can start a transcription from it again.

## Partial transcription of a long recording

Long recordings are processed in parts. If one part cannot be transcribed, the transcription still completes and the detail shows a **Partial Transcription** warning listing the missing ranges (e.g. *Missing: 600s - 1200s*). Each range has a **Retry** button that processes that part again and adds it to the transcript. With the NVIDIA Parakeet and Canary models a part for which the model returned no output is listed the same way, but it has no **Retry** button; start a new transcription of the file instead. Failed parts of a Qwen3-ASR transcription have no **Retry** button either.

## Deleting a transcription or a recording

The **More actions** (⋯) menu in the header of the detail offers two ways to delete:

- **Delete media file only** — removes the original audio/video file; the text transcription is preserved (including segments, tags and summaries). Useful for saving space.
- **Delete transcription** — removes the whole record including the text. If a file is still attached to the transcription, it is deleted as well.

!!! warning "Warning"
    Deletion cannot be undone.

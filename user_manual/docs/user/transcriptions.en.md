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

Click a name in the list to open the detailed view.

![Transcription detail](../assets/screenshots/transcription-detail.png)

### Renaming a transcription

In the list and in the detail a transcription is named after the uploaded file. Once it is completed, you can give it a name of its own:

1. Click the pencil icon (**Rename**) next to the title in the header of the detail.
2. Enter the name and confirm with **Enter** or the tick.

The transcription name is independent of the file name — the file in the **Files** section is not renamed. If you clear the name, the file name is shown again.

### Player and synchronisation

At the top you will find the audio player. During playback the application automatically highlights the segment currently being spoken. Click any segment in the text to jump to the corresponding point in the recording.

It works the other way round too: click in the waveform to jump to that point in the recording, and during playback the text scrolls by itself to the segment being spoken. Flagged segments are marked in the waveform with a red line — click it to jump straight to the flagged spot.

### Editing the text

You can correct the AI-generated transcription at any time:

1. Click the **Edit** button on the segment.
2. Change the text in the field.
3. Confirm the changes by clicking **Save**.

### Working with speakers

![Segments with speakers](../assets/screenshots/transcription-segments.png)

If the AI has identified speakers, you can rename them:

1. Click the speaker's name (e.g. **SPEAKER_00**).
2. Enter the real name.
3. Choose whether to rename only this occurrence or every place where this person speaks.

## Tags

You can assign any number of tags to each transcription to keep things organised. Click **+ Add tag** in the transcription detail and type a name or pick an existing tag. Tags can also be added while uploading a file. In the transcription list you can filter by clicking any tag.

For more detail see [Tags](tags.md).

## Segment flags

While recording or when viewing the detail, you can mark important places with a flag. This makes it easier to find key information in long recordings later. Flagged segments are visually highlighted.

As soon as a transcription has at least one flagged segment, a **Flagged only** switch appears above the segment list and hides the other segments; **Show all** brings the whole transcript back. Flagged segments can also be highlighted in the PDF and DOCX export (see [Export](export.md)).

## Cancelling a running transcription

While a transcription is waiting in the queue or being processed, the header of the detail shows a **Cancel** button. Clicking it stops the processing and the transcription moves to the **Cancelled** status. Only pending or processing transcriptions can be cancelled; the uploaded file stays in the **Files** section and you can start a transcription from it again.

## Partial transcription of a long recording

Long recordings are processed in parts. If one part cannot be transcribed, the transcription still completes and the detail shows a **Partial Transcription** warning listing the missing ranges (e.g. *Missing: 600s - 1200s*). Each range has a **Retry** button that processes that part again and adds it to the transcript. With the NVIDIA Parakeet and Canary models a part for which the model returned no output is listed the same way, but it has no **Retry** button; start a new transcription of the file instead. Failed parts of a Qwen3-ASR transcription have no **Retry** button either.

## Deleting a transcription or a recording

Each transcription offers two ways to delete:

- **Delete media file only** — removes the original audio/video file; the text transcription is preserved (including segments, tags and summaries). Useful for saving space.
- **Delete transcription** — removes the whole record including the text. If a file is still attached to the transcription, it is deleted as well.

!!! warning "Warning"
    Deletion cannot be undone.

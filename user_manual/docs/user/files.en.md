# Managing files

The **Files** section is the central place for all your recordings — whether they have a transcription yet or not. To get there, click **Files** in the top navigation.

## File overview

![Managing files](../assets/screenshots/files.png)

The list shows every file that you uploaded or that the system saved for you (e.g. from a live recording). Each file is shown with its name, type, size, upload date and any transcriptions linked to it. The number of transcriptions is shown as a badge next to the file — click it to expand a list of the transcriptions with their status, model, language and creation date.

### Filtering and searching

- **Full-text search**: find a file by its name.
- **Filter by type**: Audio / Video.
- **Filter by status**: All files, No transcription, With transcription, Has failed.

## Playback

Every file has an inline player — you can play the audio or video right in the browser without downloading the file.

## Renaming a file

Click the file name in the list — the field becomes editable. Type the new name and confirm with **Enter** or by clicking outside the field.

## Uploading a new file

The Files page has an upload zone — add files by dragging them in or with the file picker. Uploaded files wait here until you start a transcription on them.

## Creating a transcription from a file

1. Click the **+** icon or the **Create transcription** button next to the file.
2. In the dialog, choose the **Strategy** (Local / Cloud) and the **Model**.
3. Confirm — the transcription is added to the queue and processed in the background.

!!! tip "Tip: secure operation"
    If the administrator has switched on **secure mode**, only the Local strategy is available in the dialog. Your data then never leaves your server.

## Extracting audio from video

If you have a video file (MP4, MOV, AVI…) and need only the audio track — for example for archiving or for sharing without the picture — InkScriptio can extract it from the video.

1. Next to the video file, click the **Extract audio** icon (wave/scissors icon).
2. Confirm in the dialog.
3. The extraction runs in the background. When it finishes, a **Download MP3** button appears next to the file.

!!! info "Temporary file"
    The extracted audio is available for download for **1 hour**. After that the temporary file is deleted automatically. The original video file remains untouched.

!!! tip "When this is useful"
    - You have a meeting recorded as video but want to archive only the transcription and the audio.
    - You need to send the recording as MP3 without the picture.
    - You want to reduce the amount of data — audio is many times smaller than video.
    - You want to use the recording in external tools such as **NotebookLM**, **ChatGPT** or other AI platforms that have a file size limit — the extracted MP3 is considerably smaller than the original video.

!!! warning "Terms of use of external tools"
    If you upload the recording to external services (NotebookLM, ChatGPT and the like), check their data usage terms — in particular how they handle uploaded content and whether they use it to train models. See [Security and privacy](privacy.md).

## Deleting a file

Click the **bin** icon next to the file and confirm the deletion. If a transcription is linked to the file, it is preserved (including its text and segments) — the transcription detail then shows information about the deleted file.

!!! warning "Warning"
    Deleting a file cannot be undone. Make sure you do not need the original recording (e.g. to process it again with a different model).

If automatic deletion is configured, the date on which each file will be deleted is shown under its upload date (see [Automatic deletion](settings.md#automatic-deletion-retention)).

## Downloading a file

Every file has a **Download** button for saving the original to your computer.

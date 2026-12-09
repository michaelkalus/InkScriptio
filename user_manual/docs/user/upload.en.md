# Uploading files and starting a transcription

InkScriptio distinguishes two separate workflows: **uploading a file** (without transcribing it straight away) and **starting a new transcription** (file and transcription together).

!!! warning "Consent to recording"
    Before recording a meeting, always inform all participants and obtain their consent. In the Czech Republic, recording without the participants' knowledge is against the law (§ 86 of the Civil Code).

---

## Option 1: New transcription (file and transcription in one go)

![New transcription form](../assets/screenshots/upload.png)

This is the most common workflow — you upload a file and start the transcription right away.

1. Click the **+ New** button in the top right corner and choose **New Transcription**.
2. Fill in the form (see below) and click **Upload & Transcribe** (or **Download & Transcribe** if you entered a URL).

### Form fields

**File source** (tabs):

- **Upload File** — drag the file (or several files) into the box or click to pick from your disk.
- **Download from URL** — paste a direct link to an audio/video file. Direct URLs and SharePoint/OneDrive links shared as "Anyone with the link" are supported. See [Managing files](files.md) for details on SharePoint.

![Form — Download from URL tab](../assets/screenshots/upload-url-tab.png)

A downloaded file can be at most **500 MB**; the application refuses a larger one.

### Several files at once

You can pick or drag **several files at the same time** (at most 10) — typically a few meetings from one day. The same settings apply to all of them (model, language, tags, delete after transcription, email notification) and each file becomes its own transcription.

- The files are sent one after another. Each has its own row with progress and result.
- When one file fails, the others continue. A failed row has a **Try again** button that sends only that file; with several failed files there is also **Try all again**. A retry is not offered for a file that is not audio or video, or for a file that is too large.
- A file larger than **500 MB** is refused before it is sent. Folders cannot be uploaded — choose the files inside.
- When everything is uploaded, the form takes you to the transcription list. If some files failed, you stay on the page and move on with **Continue**.
- Do not close the page while files are uploading — the browser will warn you.
- Only one download link (URL) can be entered at a time.
- You can upload at most 30 files per hour; every file counts.

**Links shared only within the organisation.** If a SharePoint or OneDrive link is not set to "Anyone with the link", the application shows a **SharePoint authentication required** notice. If the administrator has set up the Microsoft integration, the notice has a **Sign in with Microsoft** button — after you sign in, **Connected to Microsoft** (with a **disconnect** link) appears next to the URL field and the file can be downloaded under your account. If the integration is not set up, download the file manually and upload it from your computer.

**Language** — choose the language of the recording. The right choice improves transcription accuracy. The administrator decides which languages are offered (Czech and English by default); not every model can transcribe every language — if the selected model does not support the chosen language, the application tells you and does not start the transcription. An overview is on the [Models](models.md) page.

**Processing Strategy**:

- **Secure Local** — the transcription runs on your server and sends no data anywhere. Recommended for sensitive recordings.
- **Cloud Fast** — the recording is sent to a cloud provider for transcription (faster, especially for long recordings). Shown only if the administrator has enabled cloud processing and secure mode is not switched on. See [Security and privacy](privacy.md).

**Model** — depends on the chosen strategy. The administrator decides which models are available. For a description of the models see [Models and strategies](models.md).

**Speaker identification** — if the selected model supports diarisation (e.g. WhisperX), the application automatically splits the text by speaker.

**Delete file after transcription** *(optional)* — the original file is deleted automatically once the transcription is complete. Useful if you do not need to archive the recording.

**Email me when done** *(optional)* — shown only if you have an email address set and the administrator has enabled email notifications. The default comes from your [profile settings](settings.md).

**Tags** *(optional)* — assign tags to the transcription for organising and filtering later. Type a name and press Enter or comma. Tags can also be added or removed later in the transcription detail. See [Tags](tags.md).

### Supported formats

- **Audio**: MP3, WAV, FLAC, M4A, OGG
- **Video**: MP4, WebM, MOV, AVI

!!! note "Video processing"
    When you upload a video, the application automatically extracts the audio track and transcribes that. The video itself stays in the Files section unless you tick "Delete file after transcription".

---

## Option 2: Uploading a file without transcribing it

If you want to store the file first and start the transcription later (or not at all), use the **Files** section.

1. Click **Files** in the top navigation.
2. At the top of the page there is an upload zone — add files by dragging them in or with the file picker, or enter a URL. You can pick up to 10 files at once here too; the file list refreshes when they are uploaded.
3. The file is saved without starting a transcription.
4. Start the transcription at any time by clicking the **+** icon next to the file.

See [Managing files](files.md) for details.

---

## Processing queue

When you upload a file, its transcription is placed in a queue. If files from other users are waiting in the queue, an information banner with the current status appears above the form. For details on how queues work see [Processing queues](queues.md).

## You do not have to wait at the screen

Processing long recordings can take several minutes. With InkScriptio you do not need to keep the window open or wait for it to finish:

1. **Closing the browser** — once the file is uploaded you can close the window. Processing runs in the background on the server.
2. **Email notification** — if you turn on notifications in your [profile settings](settings.md#email-notifications), we will send you an email the moment the transcription is ready. The email contains a direct link to the result.

# Frequently asked questions (FAQ)

## How long does a transcription take?
Processing time depends on the length of the recording, the model you choose and the performance of the server. As a rough guide:

- **WhisperX** – about 1/10 of the recording length (e.g. 10 minutes of audio ≈ 1 minute of waiting).
- **Qwen3-ASR** – comparable in speed to WhisperX.

The models available depend on the administrator's configuration. **WhisperX** and **Qwen3-ASR** are currently available locally. For summarisation there is the local **Qwen3:8B** model and the cloud **Claude Haiku** (cloud summarisation has to be enabled by the administrator).

## Why did the AI get names wrong?
Whisper AI models are trained on a large amount of text, but they may not always know particular names (especially Czech surnames). We recommend correcting speaker names by hand in the transcription detail.

## Can I upload video/audio from a URL or other services?
The application supports downloading from **direct links to files** (URLs ending in, for example, .mp3, .mp4 or .wav).

**SharePoint and OneDrive** are supported specifically. For the download to work, the link has to be set to "Anyone with the link can view". Standard links to YouTube or other streaming platforms are not directly supported.

## Why doesn't my SharePoint link work?
Make sure that:
1. The link is set for public viewing (no sign-in to a Microsoft account is required to download).
2. You selected the "Anyone" option in the SharePoint/OneDrive sharing settings.
3. The link leads directly to a document, not to a folder.

## My recording is very quiet — will that help?
InkScriptio tries to normalise the audio before processing, but extremely quiet or noisy recordings will always be transcribed less accurately.

## What are "segment flags"?
They are a tool for quickly marking an important spot. For example, if someone mentions an important task during a live recording, click the flag. In the finished transcript you will see that spot clearly marked and can find it easily.

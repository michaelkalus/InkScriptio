# Models and processing strategies

For every transcription you choose a **strategy** (where the processing happens) and a **model** (which AI engine produces the transcription). The right choice has a major effect on accuracy, speed and the privacy of your data.

!!! info "Available models depend on the administrator's configuration"
    This page describes all the models InkScriptio supports. Only those enabled by the administrator are active on your server — the others do not appear in the menu.

    **Currently active models:** locally **WhisperX** and **Qwen3-ASR**. For summarisation, locally **Qwen3:8B**, in the cloud **Claude Haiku** (cloud summarisation is currently turned off).

## Strategy: Local vs. Cloud

| | Local | Cloud |
|---|---|---|
| **Where processing happens** | On your server | At an external provider (OpenAI, Google, …) |
| **Data privacy** | Data does not leave the server | Data goes to a third party |
| **Speed** | Depends on hardware | Usually fast |
| **Cost** | No processing fees | Pay per minute/token |
| **Availability** | Always, even offline | Requires a connection and an API key |

!!! tip "Recommendation"
    For sensitive recordings (internal meetings, personal data) always choose **Local**. Use Cloud for occasional large volumes or when the local hardware is not enough.

!!! info "Secure mode"
    Secure mode can be set separately for **transcription** and for **summarisation**. If secure mode for transcription is on (set by the administrator or in your profile), the Cloud transcription strategy is hidden. Secure mode for summarisation independently restricts cloud summary providers.

## Local models

### Whisper (faster-whisper)

The most versatile choice. Supports 100 languages.

| Model | Speed | Accuracy | Suitable for |
|-------|----------|----------|------------|
| **Tiny / Base** | ⚡⚡⚡ Very fast | ★★☆ | Quick preview, good-quality recordings |
| **Small / Medium** | ⚡⚡ Fast | ★★★ | Standard use |
| **Large-v3** | ⚡ Slower | ★★★★ | Best accuracy, difficult conditions |
| **Turbo** | ⚡⚡ Fast | ★★★★ | Good speed/accuracy trade-off |

### WhisperX

WhisperX is an enhanced version of Whisper with **precise word-level alignment** and automatic **speaker identification** (diarisation).

- Ideal for: recordings with several speakers (meetings, interviews, panels)
- Output: every segment is labelled with who is speaking (SPEAKER_00, SPEAKER_01, …)
- Speed: roughly 1/10 of the recording length
- Supports live transcription: **Yes**

### Qwen3-ASR

A model from Alibaba, excellent for **Czech and 29 other languages** (plus Chinese dialects).

- Fast, comparable to WhisperX (roughly 1/10 of the recording length)
- Segment times are estimated (not derived from audio analysis)
- Supports live transcription: **No**

### NVIDIA Parakeet TDT 0.6B

A specialised model for **25 European languages** including Czech, with precise word-level timestamps.

- An excellent choice for Czech recordings — very fast (a half-hour recording in tens of seconds)
- Long recordings are processed in chunks (the same chunk length setting as for WhisperX); there is no length limit
- It detects the recording's language itself; the language chosen at upload is not used
- Supports live transcription: **No**

### Parakeet Ultra 0.6B

Parakeet TDT 0.6B post-trained by Moondream: the same size and speed, more accurate on Czech.

- On a Czech audiobook it made a fifth fewer errors than Parakeet (13.6 % instead of 17.2 % word error rate) and came close to Whisper Turbo (13.0 %); see [Hardware](../admin/hardware.md). These figures are for Czech only
- It detects the recording's language itself and processes long recordings in chunks, like Parakeet
- **Watch the language:** the recording's language cannot be set, the model decides it itself. In our measurement on real speech from the Czech parliament it switched into Lithuanian and Polish mid-sentence, or garbled the start of a chunk, in 2 of 30 speeches; on the other recordings it was on a par with Whisper. Check the transcript of important Czech recordings or use Whisper, see [Measuring accuracy](../admin/benchmark.md)
- The administrator has to prepare it first (`python scripts/download_parakeet_ultra_models.py`)
- Supports live transcription: **No**

### Phonon 2.5

Parakeet TDT 0.6B v3 retrained and compressed by Fermion Research. **Offered only on a Mac** (Apple Silicon) where the administrator has installed it.

- Strong on **formal speech**: on speeches from the Czech parliament it was the most accurate model we measured (7.5 % word error rate, Whisper Turbo 8.8 %)
- Weaker on **meetings** (11.1 % against 7.2 % for Whisper Turbo on a Mac) and on the Czech audiobook (15.8 % against 12.1 %); for those, choose Whisper. See [Measuring accuracy](../admin/benchmark.md)
- The fastest model on a Mac: a one-hour meeting in under a minute, plus the time for speaker identification
- It detects the recording's language itself (25 European languages); the language chosen at upload is not used
- Long recordings are processed whole, without splitting into chunks
- Supports live transcription: **No**

### NVIDIA Canary 1B v2

A larger model of the same family for **25 European languages** including Czech, with word-level timestamps.

- Transcribes in the language chosen at upload — it does not detect the language automatically, so select the correct language for the recording
- Long recordings are processed in chunks in the same way as with Parakeet
- Slower than Parakeet but generally more accurate; the model is 6.4 GB
- Supports live transcription: **No**

## Cloud models

Cloud models are available only if the administrator has configured API keys for the respective services.

!!! warning "Data usage terms"
    When you use cloud models, your recordings are sent to an external provider. Check their terms before use — in particular whether they use the data for model training. See [Security and privacy](privacy.md).

| Model | Provider | Strengths |
|-------|-------------|---------------|
| **OpenAI Whisper v3** | OpenAI | Versatile, high accuracy |
| **Google Chirp 3** | Google Cloud | Recordings up to 8 hours without splitting |
| **ElevenLabs Scribe v2** | ElevenLabs | Built-in diarisation for up to 32 speakers |
| **Deepgram Nova-3** | Deepgram | Batch files and live recording, built-in diarisation |

## Speaker identification (diarisation)

Automatic detection of who is speaking is supported by these models:

- **WhisperX** — local, very accurate
- **ElevenLabs Scribe v2** — cloud, up to 32 speakers
- **Deepgram Nova-3** — cloud, batch and live recording

The other models produce a transcription without speaker labels.

## Processing long recordings

For files longer than **15 minutes** the application automatically splits the recording into overlapping chunks, processes each one separately and merges the results intelligently. This happens entirely automatically — you do not need to set anything up. For very long recordings (2+ hours) processing can take tens of minutes.

## Live transcription

Only models marked as **Live capable** are available for live recording. These are the faster-whisper based models (Tiny to Large-v3, Turbo, WhisperX) and Deepgram Nova-3. The Qwen3-ASR, Parakeet, Phonon and Canary models do not support live transcription.

## For administrators: enabling models

Which models users see in the menu is set in the administration (**Site settings → Enabled Models**, or **Live Transcription** for live recording).

- Models are switched on with **checkboxes** — there is no need to write JSON. The **Built-in models** section is pre-filled with all the models the application knows (from the `WhisperModel` enumeration).
- **Nothing ticked = all models available.** Tick only the ones you want to make available; the others are hidden from the menu.
- The live fields offer only models capable of streaming (faster-whisper variants for local, Deepgram Nova-3 for cloud).
- To enable a **custom model** (a key that is not among the built-in ones), enter its identifier in the "Add custom model keys" text field (separate several keys with commas). Such a model is added as a ticked custom item that can be removed later.

!!! warning "Tickable ≠ working on this server"
    The fact that a model is listed under **Built-in models** does not mean it will run on a given server — availability depends on the installed dependencies and downloaded models. For example, **NVIDIA Parakeet** requires the downloaded model file (`DOWNLOAD_PARAKEET_MODEL=true` in `.env` before the first start, or `python scripts/download_parakeet_models.py`; likewise `DOWNLOAD_CANARY_MODEL=true` / `download_canary_models.py` for **Canary**) and the **NeMo** library — since version 0.5.0 it is part of the Docker image; for a manual installation add it with `pip install -r requirements.txt`. Without it the transcription fails with the message "NeMo not found". Before making a model available to users, verify that it works (see **System Diagnostics** in the administration — Parakeet and Canary appear in the model test only when the `.nemo` file is in place).

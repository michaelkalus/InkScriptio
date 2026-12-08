# Data security and privacy

This page summarises how each model handles your recordings: where they are processed, whether they are stored, and whether they are used to train AI.

!!! warning "Please note"
    The information below summarises publicly available terms as they stood when this documentation was written. Provider terms can change. Before processing sensitive data, always check the current wording with the provider directly (see the link for each model).

---

## Local models — data never leaves your server

All local models run exclusively on your server. Recordings and transcripts **never leave your infrastructure** and are not sent to any third party.

### WhisperX

WhisperX uses the architecture of OpenAI's Whisper model, but it **runs entirely locally**, with no connection to OpenAI's servers. Speaker diarisation (pyannote) also runs locally.

- Where it is processed: your server
- Training on your data: no
- Data transfer to third parties: none

### Qwen3-ASR

A model from Alibaba (DAMO Academy), run locally once the weights have been downloaded.

- Where it is processed: your server
- Training on your data: no
- Data transfer to third parties: none

### NVIDIA Parakeet TDT 0.6B

A NeMo model from NVIDIA, run locally.

- Where it is processed: your server
- Training on your data: no
- Data transfer to third parties: none

### NVIDIA Canary 1B v2

A larger NeMo model from NVIDIA, run locally.

- Where it is processed: your server
- Training on your data: no
- Data transfer to third parties: none

---

## Cloud models for transcription

When you use a cloud model, the recording is sent to the provider for processing. The data leaves your server.

!!! info "Secure mode"
    If the administrator or you yourself turn on **Secure mode**, cloud models are hidden in the application and cannot be used.

### OpenAI Whisper v3

| | |
|---|---|
| **Training on your data** | No — OpenAI does not use API data to train its models (since March 2023) |
| **Data retention** | 30 days from processing (default); enterprise customers can negotiate zero retention |
| **Server location** | Primarily the USA |
| **GDPR** | DPA (Data Processing Agreement) available |
| **Privacy policy** | [openai.com/policies/privacy-policy](https://openai.com/policies/privacy-policy) |

### Google Cloud STT (Chirp 3)

| | |
|---|---|
| **Training on your data** | No — Google Cloud does not use API data to improve its products without consent |
| **Data retention** | Audio is not kept long term after processing; configurable per project |
| **Server location** | Configurable — InkScriptio uses the **EU region** (reduces data transfer outside Europe) |
| **GDPR** | Standard contractual clauses (SCC); the DPA is part of the Cloud terms |
| **Privacy policy** | [cloud.google.com/terms/cloud-privacy-notice](https://cloud.google.com/terms/cloud-privacy-notice) |

### ElevenLabs Scribe v2

| | |
|---|---|
| **Training on your data** | According to the terms: enterprise customers can negotiate an opt-out from the use of their data for training |
| **Data retention** | According to the provider's current terms |
| **Server location** | USA (primarily); an EU option is available on enterprise plans |
| **GDPR** | DPA available on request |
| **Privacy policy** | [elevenlabs.io/privacy](https://elevenlabs.io/privacy) |

### Deepgram Nova-3

| | |
|---|---|
| **Training on your data** | InkScriptio sends the `mip_opt_out=true` parameter — an **automatic opt-out** from the model improvement programme |
| **Data retention** | According to the terms; audio is not kept by default after transcription |
| **Server location** | InkScriptio uses the **EU region** (Frankfurt, `api.eu.deepgram.com`) |
| **GDPR** | SOC 2 Type II; DPA available |
| **Privacy policy** | [deepgram.com/privacy](https://deepgram.com/privacy) |

---

## Cloud model for summarisation

### Anthropic Claude Haiku

Summarisation with Claude goes through the Anthropic API — the transcript text is sent to Anthropic for processing.

!!! note
    Summarisation does not send the recording (audio), only the **transcript text**. The audio file stays on your server.

| | |
|---|---|
| **Training on your data** | No — Anthropic does not use API data to train its models without explicit consent |
| **Data retention** | By default, Anthropic does not store API inputs/outputs once the request has been processed |
| **Server location** | USA |
| **GDPR** | DPA available; standard contractual clauses (SCC) |
| **Privacy policy** | [anthropic.com/privacy](https://www.anthropic.com/privacy) |

---

## Local summarisation (Ollama)

If the administrator has configured a local AI model through Ollama (e.g. Qwen3:8B), summarisation runs entirely on your server — no data leaves the infrastructure.

---

## How long InkScriptio keeps data

| Data | When it is deleted |
|---|---|
| **Recording** (audio/video) | According to the file retention period — see [Automatic deletion](settings.md#automatic-deletion-retention) |
| **Transcript** | According to the transcription retention period; deleting a transcript also removes its summaries and the live recording record |
| **AI summaries** | Together with the transcript, or earlier if the administrator has set a shorter period for summaries. The deletion date is shown with each summary |
| **Audit log entries** (who, when, which action) | After the period set by the administrator (730 days by default) — they are used to trace security incidents |
| **Usage statistics** | Counts and durations are kept for reports; **file names are removed after the same period** |

The content of transcripts and summaries is **not stored** in the audit log — the audit holds only metadata (who, when, what).

!!! info "Backups"
    The server may be backed up. Deleted data can persist in backups for as long as they are kept under your organisation's rules.

---

## Recommendations for sensitive data

| Scenario | Recommended configuration |
|--------|----------------------|
| Internal meetings, personal data | Local transcription + Local summarisation (Ollama) |
| Confidential business negotiations | Local transcription + Secure mode turned on |
| Less sensitive content, fast processing | Cloud transcription with an EU region (Google/Deepgram) |
| Very long recordings with a quick summary | Cloud transcription + consider Cloud summarisation |

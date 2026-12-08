# Hardware and platforms

## Supported platforms

| Platform | Status | Notes |
|---|---|---|
| Linux + NVIDIA GPU, Docker | **Supported** | The platform InkScriptio is developed and operated on |
| Linux without GPU, Docker | Experimental | Whisper models on CPU with the CPU override file. Not smoke-tested for this release |
| macOS (Apple Silicon or Intel), Docker Desktop | Experimental | CPU only. There is no Metal or MLX backend, so the GPU of a Mac is not used. Not smoke-tested for this release |
| Windows | Not tested | WSL 2 with an NVIDIA GPU may work like Linux; nobody has verified it |

"Experimental" means the configuration is provided and is expected to work, but
it was not part of release testing. Reports are welcome.

## Recommended hardware

There is no formal benchmark suite yet, so this is guidance from operating the
application, not a guarantee.

| Component | Minimum | Recommended |
|---|---|---|
| GPU | NVIDIA with 8 GB VRAM (Whisper models) | NVIDIA with 12 GB VRAM or more (all local models, diarization) |
| RAM | 16 GB | 32 GB |
| Disk | 25 GB for the image and default models | SSD with room for recordings; the optional models add 2.5 to 6.4 GB each |
| CPU | 4 cores | 8 cores or more, especially if Ollama runs a large-context model on CPU |

Local transcription runs **one job at a time** (the `celery-local` worker has a
concurrency of 1), so several users share the GPU through a queue instead of
competing for memory. The dashboard shows the queue length. How many users one
server can serve depends on recording length, the chosen model and how many
jobs arrive at once; this has not been load-tested.

If Ollama runs on the same GPU, the speech model and the LLM compete for VRAM.
On a 12 GB card, use a model variant with a small context window for Ollama
and set `OLLAMA_NUM_PARALLEL=1`, or run Ollama on a second GPU or host.

## Measurements

Single runs on one machine: **NVIDIA RTX 3060 12 GB**, 32-minute Czech
recording with 4 speakers, chunk length 10 minutes.

| Model | Transcription | Including diarization | Peak VRAM |
|---|---|---|---|
| NVIDIA Parakeet TDT 0.6B v3 | about 12 s | about 95 s | about 10 GB |
| NVIDIA Canary 1B v2 | about 60 s | about 160 s | 10.7 GB |

Not measured yet: the Whisper and WhisperX models, Qwen3-ASR, word error rate
on reference transcripts, diarization error rate, concurrent load, and any
other GPU. Contributions of reproducible measurements are welcome; please
include the model, compute type, hardware, recording length and settings.

## Model notes

- **faster-whisper / WhisperX**: `large-v3` needs roughly 5 GB of VRAM in
  `float16`; smaller models need less and also run on CPU (`int8`).
- **Parakeet TDT 0.6B v3**: recordings longer than 5 minutes are processed with
  local attention to keep memory bounded. With 10-minute chunks the peak is
  about 10 GB; lower the chunk length on smaller GPUs.
- **Canary 1B v2**: needs the language chosen at upload. Peak about 10.7 GB
  with 10-minute chunks.
- **Qwen3-ASR 1.7B**: about 6 GB. The model returns text without timestamps;
  segment times are estimated from sentence length and are approximate.
- **Diarization (pyannote)**: runs on the whole recording in addition to
  transcription and adds noticeably to the processing time.
- **Live transcription** is available with `large-v3`, `turbo` and
  `whisperx-large-v3` locally, or Deepgram Nova-3 in the cloud.

## Running without an NVIDIA GPU

`docker-compose.yml` reserves an NVIDIA GPU for the `web` and `celery-local`
containers, so it does not start on a host without one. Use the CPU override
(needs Docker Compose v2.24 or newer):

```bash
docker compose -f docker-compose.yml -f docker-compose.cpu.yml up -d --build
```

```ini
WHISPER_DEVICE=cpu
WHISPER_COMPUTE=int8
WHISPER_DEFAULT_MODEL=small
```

Expect transcription to take roughly as long as the recording, or longer, with
the small and medium Whisper models. The NVIDIA NeMo models (Parakeet, Canary)
and Qwen3-ASR are not practical on CPU. The image is large because it always
contains the CUDA libraries.

### macOS

On a Mac the application runs inside Docker Desktop's Linux virtual machine,
which has no access to the Apple GPU. Use the CPU override above and give
Docker Desktop enough memory (8 GB or more). For Ollama, install the native
macOS application, which does use the Apple GPU, and point
`OLLAMA_BASE_URL` to `http://host.docker.internal:11434/v1`.

A native, GPU-accelerated macOS worker is not available.

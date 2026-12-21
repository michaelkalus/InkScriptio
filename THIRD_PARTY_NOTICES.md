# Third-party notices

InkScriptio uses third-party software and downloads third-party models at
runtime. Each of them is distributed under its own license. This file lists the
main ones as a convenience; it is not legal advice, and the authoritative
license is always the one published by the respective project. Check the
current terms before commercial use.

No model weights are included in this repository or in the Docker image built
from it. Models are downloaded by the operator at installation time.

## Models

| Model | Source | License / terms |
|---|---|---|
| Whisper weights (used by faster-whisper and WhisperX) | OpenAI, converted by SYSTRAN | MIT |
| pyannote/segmentation-3.0, pyannote/speaker-diarization-3.1 | pyannote on Hugging Face | MIT; gated, each operator must accept the conditions on Hugging Face with their own account |
| NVIDIA Parakeet TDT 0.6B v3 | NVIDIA on Hugging Face | CC-BY-4.0 |
| NVIDIA Canary 1B v2 | NVIDIA on Hugging Face | CC-BY-4.0 |
| Phonon 2.5 (optional, macOS) | Fermion Research on Hugging Face, based on NVIDIA Parakeet TDT 0.6B v3 (retrained and compressed) | CC-BY-4.0; its NOTICE lists CHiME-6 (CC-BY-SA) among the training audio |
| Qwen3-ASR 1.7B | Alibaba Cloud (Qwen) on Hugging Face | Apache-2.0 |
| Silero VAD | snakers4/silero-vad | MIT |
| LLMs used through Ollama | Chosen by the operator | Per model |

## Main software components

| Component | License |
|---|---|
| Django | BSD-3-Clause |
| Celery | BSD-3-Clause |
| fermion-research (optional, runs Phonon 2.5 on macOS) | Apache-2.0; its Phonon Nano model has a different licence and is not used |
| Django Channels, Daphne | BSD-3-Clause |
| django-unfold | MIT |
| django-auditlog | MIT |
| django-csp | BSD-3-Clause |
| django-ratelimit | Apache-2.0 |
| mozilla-django-oidc | MPL-2.0 |
| psycopg | LGPL-3.0 |
| faster-whisper | MIT |
| WhisperX | BSD-2-Clause |
| pyannote.audio | MIT |
| NVIDIA NeMo | Apache-2.0 |
| PyTorch, torchaudio | BSD-3-Clause |
| Hugging Face Transformers | Apache-2.0 |
| ReportLab (open-source edition) | BSD-3-Clause |
| python-docx | MIT |
| FFmpeg (installed from Debian in the image) | LGPL / GPL, depending on the build |
| HTMX | 0BSD |
| Alpine.js | MIT |
| Tailwind CSS | MIT |
| wavesurfer.js | BSD-3-Clause |
| Lora and DM Sans fonts (Google Fonts) | SIL Open Font License 1.1 |

The complete list of Python packages with exact versions is in
`requirements.txt`. The NVIDIA CUDA runtime libraries installed with PyTorch
are covered by NVIDIA's own license terms.

## Cloud services

The optional cloud integrations (OpenAI, Google Cloud, ElevenLabs, Deepgram,
Anthropic) are used under the terms you agree with each provider.

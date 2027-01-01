# Hardware and platforms

## Supported platforms

| Platform | Status | Notes |
|---|---|---|
| Linux + NVIDIA GPU, Docker | **Supported** | The platform InkScriptio is developed and operated on |
| Linux without GPU, Docker | Experimental | Whisper models on CPU with the CPU override file. Not smoke-tested for this release |
| macOS Apple Silicon (M1 or newer), Docker + native worker | Experimental | Local transcription runs in a native worker on the Apple GPU (MLX, Metal): Whisper and Parakeet models, diarization on MPS. Measured on an M2 Pro, see [macOS](#macos) |
| macOS Intel, Docker Desktop | Experimental | CPU only with the CPU override. Not smoke-tested for this release |
| Windows 11 + NVIDIA GPU, Docker Desktop (WSL 2) | Tested | Tested on one computer with an RTX 5070 Ti, see [Windows](#windows) |

"Experimental" means the configuration is provided and is expected to work, but
it was not part of release testing. Reports are welcome.

## Recommended hardware

This is guidance from operating the application and from the single runs under
[Measurements](#measurements), not a guarantee.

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
jobs arrive at once. No load results are published yet; you can
[measure your own server](#load-benchmark).

If Ollama runs on the same GPU, the speech model and the LLM compete for VRAM.
On a 12 GB card, use a model variant with a small context window for Ollama
and set `OLLAMA_NUM_PARALLEL=1`, or run Ollama on a second GPU or host.

## Measurements

How we measure accuracy, and how to repeat the measurement with any model, is described on [Measuring accuracy](benchmark.md).

Single runs on one machine: **NVIDIA RTX 3060 12 GB**, chunk length 10 minutes,
models loaded from disk for each job (as in normal operation). Times are wall
clock from upload to finished transcript.

**60-minute recording** (synthetic Czech speech, two voices, 3,638 s):

| Model | Total, with diarization | Speech recognition only | Speed (total) | Peak GPU memory |
|---|---|---|---|---|
| WhisperX `large-v3` | 5 min 53 s | about 4 min 15 s, including word alignment | 10x real time | 11.4 GB |
| NVIDIA Parakeet TDT 0.6B v3 | 2 min 32 s | 20 s | 24x real time | 7.1 GB |
| NVIDIA Canary 1B v2 | 4 min 14 s | 1 min 50 s | 14x real time | 11.5 GB |

Speaker diarization (pyannote) took about 1 min 37 s of each total; it runs on
the whole recording and does not depend on the speech model. Peak GPU memory
is the whole card as reported by `nvidia-smi`, including up to about 1 GB used
by other software on that server.

**32-minute recording** (real Czech meeting, 4 speakers):

| Model | Speech recognition only | Total, with diarization | Peak GPU memory |
|---|---|---|---|
| NVIDIA Parakeet TDT 0.6B v3 | about 12 s | about 95 s | about 10 GB |
| NVIDIA Canary 1B v2 | about 60 s | about 160 s | 10.7 GB |

**60-minute audiobook** (real Czech speech, one reader, public-domain LibriVox
recording, 3,600 s):

| Model | Total, with diarization | Speed (total) | Characters transcribed |
|---|---|---|---|
| WhisperX `large-v3` | 9 min 1 s | 6.7x real time | 45,114 |
| NVIDIA Parakeet TDT 0.6B v3 | 2 min 40 s | 22x real time | 44,657 |
| NVIDIA Canary 1B v2 | 4 min 42 s | 13x real time | 44,520 |
| Qwen3-ASR 1.7B | 13 min 12 s | 4.5x real time | 42,894 |
| Parakeet Ultra 0.6B (Moondream) | 2 min 44 s | 22x real time | 45,260 |
| Whisper `turbo` (faster-whisper, no diarization) | 2 min 9 s | 28x real time | 45,387 |

Parakeet Ultra and Whisper `turbo` were measured later (December 2026) with
the same pipeline the worker uses; Parakeet v3 rerun in the same session took
2 min 47 s, so the rows compare. Speech recognition alone took 36 s with
Parakeet Ultra, 42 s with Parakeet v3 and 2 min 9 s with `turbo`; the rest of
the Parakeet jobs is diarization. Plain Whisper models do not diarize. Peak GPU
memory was about 10.7 GB for both Parakeet models (10-minute chunks) and
3.1 GB for `turbo`.

Qwen3-ASR generates its text token by token, which makes it several times
slower than the other models on long recordings; about 10.7 GB of GPU memory
was in use while it processed 10-minute chunks.
On the synthetic recording, which repeats the same
short dialogue, it kept generating repeated sentences and returned about
twice the expected text; this did not happen on real speech.

### Accuracy on the audiobook

!!! note "Czech only"
    All accuracy figures on this page (WER, CER) were measured on **Czech**
    speech: the Czech audiobook described above. They say nothing about
    English or other languages, where the ranking of the models can differ.

The same 60-minute Czech audiobook, compared with the original Czech text of
the book (6,974 words). Word error rate (WER) and character error rate (CER) after
lowercasing and removing punctuation; the reader's announcements that are not
in the book were left out. Lower is better.

| Model | WER | CER | Words missing from the transcript |
|---|---|---|---|
| WhisperX `large-v3`, Silero voice detection (default) | 13.6 % | 3.6 % | 108 |
| Whisper `turbo` (faster-whisper, beam 5) | 13.0 % | 3.1 % | 68 |
| Parakeet Ultra 0.6B (Moondream) | 13.6 % | 3.2 % | 64 |
| NVIDIA Parakeet TDT 0.6B v3 | 17.4 % | 4.2 % | 97 |
| NVIDIA Canary 1B v2 | 18.7 % | 5.9 % | 129 |
| WhisperX `large-v3`, pyannote voice detection | 19.3 % | 10.1 % | 523 |
| Qwen3-ASR 1.7B | 61.0 % | 25.4 % | 502 |

WhisperX transcribes only the audio that its voice activity detector marks as
speech. With WhisperX's own default detector (pyannote) 20 passages of the
recording, up to 31 seconds long and 438 words in total, were treated as
silence and never transcribed. With Silero two short passages were missing.
InkScriptio therefore uses Silero; `WHISPERX_VAD_METHOD=pyannote` switches
back. The pyannote row was measured before the switch, when the same job
took 7 min 3 s and returned 42,259 characters.

Read these numbers as a ranking on one recording, not as the accuracy to
expect in a meeting: it is one reader, read speech, older Czech and German
proper names, which every model spells phonetically and which raise all the
word error rates. Qwen3-ASR was much weaker on Czech than the other models.
Parakeet Ultra cut the errors of Parakeet v3 by about a fifth (17.2 % to
13.6 % WER in the same session) and comes close to Whisper `turbo`, at a
quarter of `turbo`'s recognition time. The chunk length made no difference:
with 5-minute chunks and full attention Ultra also scored 13.6 %. On real
speech from the Czech parliament, however, Ultra switched into another
language (Lithuanian, Polish) or garbled the start of a chunk in 2 of 30
speeches, see [Measuring accuracy](benchmark.md).

The timings above are not accuracy results: the first 60-minute recording is
synthesized speech, which is easier than a real meeting. Not measured yet:
the smaller Whisper models, accuracy on meetings with several speakers,
diarization error rate, concurrent load, and GPUs other than the RTX 3060
and the [RTX 5070 Ti](#rtx-5070-ti).
Contributions of reproducible measurements are welcome; please include the
model, compute type, hardware, recording length and settings.

<a id="mac-m2-pro"></a>
### MacBook Pro M2 Pro, 16 GB

Native worker (MLX and MPS), the same two 60-minute recordings as for the
RTX 3060 above. Wall-clock time of the whole job in the application, model
loading and diarization included:

| Model | Synthetic recording (3,638 s) | Audiobook (3,600 s) | Speed (total) | Against the RTX 3060 |
|---|---|---|---|---|
| NVIDIA Parakeet TDT 0.6B v3 | 4 min 4 s | 3 min 58 s | 15x faster than real time | 1.5x to 1.6x slower |
| WhisperX `large-v3` (MLX `large-v3` + diarization) | 12 min 13 s | 11 min 31 s | 5x faster than real time | 1.3x to 2.1x slower |
| NVIDIA Canary 1B v2 | not offered | not offered | | |

Accuracy on the same Czech audiobook, scored the same way as above:

| Model | WER | CER | Words missing from the transcript | Characters transcribed |
|---|---|---|---|---|
| WhisperX `large-v3` (MLX, Silero speech detection) | 13.3% | 3.0% | 62 | 45,487 |
| NVIDIA Parakeet TDT 0.6B v3 (MLX) | 20.3% | 5.3% | 120 | 44,455 |

Like WhisperX on Linux, MLX Whisper transcribes only the audio the Silero
detector marks as speech, in windows of at most 30 s, each decoded on its own.
An earlier version decoded the whole file in one pass: on the audiobook it
left out 502 words (WER 20.7%) and took 30 min 31 s. Parakeet on the Mac
splits the recording into 2-minute pieces (parakeet-mlx), on Linux into
10-minute chunks; that is the likely reason for the higher WER than on the
RTX 3060 (17.4%).

On a 3-minute excerpt of a real meeting, speech recognition alone took 4.7 s
with Parakeet (MLX), 18 s with Whisper `turbo` (MLX) and 39 s with `large-v3`
(MLX); faster-whisper `turbo` on the CPU (`int8`), the path without the native
worker, needed 62 s. Pyannote diarization took 15 s on MPS and 129 s on the
CPU. Peak memory of the worker process was 9.3 GB with WhisperX and up to
12.8 GB when Parakeet and then WhisperX ran in the same process (MLX and
pyannote in unified memory), so do not run a large Ollama model at the same
time on a 16 GB Mac. Single runs. MLX Whisper decodes greedily (no beam
search).

Phonon 2.5 (CPU) took 4 min 4 s for the 58-minute synthetic meeting from
[Measuring accuracy](benchmark.md), 14x faster than real time: 46 s of speech
recognition, the rest diarization. The Phonon process needed 1.4 GB of memory.
WER of the transcript was 11.4% from an AAC (m4a) file and 11.1% from WAV.

<a id="rtx-5070-ti"></a>
### NVIDIA RTX 5070 Ti 16 GB on Windows 11

Windows 11 Pro, Docker Desktop with WSL 2, Ryzen 7 5700X, 32 GB RAM, version
0.8.1, December 2026. The same 60-minute audiobook as above and the clean
58-minute synthetic meeting from [Measuring accuracy](benchmark.md), 10-minute
chunks. Time of the whole job, model loading and diarization included (Whisper
`turbo` does not diarize):

| Model | Audiobook, models in the Windows folder (default) | Audiobook, models on the WSL 2 disk | Meeting, models on the WSL 2 disk | Audiobook on the RTX 3060 (Linux) | Peak GPU memory |
|---|---|---|---|---|---|
| Parakeet Ultra 0.6B | 2 min 37 s | 1 min 32 s | 1 min 36 s | 2 min 44 s | 7.7 GiB |
| NVIDIA Parakeet TDT 0.6B v3 | 2 min 43 s | 1 min 36 s | 1 min 34 s | 2 min 40 s | 9.5 GiB |
| NVIDIA Canary 1B v2 | 5 min 35 s | 2 min 50 s | 2 min 53 s | 4 min 42 s | 10.7 GiB |
| Whisper `turbo` | 2 min 59 s | 2 min 53 s | 2 min 27 s | 2 min 9 s | 3.2 GiB |
| WhisperX `large-v3` | 6 min 18 s | 4 min 11 s | 3 min 58 s | 9 min 1 s | 12.3 GiB |
| Qwen3-ASR 1.7B | 22 min 39 s | 20 min 33 s | not measured | 13 min 12 s | 12.1 GiB |

What the runs show:

- **With the NVIDIA models, loading from the Windows folder takes longer than
  the speech recognition itself.** The application loads these models from disk for
  every job. From `DATA_DIR` on drive `C:` this took 62 to 79 s for the Parakeet
  models and about 3 min for Canary; from the disk of WSL 2 it took 15 s and
  25 s. For the second column we copied the models into the container by hand;
  the installation has no setting for this.
- **The card is fast where it can work continuously.** Parakeet recognized the
  60 minutes in about 9 s. Diarization took about 65 s, of which the pass on the
  card was 42 s and the rest loading and assigning speakers to the text; on the
  RTX 3060 it took about 1 min 37 s.
- **Whisper `turbo` and Qwen3-ASR were slower than on the RTX 3060**, although
  the card is more powerful. Its average utilization was only about 25 %, and
  with Qwen3-ASR one processor core ran at 100 %. We did not find out how much of
  this is due to WSL 2 and how much to the processor or the libraries.
- **The Windows power plan hardly matters:** between "Power saver" and "High
  performance" the times of `turbo`, Parakeet, Parakeet Ultra and Canary differed
  by less than 5 %. The first column was measured with "Power saver", the WSL 2
  columns with "High performance".

The two computers differ in the processor and the operating system too, so do
not read the table as a comparison of the cards alone. The RTX 3060 times are
older, and Canary has since got a different way of splitting speech. One run for
each combination. Peak memory is the whole card in the higher of the runs,
including about 0.6 GiB used by Windows.

Accuracy matches the other machines: on the audiobook, scored as on
[Measuring accuracy](benchmark.md) (WER `norm`), `turbo` 12.0 %, WhisperX 12.4 %,
Parakeet Ultra 13.0 %, Canary 16.8 %, Parakeet v3 18.4 to 19.0 % and Qwen3-ASR
60.4 %. On the meeting Qwen3-ASR ran for 34 min 38 s with the default setup and
returned only about half of the text (WER 73.8 %), so do not use it for long
Czech meetings.

<a id="load-benchmark"></a>
## Measuring load on your server

`scripts/benchmark_load.py` measures how an installation behaves when several
people use it at once. It runs from any computer that reaches the server and
prints tables; `--json FILE` also saves the raw numbers, without the server
address and secrets.

| Scenario | What it does | What it measures |
|---|---|---|
| `queue` | Uploads N recordings at once through the API | Wait in the queue, processing time, hours of audio per hour, failed jobs |
| `live` | Runs N live transcriptions at the same time, in real time | How far the text lags behind the speech |
| `web` | Simulates N people opening the dashboard, the list and transcripts | Response times (median, p95, p99) and errors |

```bash
export INK_API_KEYS=...        # key with the upload scope; several separated by commas
python3 scripts/benchmark_load.py queue --url http://localhost:8000 \
    --audio meeting.m4a --jobs 5 --gpu local

# accounts.txt: one username:password per line, local accounts
pip install websockets         # needed by the live scenario only, together with ffmpeg
python3 scripts/benchmark_load.py live --url http://localhost:8000 \
    --accounts accounts.txt --audio meeting.m4a --sessions 1 2 3 --model large-v3 --gpu local
python3 scripts/benchmark_load.py web --url http://localhost:8000 \
    --accounts accounts.txt --users 10 50 100
```

- **Use test accounts and a quiet time.** The runs create real transcripts and
  audit events, and everybody else's jobs wait in the same queue. A server other
  than localhost has to be confirmed with `--allow-remote`. Delete the test
  transcripts afterwards; the script asks the server to delete the recordings
  after transcription.
- The `queue` scenario uses the default model of the account that owns the key.
  To include AI summaries in the load, give that account an
  [automation](../user/automations.md) that summarizes every transcript.
- The application's limits stay in force: 20 API uploads per hour and user,
  5 sign-ins per minute from one address, one live session per account and
  `max_concurrent_live_sessions` in total.
- `--gpu` samples the memory of the first GPU with `nvidia-smi`, on this
  computer (`local`) or over SSH (`--gpu my-server`).
- To see whether live transcription and the queue fit on one GPU together, run
  `queue` and `live` at the same time in two terminals.

## Model notes

- **faster-whisper / WhisperX**: the `large-v3` weights need roughly 5 GB of
  VRAM in `float16`, but a WhisperX job with word alignment and diarization
  peaked at 11.4 GB on a 12 GB card (see above). Smaller models need less and
  also run on CPU (`int8`).
- **Parakeet TDT 0.6B v3**: recordings longer than 5 minutes are processed with
  local attention to keep memory bounded. With 10-minute chunks the peak is
  about 10 GB; lower the chunk length on smaller GPUs.
- **Parakeet Ultra 0.6B**: Moondream's post-trained Parakeet TDT 0.6B v3
  (CC-BY-4.0), same size and memory as Parakeet v3, run through the same
  NeMo pipeline. Moondream publishes it only in the Hugging Face
  transformers layout, so `scripts/download_parakeet_ultra_models.py` builds
  the NeMo checkpoint (`PARAKEET_MODELS_DIR/parakeet-ultra/parakeet-ultra.nemo`,
  2.5 GB) from it and the Parakeet v3 checkpoint; then enable
  `parakeet-ultra` under Enabled Models. Not offered on the macOS worker.
  Moondream's own runtime (Photon), which makes the smaller Parakeet Redux
  fast on CPUs, is proprietary and is not used. The language cannot be set,
  and on Czech the model sometimes switches into another language (see
  [Measuring accuracy](benchmark.md)); it is up to users whether they use it
  for important recordings.
- **Canary 1B v2**: needs the language chosen at upload. Each chunk is
  transcribed as speech windows of at most 20 s (Silero detector); on whole
  chunks the model dropped passages of meetings. Peak about 10 GB.
- **Qwen3-ASR 1.7B**: about 6 GB for the model itself, more while a long chunk
  is processed (see above). The model returns text without timestamps; segment
  times are estimated from sentence length and are approximate. Slow on long
  recordings.
- **Diarization (pyannote)**: runs on the whole recording in addition to
  transcription and adds noticeably to the processing time.
- **Live transcription** is available with `large-v3`, `turbo` and
  `whisperx-large-v3` locally, or Deepgram Nova-3 in the cloud.

## Windows

Installation: [Windows](installation.md#windows). Tested in December 2026 on one
computer: Windows 11 Pro, Ryzen 7 5700X, 32 GB RAM, RTX 5070 Ti 16 GB, Docker
Desktop 4.103 with WSL 2, code and data on drive `C:`.

- Worked: image build, sign-in, upload, transcription on the GPU with word
  alignment and diarization, editing, export, administration, live
  transcription with speakers, database backup and restore, automatic start
  after a restart, NVIDIA Parakeet, summaries with Ollama from the `ollama`
  profile (`qwen3:8b`, entirely on the GPU).
- WhisperX `large-v3` with diarization: a 39-second recording in about 31 s, a
  20-minute one in 2 min 20 s (synthetic Czech speech, one run each).
- Speed of six models on hour-long recordings: [measurements](#rtx-5070-ti).
- Not tested: Windows 10, Ollama installed directly on
  Windows, the Tailscale profile, computers without an NVIDIA GPU.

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

Docker Desktop (and colima) run containers in a Linux virtual machine that has
no access to the Apple GPU. On an Apple Silicon Mac, the web app, Postgres,
Redis and the other workers therefore run in Docker, while **the local
transcription worker runs natively on macOS** and uses the GPU through Apple
MLX (Metal) and PyTorch MPS. Without the native worker, transcription runs on
the CPU, roughly 3x to 13x slower (see [measurements](#mac-m2-pro)).

| Model | On macOS | Backend |
|---|---|---|
| Whisper `tiny` to `large-v3`, `turbo` | Yes | mlx-whisper (GPU) |
| WhisperX `large-v3` | Yes | mlx-whisper `large-v3` + pyannote diarization (GPU); no word alignment |
| NVIDIA Parakeet TDT 0.6B v3 | Yes | parakeet-mlx (GPU) |
| Phonon 2.5 | Yes, [optional](#phonon-macos) | fermion-research (CPU) |
| NVIDIA Canary 1B v2, Qwen3-ASR 1.7B | No | Not offered, no MLX port |
| Diarization (pyannote) | Yes | PyTorch MPS (GPU) |
| Live transcription | Yes, slower | faster-whisper on the CPU in the `web` container |

**1. Docker** with the macOS override (drops the NVIDIA GPU reservations,
disables the `celery-local` container, publishes Postgres and Redis on
`127.0.0.1` and limits the model choices to those that work on a Mac):

```bash
docker compose -f docker-compose.yml -f docker-compose.macos.yml up -d --build
```

Instead of `-f`, you can add
`COMPOSE_FILE=docker-compose.yml:docker-compose.macos.yml` to `.env`.

**2. Native worker** (Python 3.11 and ffmpeg from Homebrew). Do not create the
virtual environment in an iCloud-synced folder such as Desktop or Documents:
iCloud evicts files from it and imports then hang.

```bash
brew install python@3.11 ffmpeg
python3.11 -m venv .venv-macos
.venv-macos/bin/pip install -r requirements-macos.txt
scripts/macos-worker.sh
```

The script reads `.env` like the containers do (passwords,
`WHISPERX_HF_TOKEN`) and overrides only what differs on the host: Postgres and
Redis via `127.0.0.1`, `MEDIA_ROOT` and the model directories under
`DATA_DIR`, and `WHISPER_DEVICE=mps`. MLX models are downloaded on first use to
`DATA_DIR/models/mlx` (Whisper `turbo` 1.6 GB, `large-v3` 3.1 GB, Parakeet
2.5 GB); `WHISPER_LOCAL_FILES_ONLY` in `.env` applies to the containers only,
`MLX_LOCAL_FILES_ONLY=True` stops MLX model downloads.

The worker processes one job at a time in a single thread (`--pool=threads`)
because Metal does not survive `fork()`. A thread cannot be killed: a
cancelled transcription stops only when speech recognition ends, before
diarization (Phonon also stops during speech recognition). Retrying a single failed part (chunk) is not available on a Mac;
transcribe the file again.

<a id="phonon-macos"></a>
**3. Phonon 2.5 (optional).** A fast model that is strong on formal speech and
weaker on meetings (see [Models](../user/models.md)). Install it with:

```bash
scripts/setup_phonon.sh
```

The script creates a second virtual environment, `.venv-phonon` (1 GB), and
downloads the model to `DATA_DIR/models/phonon` (0.3 GB). Then restart the
worker; if a list is set under Enabled Models, tick `phonon-2.5` there. Until
the model is installed it is not offered, and a transcription never downloads
it.

- **Why a second environment:** the Phonon runtime needs `transformers` 5 and
  with it `huggingface-hub` 1.3 or newer, while pyannote.audio 3.4 in the
  worker needs `huggingface-hub` 0.x. The worker starts Phonon as a separate
  process, which returns all its memory when it ends and stops within seconds
  when the transcription is cancelled during speech recognition.
- **`FERMION_DEVICE`** in `.env` picks the engine: `cpu` (default) or `mlx`
  (then run the setup script again). Keep `cpu`: on an M2 Pro with 16 GB, ten
  minutes of audio took 9 s and 1.3 GB of memory on the CPU, but 15 s and
  10.6 GB on MLX. MLX memory grows with the length of the recording, and an
  hour-long recording filled the memory and then the disk with swap. On the CPU
  a 2-hour recording needed 1.6 GB.
- **`PHONON_VENV`** moves the environment elsewhere. Set it in `.env` so that
  the script and the worker both see it, and keep it outside the repository,
  otherwise it ends up in the Docker image.
- **Licence:** Phonon 2.5, Fermion Research, CC-BY-4.0, based on NVIDIA
  Parakeet TDT 0.6B v3. The runtime `fermion-research` is Apache-2.0.

For Ollama, install the native macOS application, which does use the Apple
GPU, and point `OLLAMA_BASE_URL` to `http://host.docker.internal:11434/v1`.
On a 16 GB Mac, the transcription model, the LLM and the system share one pool
of memory; choose a small model (8B or less) with a small context window.

**Troubleshooting:**

- If Redis or Postgres runs on the Mac itself (for example from Homebrew) on
  port 6379 or 5432, Docker does not publish the port and the worker would
  connect to the wrong server; jobs would stay pending. The script detects
  this and refuses to start. Set a free port in `.env`, for example
  `REDIS_HOST_PORT=6380` or `POSTGRES_HOST_PORT=55432`, and restart Docker.
- With colima instead of Docker Desktop, image pulls can hang at
  `load metadata` when `~/.docker/config.json` contains
  `"credsStore": "desktop"` and Docker Desktop is not running. Remove the key
  or start Docker Desktop.

MLX does not run on Intel Macs; use the CPU override described above.

# Results, December 2026

The transcripts behind the tables on the [Measuring accuracy](../../../user_manual/docs/admin/benchmark.en.md) page, so that anyone can score them again or compare their own model with them on the same alignment.

| Folder | Contents |
|---|---|
| `krysar/<model>.txt` | Transcripts of the Krysar recording |
| `parliament/<model>.txt` | Transcripts of the parliament recording |
| `meeting/<variant>/<model>.txt` | Transcripts of the meeting, one folder per audio variant |
| `fleurs/<run>.jsonl` | FLEURS cs_cz test hypotheses for the BuzzASR check (see `bench/fleurs/`) |
| `scores/` | Scorer output for all models (normaliser `cs-norm-1`, sha256 `acb04dcff2b6`) |

Model names:

| File name | Model | How it ran |
|---|---|---|
| `turbo-gpu` | Whisper large-v3-turbo | InkScriptio production path (faster-whisper, beam 5), RTX 3060 |
| `whisperx-large-v3-gpu` | WhisperX large-v3 | InkScriptio production path, RTX 3060 |
| `whisper-turbo-mlx` | Whisper large-v3-turbo | `mlx-whisper` with Silero VAD windows of at most 30 s, MacBook M2 Pro |
| `parakeet-ultra-gpu` | Parakeet Ultra | InkScriptio production path (branch `feat/proton-asr` at the time), RTX 3060 |
| `phonon25-cpu`, `phonon25-mlx` | Phonon 2.5 | Its own runtime, MacBook M2 Pro CPU or MLX |
| `canary-1b-v2-gpu` | Canary 1B v2 | InkScriptio production path before the fix for issue #9 (10-minute chunks) |
| `canary-1b-v2-win20-gpu` | Canary 1B v2 | The fix for issue #9: Silero VAD windows of at most 20 s |
| `parakeet-v3-gpu` | Parakeet TDT 0.6B v3 | InkScriptio production path, RTX 3060 |
| `parakeet-v3-mlx` | Parakeet TDT 0.6B v3 | `parakeet-mlx`, 120 s chunks, MacBook M2 Pro |
| `qwen3-asr-gpu` | Qwen3-ASR 1.7B | InkScriptio production path, RTX 3060 |
| `buzz-seq-gpu` | BuzzASR Czech (Whisper large-v3 fine-tune, revision `a008fcc7`) | faster-whisper, sequential 30 s windows, beam 5, no VAD, RTX 3060 (`bench/fleurs/longform.py` mode `seq`) |
| `buzz-vad-gpu` | BuzzASR Czech | faster-whisper `BatchedInferencePipeline` (Silero VAD chunks, beam 5, batch 8), RTX 3060 (mode `vad`) |
| `large-v3-vad-gpu` | Whisper large-v3 | Same as `buzz-vad-gpu`, as the baseline for the fine-tune |

To score everything again, from the repository root:

```sh
R=bench/results/2026-12
.venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref $R/krysar/*.txt
.venv-score/bin/python -I bench/parliament/score_parliament.py \
    bench/parliament/reference/parliament_v1.segments.json $R/parliament/*.txt --baseline $R/parliament/turbo-gpu.txt
.venv-score/bin/python -I bench/meeting/scripts/score_meeting.py \
    bench/meeting/reference/meeting_v2.segments.json $R/meeting --baseline turbo-gpu
```

The transcripts of the meeting are derived from the meeting audio and fall under its licence (CC BY-NC 4.0 with the evaluation permission, see `bench/meeting/DATASET.md`). The parliament transcripts are derived from ParCzech4Speech (CC BY, ÚFAL MFF UK). The FLEURS files contain the FLEURS reference text (CC BY 4.0, Google).

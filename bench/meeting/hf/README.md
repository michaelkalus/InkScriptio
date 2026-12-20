---
license: cc-by-nc-4.0
language:
- cs
pretty_name: Czech synthetic meeting ASR benchmark (meeting_v2)
task_categories:
- automatic-speech-recognition
tags:
- synthetic
- speech
- czech
- benchmark
- evaluation
- meeting
- diarization
size_categories:
- n<1K
---

# Czech synthetic meeting ASR benchmark (meeting_v2)

**Česky: [README.cs.md](README.cs.md)**

> **Synthetic speech. Evaluation only.** Every voice in this dataset is machine generated, and every person, company and number in it is invented. Do not use it to train models or to select checkpoints.

This is a 58-minute Czech business meeting with six speakers. We built it to compare speech recognition models on what makes real meetings hard:

- overlapping speech and short listener reactions,
- colloquial Czech, unfinished sentences and self-corrections,
- numbers, amounts, dates, invoice numbers and company IDs,
- English loan words,
- a German accent.

The same timeline is rendered in six versions, so a single reference serves all of them.

| File | Version |
|---|---|
| `audio/meeting_v2.wav` | Clean mix |
| `audio/meeting_v2.room.wav` | Room 7 × 5 × 3 m, RT60 0.5 s, one table microphone |
| `audio/meeting_v2.room_snr15.wav` | Room plus office noise at 15 dB SNR |
| `audio/meeting_v2.room_snr5.wav` | Room plus office noise at 5 dB SNR |
| `audio/meeting_v2.phone.wav` | Phone line (G.711) |
| `audio/meeting_v2.teams.wav` | Video call (Opus, packet loss, noise) |

All files are 16 kHz mono and 3,465.5 s long. Each one has a SHA-256 in `audio/SHA256SUMS`.

## Reference

- 442 lines and 90 short reactions, 532 clips, 7,470 words after normalisation. Overlapped speech takes 144 s.
- A person listened to every clip. Where the TTS voice said something other than the script, the reference follows what was actually said. `bench/meeting/reference.tsv` lists those clips.
- `bench/meeting/reference/` holds:
    - `meeting_v2.segments.json`: every clip with speaker, start, end, text and TTS source,
    - `meeting_v2.ref.txt`: the reference text,
    - `meeting_v2.rttm` and `meeting_v2.uem`: for diarization,
    - `meeting_v2.variants.json`: the parameters of the degraded versions.

## Score your model

Save one plain-text transcript per version as `hyp/<version>/<model>.txt`. The version name is the audio file name without `.wav`: `meeting_v2`, `meeting_v2.room`, and so on. Then run:

```sh
pip install -r bench/requirements-score.txt
python -I bench/meeting/scripts/score_meeting.py bench/meeting/reference/meeting_v2.segments.json hyp \
    [--baseline OTHER_MODEL] [--json results.json]
```

The scorer prints:

- WER at two levels: `raw`, and `norm`, where numbers written in words and in digits count as equal,
- a 95 % bootstrap interval over the 12 blocks of the script,
- CER,
- WER per TTS source and for short reactions,
- with `--baseline`, paired differences against the baseline model.

Results are comparable only when the normaliser hash printed by the scorer is the same. You can test the normaliser with:

```sh
python -I bench/scripts/normalize_cs.py --test bench/scripts/normalize_cs_tests.tsv
```

## Voices

| Speaker | Source | Voice |
|---|---|---|
| S1, S3 | Google Cloud TTS, Chirp 3 HD | Aoede, Leda |
| S2, S4 | ElevenLabs `eleven_v4` | Library voices "Karel - Czech Broadcast Reporter", "HoMar - Friendly" |
| S5, S6 | ZONOS3-Mini (Zyphra, Apache-2.0) | Built-in voice `wolfgang`; a mix of three embeddings (not a clone of a real person) |

## Licence

- **The script, the reference and the timeline files** are licensed under CC BY-NC 4.0.
- **Additional permission:** anyone, companies included, may use the dataset to evaluate any model, commercial models too, and may publish the results with attribution.
- **The audio** was made with the providers listed above, and their terms apply alongside our licence. The ElevenLabs terms forbid using the output to develop competing products or models. The Google Cloud terms forbid using it to train a competing speech synthesis system.
- **Not allowed:**
    - training or fine-tuning on this data, or selecting checkpoints or settings with it,
    - building speech synthesis or voice cloning with it,
    - selling the dataset,
    - presenting the voices as real people.

Full details, including the table of what is allowed, are in `bench/meeting/DATASET.md`.

Attribution: "InkScriptio synthetic Czech meeting benchmark (meeting_v2)", https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench

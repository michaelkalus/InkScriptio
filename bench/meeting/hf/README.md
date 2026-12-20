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

> **Synthetic speech. Evaluation only.** Every voice is machine generated, and every person, company and number is invented. Do not train on it, and do not use it to select checkpoints.

This repository holds **only the audio** of the meeting test set from [InkScriptio](https://github.com/michaelkalus/InkScriptio).

The reference, the timeline, the RTTM, the scoring scripts, the results and the full dataset card all live in the InkScriptio repository, which is their single source: [`bench/meeting/`]({{GITHUB}}/tree/{{GIT_REF}}/bench/meeting). This upload matches commit `{{GIT_REF}}`.

The recording is a 58-minute Czech business meeting with six speakers. It includes:

- overlapping speech and short reactions,
- colloquial Czech,
- numbers, amounts, dates and IDs,
- English loan words,
- a German accent.

There are six versions of the same timeline, so one reference serves all of them. Every file is 16 kHz mono and 3,465.5 s long, and has a SHA-256 in `SHA256SUMS`.

| File | Version |
|---|---|
| `audio/meeting_v2.wav` | Clean mix |
| `audio/meeting_v2.room.wav` | Room 7 × 5 × 3 m, RT60 0.5 s, one table microphone |
| `audio/meeting_v2.room_snr15.wav` | Room plus office noise at 15 dB SNR |
| `audio/meeting_v2.room_snr5.wav` | Room plus office noise at 5 dB SNR |
| `audio/meeting_v2.phone.wav` | Phone line (G.711) |
| `audio/meeting_v2.teams.wav` | Video call (Opus, packet loss, noise) |

## Score a model

```sh
git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio && git checkout {{GIT_REF}}
pip install -r bench/requirements-score.txt
# transcribe each file into hyp/<file name without .wav>/<model>.txt, then:
python -I bench/meeting/scripts/score_meeting.py bench/meeting/reference/meeting_v2.segments.json hyp
```

Method and results: [Measuring accuracy]({{GITHUB}}/blob/{{GIT_REF}}/user_manual/docs/admin/benchmark.en.md).

## Licence

- The audio and the InkScriptio reference files are licensed under **CC BY-NC 4.0**.
- **Additional permission:** anyone, companies included, may evaluate any model with this set, commercial models too, and may publish the results with attribution.
- The voices come from Google Cloud TTS (S1, S3), ElevenLabs (S2, S4) and ZONOS3-Mini (S5, S6), and the providers' terms apply alongside our licence.
- **Not allowed:**
    - training or fine-tuning on this data, or selecting checkpoints with it,
    - building speech synthesis or voice cloning with it,
    - selling the dataset,
    - presenting the voices as real people.

The full terms are in [DATASET.md]({{GITHUB}}/blob/{{GIT_REF}}/bench/meeting/DATASET.md).

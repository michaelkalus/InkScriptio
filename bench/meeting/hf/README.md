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

## About InkScriptio

[InkScriptio](https://github.com/michaelkalus/InkScriptio) is an open-source (MIT), self-hosted application for transcribing and summarizing recordings. It runs on your own server or Mac, and the recordings never have to leave your infrastructure. It offers several local speech-to-text models (Whisper, NVIDIA Parakeet and Canary, Qwen3-ASR and others) and, optionally, cloud services.

We built this benchmark to decide, on evidence, which model InkScriptio should use by default for Czech. We publish it so that anyone can check our numbers and measure any other model in the same way.

## What is here

This repository holds **only the audio** of the meeting test set.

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

## Run the whole benchmark (all three sets)

The meeting is one of three one-hour test sets. Each covers a different kind of speech, so no single set decides the ranking:

| Set | Speech | Where the audio comes from |
|---|---|---|
| Krysar | Audiobook: one reader, read speech | Built from the public-domain LibriVox recording by `bench/krysar/build_audio.py` |
| Meeting | Synthetic dialogue, 6 speakers, 6 versions | **This repository** |
| Parliament | Real speeches of 30 members of the Czech Chamber of Deputies | Built from ParCzech4Speech (ÚFAL MFF UK, CC BY) by `bench/parliament/build_audio.py` |

The full procedure is in [`bench/README.md`]({{GITHUB}}/blob/{{GIT_REF}}/bench/README.md#run-the-whole-benchmark). In short:

```sh
git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio && git checkout {{GIT_REF}}
python3 -m venv .venv-score && .venv-score/bin/pip install -r bench/requirements-score.txt numpy huggingface_hub

# 1. audio (the builders check every download and print the SHA-256 of the result)
python3 -I bench/krysar/build_audio.py /tmp/krysar krysar60.wav
.venv-score/bin/python -I bench/parliament/build_audio.py /tmp/parczech bench/parliament/selection.tsv parliament_v1.wav
.venv-score/bin/hf download InkScriptio/czech-meeting-asr-bench --repo-type dataset --local-dir meeting
(cd meeting && shasum -a 256 -c SHA256SUMS)

# 2. transcribe every file with your model into plain text:
#    hyp_krysar/<model>.txt, hyp_parl/<model>.txt, hyp_meeting/<file name without .wav>/<model>.txt

# 3. score
.venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref hyp_krysar/*.txt
.venv-score/bin/python -I bench/meeting/scripts/score_meeting.py bench/meeting/reference/meeting_v2.segments.json hyp_meeting
.venv-score/bin/python -I bench/parliament/score_parliament.py bench/parliament/reference/parliament_v1.segments.json hyp_parl/*.txt
```

Each scorer prints WER and CER at two levels (`raw`, and `norm` with the Czech normaliser), a 95 % confidence interval, and the normaliser hash. Results can be compared only when the hash matches.

## Score only the meeting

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

# Measuring model accuracy

This page explains how we measure the accuracy and speed of Czech speech-to-text models, and how anyone can repeat the measurement. The same steps work for any model, including models that InkScriptio does not offer.

The scripts and data are in the [`bench/`](https://github.com/michaelkalus/InkScriptio/tree/dev/bench) folder of the repository. The scoring needs only a plain-text transcript, so it does not matter which model produced it or what hardware it ran on.

## What we measure

| Set | Content | Length | What it shows |
|---|---|---|---|
| **Krysar** | A LibriVox audiobook (Viktor Dyk, public domain) read by one reader | 60 min | Read speech, older Czech, proper names |
| **Meeting** | A synthetic meeting of a fictional company: 6 speakers, 5 degraded variants | 58 min | Dialogue, overlapping speech, colloquial Czech, numbers, a foreign accent, room echo, noise, phone audio |
| **Parliament** | Real speeches by 30 members of the Chamber of Deputies, 2014-2023 (ParCzech4Speech) | 60 min | Real people, a debating chamber and its PA system, less scripted speech, many voices |

The main metric is **WER**, the word error rate. It counts substituted, deleted and inserted words, divided by the number of words in the reference. **CER** is the same measure counted in characters. Lower is better.

## How we got the results

### Krysar

- **Audio:** the first 3,600 s of `krysar_2007_librivox` from archive.org. `bench/krysar/build_audio.py` downloads chapters 1-13 and checks them against the SHA-1 checksums that archive.org publishes. It then joins them into a 16 kHz mono WAV and prints the SHA-256 of the samples. The expected value is `e71d6d3bb6b4d5c13f1737c5fa543b74c629956ebc449461eb623a8ce329ac2a` (checked with ffmpeg 8.1).
- **Reference:** the Wikisource text of chapters I-XI. It also includes what the reader says aloud on top of the book text:
    - the LibriVox announcements before and after each chapter,
    - the start of chapter XII, which still falls inside the 60 minutes.

    That gives 7,407 words. Nothing is removed from the transcript.

!!! note "The exact audio matters"
    One model, one recording, two different MP3 decodes: WER 16.6 % on one and 15.8 % on the other. For that reason every published number comes from the same audio build, the one `build_audio.py` creates. Use that script when you compare with our numbers.

### Meeting

The script is written to contain what makes real meetings hard:

- numbers, amounts, dates, invoice numbers and company IDs,
- English loan words and abbreviations,
- colloquial Czech, unfinished sentences and self-corrections,
- a German accent,
- interruptions and short reactions ("jo", "přesně").

The voices come from three TTS sources, two speakers each: Google Chirp 3 HD, ElevenLabs `eleven_v4` and ZONOS3-Mini. This lets the error be reported per source.

Steps:

1. **Round-trip check.** Every line was transcribed again with Whisper. Lines that the voice garbled were generated again with another seed.
2. **Listening check.** A person listened to all 532 clips and compared each one with its text. Where the voice said something else, the reference was changed to match what was heard. That happened for five lines.
3. **Assembly.** `assemble.py` places the clips on a timeline:
    - a different level for each speaker,
    - overlapping turns for 40 % of speaker changes,
    - 90 short reactions from other speakers placed inside longer lines.

    Every random choice is seeded, so the same inputs give a byte-identical result.
4. **Degraded variants.** `degrade.py` renders five variants on the same timeline, so one reference serves all of them:

    | Variant | What it simulates |
    |---|---|
    | `room` | A 7 × 5 × 3 m room with 0.5 s reverberation and one table microphone |
    | `room_snr15` | The same plus office noise at 15 dB SNR |
    | `room_snr5` | The same plus office noise at 5 dB SNR |
    | `phone` | A phone line (G.711) |
    | `teams` | A video call (Opus, packet loss, noise) |

The full description and the licence are in [`bench/meeting/DATASET.md`](https://github.com/michaelkalus/InkScriptio/blob/dev/bench/meeting/DATASET.md). The set is **for evaluation only**. A model that was trained on it, or selected with it, can no longer be compared on it fairly.

### Parliament

- **Audio:** the test split of [ParCzech4Speech](https://huggingface.co/datasets/ufal/parczech4speech-unsegmented) (ÚFAL MFF UK, CC BY). We took one speech from each of the 30 speakers, at most its first 140 s. `bench/parliament/select.py` makes the seeded choice, and its output, `selection.tsv`, is in the repository. `build_audio.py` downloads the data at a pinned revision, checks the checksums and builds a one-hour recording.
- **Reference:** the official stenographic record. It is not word-for-word: hesitations and repetitions are left out, and every model is counted wrong for transcribing them.
- **Bias:** the corpus was aligned and filtered with WhisperX. Passages where Whisper failed were partly left out, so the set may slightly favour Whisper. Details are in [`bench/parliament/README.md`](https://github.com/michaelkalus/InkScriptio/blob/dev/bench/parliament/README.md).

### Scoring

- **Two normalisation levels.**
    - `raw`: lower case, no punctuation.
    - `norm`: on top of `raw`:
        - numbers written in words and in digits become one form ("dvanáct tisíc čtyři sta", "12 400" and "12400" are equal),
        - units get one spelling (per cent, Kč, ×),
        - fillers (ehm, hm) are dropped.

      Colloquial forms such as "bysme" or "novej" are left as they are.

    The normaliser `cs-norm-1` has its own tables and 67 tests. Every output prints its version and hash, so you can tell whether two numbers were produced the same way.
- **One alignment per transcript.** Each error is assigned to the clip it belongs to. That gives the error per TTS source, per speaker and per clip kind (lines or short reactions).
- **95 % confidence interval.** It is a bootstrap over the Krysar chapters, over the 12 blocks of the meeting script, or over the 30 parliament speeches. The difference between two models is computed paired, on the same resampled blocks. We do not treat a difference as shown when its interval contains zero.
- **Self-check.** Scoring the reference itself as a transcript must give 0.0 %. CI runs this, together with the normaliser tests, on every change.

### How we ran the models

| Machine | Models | Script |
|---|---|---|
| MacBook Pro M2 Pro (MLX) | Whisper large-v3-turbo (`mlx-whisper`), Phonon 2.5 (MLX and CPU), Parakeet TDT 0.6B v3 (`parakeet-mlx`, 120 s chunks) | `bench/meeting/scripts/run_mac.py` |
| Intel i7-10700 + RTX 3060 12 GB | InkScriptio's production functions inside the `celery-local` container, with the same chunking and diarization as a real transcription | `bench/scripts/run_server.py` |
| The same CPU, no GPU | Phonon 2.5 (`FERMION_DEVICE=cpu`) | `bench/scripts/run_phonon_cpu.sh` |

Whisper on the Mac runs the way InkScriptio runs it: the Silero detector finds speech, the speech is split into windows of at most 30 s, and each window is decoded on its own (`mlx_whisper_vad.py`). Decoding the whole file in one pass skipped 310 words on Krysar (WER 15.3 % instead of 12.1 %), and with the default settings it looped on the meeting.

## Results: meeting, Mac (MLX)

WER `norm` [95 % interval]. The "lines" column leaves out the short reactions: almost no model transcribes them, and their WER is above 90 %.

| Model | Clean | Room | Noise 15 dB | Noise 5 dB | Phone | Video call | Lines (clean) | Time (clean) |
|---|---|---|---|---|---|---|---|---|
| Whisper large-v3-turbo (MLX) | **7.2 %** [6.2-8.3] | **9.6 %** | **10.9 %** | **14.7 %** | **9.3 %** | **13.3 %** | 5.9 % | 2 min 33 s |
| Phonon 2.5 (CPU) | 11.1 % [9.7-12.5] | 12.6 % | 14.0 % | 17.6 % | 12.8 % | 15.5 % | 9.8 % | 44 s |
| Phonon 2.5 (MLX) | 11.4 % [9.9-13.0] | 12.7 % | 13.9 % | 17.2 % | 12.6 % | 15.3 % | 10.1 % | 2 min 37 s |
| Parakeet TDT 0.6B v3 (MLX) | 23.0 % [21.5-24.6] | 23.2 % | 28.3 % | 36.9 % | 22.7 % | 31.2 % | 21.8 % | 1 min 2 s |

Phonon is worse than Whisper by 2.0 to 3.9 points in all six versions, and the difference is shown: no paired interval contains zero. On the CPU, however, Phonon is 3.5 times faster. Parakeet is worse by 13 to 22 points. Part of Parakeet's loss on the Mac is probably due to the 2-minute chunks in `parakeet-mlx`.

Krysar on the Mac, WER `norm` [95 % interval]:

| Model | WER | CER | Missing words | Time |
|---|---|---|---|---|
| Whisper large-v3-turbo (MLX) | **12.1 %** [10.4-13.7] | 2.9 % | 61 | 2 min 39 s |
| Phonon 2.5 (CPU) | 15.8 % [14.1-17.8] | 3.7 % | 86 | 43 s |
| Phonon 2.5 (MLX) | 15.9 % [14.3-17.9] | 3.7 % | 87 | 3 min |
| Parakeet TDT 0.6B v3 (MLX) | 21.3 % [19.5-23.8] | 5.8 % | 154 | 1 min 15 s |

## Repeat the measurement or test your own model

1. **Get the repository and the scoring environment:**

    ```sh
    git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio
    python3 -m venv .venv-score && .venv-score/bin/pip install -r bench/requirements-score.txt
    python3 -I bench/scripts/normalize_cs.py --test bench/scripts/normalize_cs_tests.tsv
    ```

2. **Prepare the audio.**
    - Krysar: run `python3 -I bench/krysar/build_audio.py /tmp/krysar krysar60.wav` and check that the printed sample SHA-256 matches the value on this page.
    - Meeting: download the audio files from [Hugging Face](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench) and check them against the checksums in `DATASET.md`, which also explains how to rebuild the audio from the clips.

3. **Transcribe with any model.** Save each result as plain UTF-8 text, one file per recording. Formatting, line breaks and punctuation do not matter. For the meeting, use the layout `hyp/<variant>/<model>.txt`, where the variant is `meeting_v2` (clean), `meeting_v2.room`, `meeting_v2.room_snr15`, `meeting_v2.room_snr5`, `meeting_v2.phone` or `meeting_v2.teams`.

4. **Score:**

    ```sh
    .venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref my_model.txt
    .venv-score/bin/python -I bench/meeting/scripts/score_meeting.py \
        bench/meeting/reference/meeting_v2.segments.json hyp --baseline my_model --json results.json
    ```

5. **Compare** with the tables above. Numbers are comparable only when the normaliser hash in the output matches.

Results are welcome as an issue or a pull request. Please include:

- the model and its version,
- the settings (language, decoding, chunk length),
- the hardware,
- the run time,
- the output of both scorers.

## Limits

- The meeting is synthetic. The voices are cleaner and more regular than real people, so the absolute WER on a real meeting will be higher. The set is mainly for **ranking models** and for showing how they cope with echo, noise and transmission.
- Krysar is read speech by one reader. The recording is public, so some models may have seen it during training.
- One of the voice providers (ElevenLabs) also sells speech recognition. The per-source columns show whether its model gains from that.
- Each measurement is a single run. Models that run deterministically give the same transcript on a rerun; we checked this for Phonon.

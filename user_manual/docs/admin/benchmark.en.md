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
| Intel i7-10700 + RTX 3060 12 GB | InkScriptio's production functions inside the `celery-local` container (Whisper large-v3-turbo, WhisperX large-v3, Parakeet TDT 0.6B v3, Canary 1B v2, Qwen3-ASR), with the same chunking as a real transcription; also Parakeet Ultra from a development branch and BuzzASR through faster-whisper | `bench/scripts/run_server.py` |
| The same CPU, no GPU | Phonon 2.5 (`FERMION_DEVICE=cpu`) | `bench/scripts/run_phonon_cpu.sh` |

Whisper on the Mac runs the way InkScriptio runs it: the Silero detector finds speech, the speech is split into windows of at most 30 s, and each window is decoded on its own (`mlx_whisper_vad.py`). Decoding the whole file in one pass skipped 310 words on Krysar (WER 15.3 % instead of 12.1 %), and with the default settings it looped on the meeting.

## Results

All numbers are WER `norm`, with the 95 % confidence interval in square brackets. Bold marks the best model in a column. Measured in December 2026.

An asterisk after the machine means InkScriptio does not offer the model yet:

- **Parakeet Ultra** is on a development branch.
- **Phonon 2.5** was run on its own.
- **BuzzASR** is a third-party fine-tune of Whisper large-v3. We measured it to compare with the numbers its authors publish (see [below](#comparison-with-official-benchmarks)).

### Summary

| Model | Meeting, clean | Meeting, noise 5 dB | Krysar | Parliament |
|---|---|---|---|---|
| Whisper large-v3-turbo (Mac, MLX) | **7.2 %** [6.2-8.3] | 14.7 % | 12.1 % [10.4-13.7] | 9.0 % [8.0-10.0] |
| BuzzASR Czech (GPU*) | 8.3 % [7.0-9.7] | 14.5 % | 13.6 % [12.2-15.6] | 9.0 % [7.9-10.2] |
| WhisperX large-v3 (InkScriptio, GPU) | 8.6 % [6.4-11.3] | **13.3 %** | 12.5 % [10.5-15.4] | 9.0 % [7.4-11.2] |
| Parakeet Ultra (GPU*) | 8.7 % [7.7-9.8] | 14.6 % | 13.1 % [11.8-14.6] | 12.7 % [8.3-18.7] |
| Whisper large-v3-turbo (InkScriptio, GPU) | 8.8 % [7.0-11.2] | 14.3 % | 12.0 % [10.4-13.7] | 8.8 % [7.7-10.0] |
| BuzzASR Czech, VAD (GPU*) | 8.9 % [7.3-10.3] | 17.1 % | 14.0 % [12.0-16.3] | 8.1 % [6.8-9.6] |
| Whisper large-v3, VAD (GPU) | 10.2 % [7.8-13.1] | 15.1 % | **11.3 %** [10.0-12.7] | 7.9 % [7.0-8.8] |
| Phonon 2.5 (CPU*) | 11.1 % [9.7-12.5] | 17.6 % | 15.8 % [14.1-17.8] | 7.5 % [6.7-8.3] |
| Phonon 2.5 (Mac, MLX*) | 11.4 % [9.9-13.0] | 17.2 % | 15.9 % [14.3-17.9] | **7.4 %** [6.7-8.1] |
| Canary 1B v2, fixed (InkScriptio, GPU) | 12.5 % [10.7-14.2] | 18.2 % | 16.8 % [14.9-18.5] | 8.5 % [7.5-9.6] |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 14.8 % [13.0-16.7] | 28.4 % | 19.0 % [17.7-20.8] | 13.4 % [11.7-15.2] |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 23.0 % [21.5-24.6] | 36.9 % | 21.3 % [19.5-23.8] | 14.1 % [12.3-16.2] |
| Canary 1B v2, before the fix (InkScriptio, GPU) | 29.6 % [25.1-34.2] | 31.3 % | 19.2 % [17.1-21.8] | 10.1 % [8.3-12.3] |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 76.1 % [64.6-86.5] | 93.8 % | 60.1 % [58.3-61.8] | 66.5 % [61.1-72.2] |

- **Whisper (turbo and WhisperX)** is the most even choice across all three sets. The differences between turbo on the GPU, turbo on the Mac and WhisperX mostly lie within the confidence interval. On the clean meeting, turbo on the Mac is better by a shown 1.6 points.
- **Phonon 2.5** is the best model on Parliament, 1.4 points better than Whisper turbo [-2.2, -0.5]. On the meeting and Krysar, however, it is 2 to 4 points worse. On the MacBook's CPU it is 3.5 times faster than Whisper on the Mac's GPU, which makes it a candidate model for machines without a graphics card (issue #62).
- **Parakeet Ultra** matches Whisper on the meeting and Krysar, but on Parliament it failed on two of the thirty speeches. In one it switched to Lithuanian and Polish in the middle of a sentence ("tato uprava satyka vyukteriausia..."). In the other it garbled the start of the speech at the border of a 10-minute chunk. On the other 28 speeches it is on a par with Whisper. Those two failures are why its interval [8.3-18.7] is so wide.
- **Canary 1B v2** used to drop whole passages: 26 gaps of 8 to 31 s on the meeting, 7 minutes of speech in total. The cause was decoding 10-minute chunks in one go. The fix ([PR #69](https://github.com/michaelkalus/InkScriptio/pull/69), [issue #67](https://github.com/michaelkalus/InkScriptio/issues/67)) splits the speech with the Silero detector into windows of at most 20 s. The meeting WER fell from 29.6 % to 12.5 %, and on Parliament Canary is now on a par with Whisper.
- **Parakeet TDT 0.6B v3** is 4 to 14 points worse than Whisper. On the Mac (`parakeet-mlx`, 120 s chunks) it is worse still.
- **BuzzASR** (Whisper large-v3 fine-tuned on FLEURS and Common Voice) matches Whisper turbo on the meeting and on Parliament and is worse on Krysar. On FLEURS we reproduced the WER its authors report, but we see no gain over Whisper without fine-tuning (see [below](#comparison-with-official-benchmarks)).
- **Qwen3-ASR 1.7B** is not usable for Czech. Its output is phonetically garbled ("křesář" instead of "krysař"), it drops whole passages and it invents an opening sentence.

### Meeting by variant

The "lines" column leaves out the short reactions: almost no model transcribes them, and their WER is above 90 %.

| Model | Clean | Room | Noise 15 dB | Noise 5 dB | Phone | Video call | Lines (clean) | CER (clean) |
|---|---|---|---|---|---|---|---|---|
| Whisper large-v3-turbo (Mac, MLX) | **7.2 %** | 9.6 % | 10.9 % | 14.7 % | 9.3 % | 13.3 % | 5.9 % | 3.6 % |
| BuzzASR Czech (GPU*) | 8.3 % | 10.1 % | 12.0 % | 14.5 % | 9.6 % | 13.5 % | 7.0 % | 4.9 % |
| WhisperX large-v3 (InkScriptio, GPU) | 8.6 % | **9.5 %** | **10.3 %** | **13.3 %** | 8.8 % | **11.4 %** | 7.4 % | 5.4 % |
| Parakeet Ultra (GPU*) | 8.7 % | 10.4 % | 11.6 % | 14.6 % | 9.3 % | 12.9 % | 7.4 % | 4.9 % |
| Whisper large-v3-turbo (InkScriptio, GPU) | 8.8 % | 10.1 % | 11.3 % | 14.3 % | **8.5 %** | 11.9 % | 7.5 % | 5.4 % |
| BuzzASR Czech, VAD (GPU*) | 8.9 % | 11.2 % | 12.3 % | 17.1 % | 9.0 % | 13.3 % | 7.6 % | 5.6 % |
| Whisper large-v3, VAD (GPU) | 10.2 % | 10.3 % | 12.0 % | 15.1 % | 9.0 % | 13.6 % | 9.0 % | 7.0 % |
| Phonon 2.5 (CPU*) | 11.1 % | 12.6 % | 14.0 % | 17.6 % | 12.8 % | 15.5 % | 9.8 % | 6.9 % |
| Phonon 2.5 (Mac, MLX*) | 11.4 % | 12.7 % | 13.9 % | 17.2 % | 12.6 % | 15.3 % | 10.1 % | 7.1 % |
| Canary 1B v2, fixed (InkScriptio, GPU) | 12.5 % | 13.0 % | 14.0 % | 18.2 % | 13.5 % | 14.9 % | 11.2 % | 9.0 % |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 14.8 % | 18.4 % | 21.2 % | 28.4 % | 16.3 % | 23.6 % | 13.6 % | 9.5 % |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 23.0 % | 23.2 % | 28.3 % | 36.9 % | 22.7 % | 31.2 % | 21.8 % | 15.8 % |
| Canary 1B v2, before the fix (InkScriptio, GPU) | 29.6 % | 24.0 % | 26.2 % | 31.3 % | 24.6 % | 28.9 % | 28.6 % | 26.3 % |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 76.1 % | 85.1 % | 87.3 % | 93.8 % | 77.6 % | 93.1 % | 75.7 % | 59.1 % |

The ranking of the models is stable across the variants. Echo and noise make all models worse by about the same amount, except Parakeet v3, which loses more in noise (from 14.8 % to 28.4 %).

### Krysar

| Model | WER | CER | Missing words |
|---|---|---|---|
| Whisper large-v3, VAD (GPU) | **11.3 %** [10.0-12.7] | 2.5 % | 58 |
| Whisper large-v3-turbo (InkScriptio, GPU) | 12.0 % [10.4-13.7] | 2.9 % | 76 |
| Whisper large-v3-turbo (Mac, MLX) | 12.1 % [10.4-13.7] | 2.9 % | 61 |
| WhisperX large-v3 (InkScriptio, GPU) | 12.5 % [10.5-15.4] | 3.5 % | 120 |
| Parakeet Ultra (GPU*) | 13.1 % [11.8-14.6] | 3.0 % | 63 |
| BuzzASR Czech (GPU*) | 13.6 % [12.2-15.6] | 3.9 % | 103 |
| BuzzASR Czech, VAD (GPU*) | 14.0 % [12.0-16.3] | 4.4 % | 139 |
| Phonon 2.5 (CPU*) | 15.8 % [14.1-17.8] | 3.7 % | 86 |
| Phonon 2.5 (Mac, MLX*) | 15.9 % [14.3-17.9] | 3.7 % | 87 |
| Canary 1B v2, fixed (InkScriptio, GPU) | 16.8 % [14.9-18.5] | 4.4 % | 120 |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 19.0 % [17.7-20.8] | 5.0 % | 153 |
| Canary 1B v2, before the fix (InkScriptio, GPU) | 19.2 % [17.1-21.8] | 6.9 % | 271 |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 21.3 % [19.5-23.8] | 5.8 % | 154 |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 60.1 % [58.3-61.8] | 24.3 % | 612 |

### Parliament

| Model | WER | CER | Missing words |
|---|---|---|---|
| Phonon 2.5 (Mac, MLX*) | **7.4 %** [6.7-8.1] | 2.4 % | 50 |
| Phonon 2.5 (CPU*) | 7.5 % [6.7-8.3] | 2.5 % | 54 |
| Whisper large-v3, VAD (GPU) | 7.9 % [7.0-8.8] | 2.7 % | 50 |
| BuzzASR Czech, VAD (GPU*) | 8.1 % [6.8-9.6] | 3.0 % | 72 |
| Canary 1B v2, fixed (InkScriptio, GPU) | 8.5 % [7.5-9.6] | 3.6 % | 117 |
| Whisper large-v3-turbo (InkScriptio, GPU) | 8.8 % [7.7-10.0] | 3.0 % | 31 |
| BuzzASR Czech (GPU*) | 9.0 % [7.9-10.2] | 3.5 % | 80 |
| Whisper large-v3-turbo (Mac, MLX) | 9.0 % [8.0-10.0] | 3.3 % | 30 |
| WhisperX large-v3 (InkScriptio, GPU) | 9.0 % [7.4-11.2] | 4.1 % | 133 |
| Canary 1B v2, before the fix (InkScriptio, GPU) | 10.1 % [8.3-12.3] | 5.1 % | 187 |
| Parakeet Ultra (GPU*) | 12.7 % [8.3-18.7] | 5.1 % | 101 |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 13.4 % [11.7-15.2] | 5.1 % | 130 |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 14.1 % [12.3-16.2] | 5.2 % | 159 |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 66.5 % [61.1-72.2] | 39.1 % | 1375 |

Paired comparison with Whisper turbo (GPU): Phonon (-1.4 and -1.5 points) and Whisper large-v3 with batched decoding (-1.0 [-1.8, -0.1]) are shown to be better, and Parakeet v3 (+4.5) and Qwen3-ASR are shown to be worse. For Parakeet Ultra (+3.9 [-0.5, +9.8]) and the fixed Canary (-0.3 [-1.4, +0.8]) the difference is not shown.

### Speed

Transcription only, no diarization:

| Model | Machine | Time for the 58-minute meeting |
|---|---|---|
| Whisper large-v3-turbo | RTX 3060 | 1 min 55 s |
| Canary 1B v2, fixed | RTX 3060 | 1 min 57 s (peak 9.6 GiB VRAM) |
| Phonon 2.5 | MacBook M2 Pro, CPU | 44 s |
| Parakeet TDT 0.6B v3 | MacBook M2 Pro, MLX | 1 min 2 s |
| Whisper large-v3-turbo | MacBook M2 Pro, MLX | 2 min 33 s |
| Phonon 2.5 | MacBook M2 Pro, MLX | 2 min 37 s |

### Diarization

We measured speaker recognition (pyannote 3.1, the model InkScriptio uses) on the clean meeting. The metric is DER: the share of time given to the wrong speaker, missed speech and falsely detected speech. It is reported without tolerance and with a tolerance of 0.25 s at the edges of each turn. The default settings are measured by `bench/scripts/diar_bench.py`. The longer segmentation step was set through `pipeline._segmentation.step`.

| Setting | Machine | Time | DER | Speakers found (6 real) |
|---|---|---|---|---|
| Default (segmentation step 1 s) | RTX 3060 | 1 min 40 s | 10.1 % / 4.7 % | 7 |
| Default (segmentation step 1 s) | i7-10700, CPU | 34 min 52 s | 10.1 % / 4.7 % | 7 |
| **Segmentation step 2.5 s** | i7-10700, CPU | **13 min 48 s** | **10.0 % / 4.8 %** | **6** |
| Segmentation step 5 s | i7-10700, CPU | 6 min 54 s | 12.3 % / 7.3 % | 6 |

A longer segmentation step makes diarization on the CPU 2.5 times faster without hurting accuracy. On the variant with echo and 15 dB noise, DER is 13.6 % / 7.6 %. The alternative, sherpa-onnx with TitaNet, was worse (DER 14.1 % / 8.1 %, 9 speakers) and not faster.

## Comparison with official benchmarks

Model makers usually report results on FLEURS and Common Voice. These sets differ from our measurement in several ways:

- **Short read sentences.** The clips are 3–30 s long, cut in advance and read from a text. The model never has to split a long recording, so dropped passages, errors at chunk borders and drifting into another language do not show up at all. These are exactly the errors we saw on long recordings (Canary before the fix, Parakeet Ultra).
- **Simple normalisation.** Lower case and no punctuation. Numbers are not unified: FLEURS spells numbers out, models write digits, and every such word counts as an error.
- **One number without a confidence interval.** A difference of a few tenths of a point cannot be told apart from chance.
- **Training and test data from the same source.** A model fine-tuned on the training split of FLEURS and Common Voice is tested on the test split of the same corpus, with the same kind of recordings, microphones and texts.
- **Decoding settings differ.** Greedy decoding, beam search, repetition penalty. As the table below shows, the setting alone moves WER by 3–5 points.

That is why our sets give different numbers. They are meant to show how a model copes with a real one-hour recording.

### BuzzASR: can the authors' results be reproduced?

[BuzzASR Czech](https://huggingface.co/BuzzASR/czech) is Whisper large-v3 fine-tuned on FLEURS and Common Voice 25 (MIT licence, revision `a008fcc7`). On the model card the authors report CER 3.13 % and WER 12.07 % on FLEURS, against 3.37 % CER for Whisper large-v3 without fine-tuning.

We measured on the whole FLEURS cs_cz test set (723 clips, 147 minutes) with their normalisation (lower case, remove every character except letters, digits, apostrophe and hyphen), corpus-level WER and CER with `jiwer`. Our normaliser `cs-norm-1` gives results that differ by at most 0.3 points.

| Model and decoding | CER | WER |
|---|---|---|
| BuzzASR, authors' figure | 3.13 % | 12.07 % |
| BuzzASR, beam 5 (faster-whisper) | 3.62 % | 12.21 % |
| Whisper large-v3, beam 5 | 4.09 % | **11.26 %** |
| Whisper large-v3-turbo, beam 5 | **3.31 %** | 11.52 % |
| BuzzASR, greedy with repetition penalty 1.2 (authors' script) | 5.00 % | 17.24 % |
| Whisper large-v3, greedy with repetition penalty 1.2 | 4.03 % | 14.02 % |

- **We reproduced the authors' WER** (12.2 % against 12.07 %); our CER is half a point higher.
- **BuzzASR is not clearly better than Whisper without fine-tuning.** Its CER is lower but its WER is higher. Whisper large-v3-turbo beats it on FLEURS in both CER and WER. The authors' own combined table (FLEURS and Common Voice together) already shows CER 3.41 % against 3.07 % for Whisper without fine-tuning.
- **The decoding of the authors' script** (greedy, repetition penalty 1.2) makes both models worse, BuzzASR more so. Probably because the penalty also hits word pieces that legitimately repeat in Czech.

On our long recordings we ran BuzzASR twice. First with sequential decoding without a speech detector (faster-whisper, beam 5). Then with batched decoding of speech-detector chunks, the same way as Whisper large-v3 without fine-tuning for comparison:

| Model | Meeting, clean | Krysar | Parliament | Time for the 58-min meeting (RTX 3060) |
|---|---|---|---|---|
| Whisper large-v3-turbo (InkScriptio) | 8.8 % | 12.0 % | 8.8 % | 1 min 55 s |
| BuzzASR, sequential | 8.3 % | 13.6 % | 9.0 % | 5 min 51 s |
| BuzzASR, VAD | 8.9 % | 14.0 % | 8.1 % | 1 min 46 s |
| Whisper large-v3, VAD | 10.2 % | 11.3 % | 7.9 % | 1 min 51 s |

Against Whisper turbo the difference is not shown either on the meeting (-0.5 [-1.8, +0.7]) or on Parliament (+0.1 [-0.8, +1.1]). In Krysar BuzzASR is 1.6 points worse. Against large-v3 without fine-tuning and with the same decoding it is 1.3 points better on the meeting (difference not shown, [-3.9, +1.0]), similar on Parliament and 2.7 points worse in Krysar. Sequential decoding is also three times slower than turbo.

So fine-tuning on short read sentences brought no measurable gain on long recordings. We are not adding BuzzASR to InkScriptio. The transcripts are in `bench/results/2026-12/` (`buzz-seq-gpu`, `buzz-vad-gpu`, `large-v3-vad-gpu`) and the FLEURS scripts in `bench/fleurs/`.

## Repeat the measurement or test your own model

1. **Get the repository and the scoring environment:**

    ```sh
    git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio
    python3 -m venv .venv-score && .venv-score/bin/pip install -r bench/requirements-score.txt
    python3 -I bench/scripts/normalize_cs.py --test bench/scripts/normalize_cs_tests.tsv
    ```

2. **Prepare the audio.**
    - Krysar: run `python3 -I bench/krysar/build_audio.py /tmp/krysar krysar60.wav` and check that the printed sample SHA-256 matches the value on this page.
    - Parliament: run `python3 -I bench/parliament/build_audio.py /tmp/parl bench/parliament/selection.tsv parliament_v1.wav`. The script checks the downloaded data against checksums and prints the sample SHA-256, which must be `2fa620068ab389ce1ec38496cb1e80e387ca0cad993deea599dc099370d7ba53`.
    - Meeting: download the audio files from [Hugging Face](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench) and check them against the checksums in `DATASET.md`, which also explains how to rebuild the audio from the clips.

3. **Transcribe with any model.** Save each result as plain UTF-8 text, one file per recording. Formatting, line breaks and punctuation do not matter. For the meeting, use the layout `hyp/<variant>/<model>.txt`, where the variant is `meeting_v2` (clean), `meeting_v2.room`, `meeting_v2.room_snr15`, `meeting_v2.room_snr5`, `meeting_v2.phone` or `meeting_v2.teams`.

4. **Score:**

    ```sh
    .venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref my_model.txt
    .venv-score/bin/python -I bench/meeting/scripts/score_meeting.py \
        bench/meeting/reference/meeting_v2.segments.json hyp --baseline my_model --json results.json
    .venv-score/bin/python -I bench/parliament/score_parliament.py \
        bench/parliament/reference/parliament_v1.segments.json my_model_parliament.txt
    ```

5. **Compare** with the tables above. Numbers are comparable only when the normaliser hash in the output matches.

Results are welcome as an issue or a pull request. Please include:

- the model and its version,
- the settings (language, decoding, chunk length),
- the hardware,
- the run time,
- the output of the scorers.

## Limits

- The meeting is synthetic. The voices are cleaner and more regular than real people, so the absolute WER on a real meeting will be higher. The set is mainly for **ranking models** and for showing how they cope with echo, noise and transmission.
- Krysar is read speech by one reader. The recording is public, so some models may have seen it during training.
- One of the voice providers (ElevenLabs) also sells speech recognition. The per-source columns show whether its model gains from that.
- Each measurement is a single run. Models that run deterministically give the same transcript on a rerun; we checked this for Phonon.

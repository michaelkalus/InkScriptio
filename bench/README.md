# Czech ASR benchmark

These are the scripts and data we use to compare speech-to-text models for Czech in InkScriptio.
You can use them to check our numbers or to measure any other model. They need only a plain-text transcript, so the model and the platform it runs on do not matter.

The method, the results and step-by-step instructions are in the user manual. Look for the page
"Měření přesnosti" (Czech, `user_manual/docs/admin/benchmark.md`) or
"Measuring accuracy" (English, `user_manual/docs/admin/benchmark.en.md`).
This file is the short version.

## Three test sets

| Set | What it is | Reference | Audio |
|---|---|---|---|
| Krysar | The first 60 min of a LibriVox audiobook: one reader, read speech | Wikisource text of chapters I-XI plus the spoken LibriVox announcements, 7,407 words | Built with `krysar/build_audio.py` (public domain) |
| Meeting | A synthetic 58 min meeting with 6 speakers, overlaps, short reactions and numbers. There are 5 degraded variants: room echo, noise at 15 and 5 dB, phone line, video call with packet loss | `meeting/reference/meeting_v2.segments.json`, 532 clips, 7,470 words | [Hugging Face](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench); the files can also be rebuilt (`meeting/DATASET.md`) |
| Parliament | Real speeches of 30 members of the Czech Chamber of Deputies, 2014-2023, 60 min (ParCzech4Speech test split, CC BY) | `parliament/reference/parliament_v1.segments.json`, official stenographic record, 386 segments, 6,320 words | Built with `parliament/build_audio.py` from the pinned corpus (`parliament/README.md`) |

The meeting is **for evaluation only**. Do not use it to train a model or to select one, because that would make the results meaningless.

## Run the whole benchmark

1. **Get the audio** (about 4 GB of downloads, `ffmpeg` and `numpy` needed):

    ```sh
    python3 -I bench/krysar/build_audio.py /tmp/krysar krysar60.wav
    python3 -I bench/parliament/build_audio.py /tmp/parczech bench/parliament/selection.tsv parliament_v1.wav
    hf download InkScriptio/czech-meeting-asr-bench --repo-type dataset --local-dir meeting   # then: cd meeting && shasum -a 256 -c SHA256SUMS
    ```

    Each builder checks the checksums of what it downloads and prints the SHA-256 of the result. Compare it with the value in the set's README.
2. **Transcribe** each file with the model you want to test, with its usual settings, and save the plain text:
    `hyp_krysar/<model>.txt`, `hyp_parl/<model>.txt` and `hyp_meeting/<file name without .wav>/<model>.txt`.
    Note the time and the hardware.
3. **Score** with the commands below, the same way for every model.

The models InkScriptio offers can be run with the same code paths as the application: `scripts/run_server.py` (inside the worker container, GPU), `meeting/scripts/run_mac.py` (Apple Silicon) and `scripts/run_phonon_cpu.sh` (CPU).

## Score a transcript

```sh
python3 -m venv .venv-score && .venv-score/bin/pip install -r bench/requirements-score.txt

# Krysar: one plain-text transcript per model
.venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref my_model.txt

# Meeting: hyp/<variant>/<model>.txt, variant = meeting_v2 (clean) or meeting_v2.room, ...
.venv-score/bin/python -I bench/meeting/scripts/score_meeting.py \
    bench/meeting/reference/meeting_v2.segments.json hyp [--baseline MODEL] [--json results.json]

# Parliament: one plain-text transcript per model
.venv-score/bin/python -I bench/parliament/score_parliament.py \
    bench/parliament/reference/parliament_v1.segments.json hyp_parl/*.txt [--baseline hyp_parl/MODEL.txt]
```

All scorers print results at two levels:

- `raw`: lower case, no punctuation.
- `norm`: as `raw`, plus numbers written in words or digits made equal, fixed forms for units, and filler words dropped. The normaliser is `scripts/normalize_cs.py` (`cs-norm-1`), and its tables and tests sit next to it.

Each result has a 95 % bootstrap confidence interval. For Krysar the bootstrap resamples the 11 chapters; for the meeting it resamples the 12 script blocks; for the parliament set it resamples the 30 speeches. With `--baseline` the scorer also prints paired differences against the baseline model.

The meeting scorer also breaks the error down by TTS source, by speaker and by clip kind (lines or short reactions).

Every run prints the normaliser version and its hash. Results are comparable only when the hash matches.

## Check the scorers

```sh
python3 -I bench/scripts/normalize_cs.py --test bench/scripts/normalize_cs_tests.tsv
```

Scoring the meeting or parliament reference (`*.ref.txt`) as a transcript must give 0.0 %. CI runs both checks.

## Files

| Path | Purpose |
|---|---|
| `scripts/normalize_cs.py`, `.tsv`, `_tests.tsv` | Czech normaliser, its tables and its tests |
| `scripts/score_krysar.py` | Krysar scorer |
| `krysar/build_audio.py`, `krysar/ref/` | Krysar audio builder (checks the archive.org SHA-1 of every file) and the reference |
| `meeting/script.tsv`, `meeting/blocks/` | Meeting script: what the TTS voices were asked to say |
| `meeting/reference.tsv` | What was actually spoken, checked by listening to every clip (5 lines differ from the script) |
| `meeting/backchannels.tsv`, `backchannel_words.tsv` | Short listener reactions placed inside other speakers' lines |
| `meeting/manifest.tsv` | SHA-256 of every clip's text and audio |
| `meeting/reference/` | Timeline (`segments.json`), reference text, RTTM, UEM and the parameters of the variants |
| `meeting/scripts/` | TTS generation, assembly, degraded variants, scoring, manifest check, listening page |
| `meeting/scripts/run_mac.py` | Our Apple silicon runs (MLX Whisper, Phonon 2.5, parakeet-mlx) |
| `scripts/run_server.py` | Our Linux GPU runs: InkScriptio's own transcription functions inside the `celery-local` container |
| `scripts/run_phonon_cpu.sh`, `scripts/diar_bench.py` | Phonon 2.5 on CPU only, and pyannote diarization timing on CPU and GPU |
| `parliament/select.py`, `selection.tsv`, `build_audio.py`, `score_parliament.py`, `reference/` | Parliament set: seeded selection, audio builder (pinned revision and SHA-256), scorer and reference |

Licences: the code is MIT, like the rest of the repository.
The Krysar text and audio are public domain.
For the meeting data licence see `meeting/DATASET.md`.
The parliament reference comes from ParCzech4Speech (ÚFAL MFF UK, CC BY); credit it when you publish results.

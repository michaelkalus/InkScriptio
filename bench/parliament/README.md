# Parliament test set (parliament_v1)

This is real Czech speech from the Chamber of Deputies: 30 members of parliament, one speech each, 59.8 min in total.

The material comes from the test split of ParCzech4Speech (unsegmented variant). The audio is rebuilt from the original corpus with `build_audio.py`, so it is not stored in this repository.

## Source and licence

- **ParCzech4Speech 1.0**, ÚFAL MFF UK. Published on Hugging Face as `ufal/parczech4speech-unsegmented`, revision `dfc45c52` (tag `v1.0-full`).
- Licence: CC BY. The authors note that it allows commercial and academic use.
- The corpus is derived from **ParCzech 4.0** (official transcripts) and **AudioPSP 24.01** (audio), both on LINDAT.
- Paper: Stankov, Kopp et al., "ParCzech4Speech: A New Speech Corpus Derived from Czech Parliamentary Data", arXiv:2509.06675.

The files here are `selection.tsv`, the scripts, and `reference/` (the transcripts of the selected segments). They are a derived work under CC BY. When you publish results, credit the corpus above.

## How the set is chosen

`select.py` does the selection with seed 2026:

1. For each of the 30 speakers in the test split, it picks one speech: a run of segments from one recording and one utterance, in token order. Speeches of at least 60 s are preferred.
2. It keeps the first segments of that speech, up to 140 s.
3. It shuffles the order of the speeches.

`build_audio.py` joins the segments, with 0.4 s of silence between segments of one speech and 1.5 s between speeches. The recordings range from 2014 to 2023.

Result: 386 segments and 6,320 reference words. The SHA-256 of the samples is `2fa620068ab389ce1ec38496cb1e80e387ca0cad993deea599dc099370d7ba53`.

## Known biases

- **The reference is the official stenographic record**, not a word-for-word transcript. Hesitations, repetitions and some colloquial forms are edited out. Every model is penalised for transcribing them, so the absolute WER is higher than the real error. The `norm` level removes only part of this effect.
- **The corpus was aligned and filtered with WhisperX and wav2vec 2.0.** Passages where Whisper failed were partly left out of the corpus, which can favour Whisper models.
- Segments are cut where the alignment broke, so a speech can miss a few words between two segments. The reference matches the audio, because both leave out the same words.

## Use

```sh
python3 -I bench/parliament/build_audio.py /tmp/parczech bench/parliament/selection.tsv parliament_v1.wav
python -I bench/parliament/score_parliament.py bench/parliament/reference/parliament_v1.segments.json my_model.txt \
    [other.txt ...] [--baseline baseline.txt]
```

The download is two test shards of about 3 GB, checked against pinned SHA-256 values. `build_audio.py` needs `numpy` and `ffmpeg`.

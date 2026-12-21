# FLEURS check (BuzzASR)

These scripts compare a model's published FLEURS numbers with our own run, and run the same model on the long recordings of this benchmark. We used them for [BuzzASR Czech](https://huggingface.co/BuzzASR/czech) in December 2026. The results are in the benchmark page of the manual, section "Comparison with official benchmarks".

## Data

FLEURS (Google, CC BY 4.0), Czech test split `cs_cz`: 723 utterances, 147 min.

```bash
R=70bb2e84b976b7e960aa89f1c648e09c59f894dd   # google/fleurs revision we used
curl -LO https://huggingface.co/datasets/google/fleurs/resolve/$R/data/cs_cz/test.tsv
curl -L https://huggingface.co/datasets/google/fleurs/resolve/$R/data/cs_cz/audio/test.tar.gz | tar xz
shasum -a 256 test.tsv   # 51f38f46c8149f98ee8c491c3e90dac092e4f3148612b1381ba0935456d4f6c4
```

## Running

Hypotheses (CUDA GPU, `transformers`, `faster-whisper`):

```bash
# BuzzASR converted for faster-whisper
ct2-transformers-converter --model BuzzASR/czech --output_dir buzz-ct2 \
    --copy_files tokenizer.json preprocessor_config.json --quantization float16

python fleurs_eval.py test.tsv test out \
    buzz-ct2-beam5=ct2:buzz-ct2 \
    buzz-hf-greedy=hf:BuzzASR/czech \
    large-v3-hf-greedy=hf:openai/whisper-large-v3:czech
```

`hf` jobs use the decoding of the BuzzASR evaluation script (greedy, `repetition_penalty=1.2`, `no_repeat_ngram_size=3`). `ct2` jobs use faster-whisper with beam 5.

Scoring (in the scoring venv from `bench/requirements-score.txt`):

```bash
python -I score_fleurs.py out
```

The first pair of columns uses the normalisation of the BuzzASR evaluation script against the FLEURS `transcription` column. The second pair uses our `cs-norm-1` against `raw_transcription`.

Long recordings (the WAV files built as described in the manual):

```bash
python longform.py buzz-ct2 buzz-seq-gpu out_long seq meeting_v2.wav krysar60_canon.wav parliament_v1.wav
python longform.py buzz-ct2 buzz-vad-gpu out_long vad meeting_v2.wav krysar60_canon.wav parliament_v1.wav
```

Each run writes `out_long/<recording>/<name>.txt`, which the scorers in `bench/meeting`, `bench/scripts` and `bench/parliament` take as input.

Our FLEURS hypotheses are in `bench/results/2026-12/fleurs/`. They contain the FLEURS reference text, CC BY 4.0, Google.

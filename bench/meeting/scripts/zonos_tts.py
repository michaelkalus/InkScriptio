# Generate lines with ZONOS3-Mini (MLX). Usage: zonos_tts.py script.tsv outdir S5=voice:wolfgang S6=emb:voices/S6_blend.npy
import sys, csv, os, time, zlib, numpy as np, mlx.core as mx
from mlx_audio.tts import load
from mlx_audio.audio_io import write as audio_write
tsv, out = sys.argv[1], sys.argv[2]
# lines re-generated after the round-trip check (TTS repeated or dropped words)
RETAKE = {"7b-019": "-r2"}
spec = {}
for a in sys.argv[3:]:
    sp, v = a.split("=", 1)
    kind, val = v.split(":", 1)
    spec[sp] = {"voice": val} if kind == "voice" else {"speaker_embedding": np.load(val)}
model = load("mlx-community/ZONOS3-Mini")
os.makedirs(out, exist_ok=True)
for row in csv.reader(open(tsv, encoding="utf-8"), delimiter="\t"):
    lid, sp, text = row[0], row[1], row[2]
    path = f"{out}/{lid}_{sp}.wav"
    if sp not in spec or os.path.exists(path):
        continue
    seed = zlib.crc32((lid + RETAKE.get(lid, "")).encode())  # fixed per line -> repeatable
    mx.random.seed(seed); np.random.seed(seed % 2**32)
    t = time.time()
    res = list(model.generate(text=text, **spec[sp]))
    audio = np.concatenate([np.array(r.audio) for r in res])
    audio_write(path, audio, res[0].sample_rate)
    print(lid, sp, f"{len(audio)/res[0].sample_rate:.1f}s in {time.time()-t:.1f}s", flush=True)

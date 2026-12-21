# Long-form runs of a Whisper-family CTranslate2 model with faster-whisper on the bench audio.
# Usage: python longform.py MODEL_DIR NAME OUTDIR MODE audio.wav [audio.wav ...]
#   MODE seq  sequential 30 s windows, beam 5, no VAD (faster-whisper defaults)
#   MODE vad  BatchedInferencePipeline: Silero VAD chunks, beam 5, batch 8
# Writes OUTDIR/<audio stem>/<NAME>.txt (plain text for the scorers) and .json (segments, time).
import json, os, sys, time
from faster_whisper import BatchedInferencePipeline, WhisperModel

path, name, out, mode, *files = sys.argv[1:]
m = WhisperModel(path, device="cuda", compute_type="float16")
run = m.transcribe if mode == "seq" else BatchedInferencePipeline(m).transcribe
extra = {} if mode == "seq" else {"batch_size": 8}
for p in files:
    stem = os.path.basename(p).rsplit(".", 1)[0]
    os.makedirs(os.path.join(out, stem), exist_ok=True)
    t = time.time()
    segs = [(s.start, s.end, s.text) for s in run(p, language="cs", beam_size=5, **extra)[0]]
    sec = round(time.time() - t, 1)
    text = " ".join(s[2].strip() for s in segs)
    base = os.path.join(out, stem, name)
    with open(base + ".txt", "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump({"model": name, "mode": mode, "seconds": sec,
                   "segments": [{"start": a, "end": b, "text": c} for a, b, c in segs]}, fh, ensure_ascii=False)
    print(f"RESULT {stem} {name} {sec}s", flush=True)

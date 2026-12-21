# Assemble per-line clips into one meeting recording plus reference files.
# Usage: assemble.py script.tsv out.wav [--bc backchannels.tsv] [--ref reference.tsv] dir1 [dir2 ...]
#   --ref: text that was actually heard (human listening check) replaces the prompt text in all outputs.
#   For every line the first dir holding <ID>_<S>.wav or .mp3 wins.
# Outputs next to out.wav:
#   .segments.json  every placed clip (line or reaction): id, speaker, start, end, text, source file,
#                   sha256, gain_db and voiced intervals; sorted by start time. degrade.py re-renders from it.
#   .ref.txt        reference text, one clip per line, in start-time order
#   .rttm           speech activity per speaker from voiced intervals (pauses >= 0.3 s split a clip)
#   .uem            scored region (whole file)
# Everything random comes from rng seed 42, so the same inputs give the same output.
import sys, csv, os, json, hashlib, subprocess, random, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cliplib import SR, TARGET_RMS_DB, load, prepare

args = sys.argv[1:]
bc_tsv = ref_tsv = None
if "--bc" in args:
    i = args.index("--bc"); bc_tsv = args[i + 1]; del args[i:i + 2]
if "--ref" in args:
    i = args.index("--ref"); ref_tsv = args[i + 1]; del args[i:i + 2]
SPOKEN = {}
if ref_tsv:
    for r in csv.DictReader(open(ref_tsv, encoding="utf-8"), delimiter="\t"):
        if r["status"] == "pending":
            sys.exit(f"reference for {r['id']} is still pending")
        SPOKEN[r["id"]] = r["spoken_reference"]
tsv, outwav, dirs = args[0], args[1], args[2:]
rng = random.Random(42)
SPEAKER_GAIN_DB = (-4.0, 2.0)  # stable per speaker: distance to the microphone
LINE_JITTER_DB = 1.0           # small per-clip variation
TURN_OVERLAP_P = 0.4           # chance that a new speaker starts before the previous one ends
TURN_OVERLAP_S = (0.2, 1.3)
TAGGED_OVERLAP_S = (0.4, 1.2)  # lines marked "overlap" in the script
GAP_S = (0.25, 0.9)
BC_GAIN_DB = -3.0              # listeners react a bit quieter

def find(lid, sp):
    for d in dirs:
        for ext in ("wav", "mp3"):
            p = f"{d}/{lid}_{sp}.{ext}"
            if os.path.exists(p):
                return p
    sys.exit(f"missing audio for {lid} {sp}")

def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()

rows = list(csv.reader(open(tsv, encoding="utf-8"), delimiter="\t"))
speakers = sorted({r[1] for r in rows})
spk_gain = {s: round(rng.uniform(*SPEAKER_GAIN_DB), 2) for s in speakers}

clips, prev_start, prev_end, prev_sp, by_id = [], 0.0, 0.0, None, {}
for row in rows:
    lid, sp, text = row[0], row[1], SPOKEN.get(row[0], row[2])
    note = row[3] if len(row) > 3 else ""
    src = find(lid, sp)
    a, iv = prepare(load(src))
    gain = spk_gain[sp] + rng.uniform(-LINE_JITTER_DB, LINE_JITTER_DB)
    if "overlap" in note:
        start = prev_end - rng.uniform(*TAGGED_OVERLAP_S)
    elif sp != prev_sp and prev_sp is not None and rng.random() < TURN_OVERLAP_P:
        start = prev_end - rng.uniform(*TURN_OVERLAP_S)
    else:
        start = prev_end + rng.uniform(*GAP_S)
    start = max(start, prev_start + 0.5, 0.0)   # never before the previous clip starts
    c = {"id": lid, "speaker": sp, "kind": "line", "start": round(start, 3),
         "end": round(start + len(a) / SR, 3), "text": text, "file": src, "sha256": sha(src),
         "gain_db": round(gain, 2), "voiced": [[round(start + x, 3), round(start + y, 3)] for x, y in iv],
         "_a": a}
    clips.append(c); by_id[lid] = c
    prev_start, prev_end, prev_sp = start, max(prev_end, c["end"]), sp

if bc_tsv:
    for row in csv.reader(open(bc_tsv, encoding="utf-8"), delimiter="\t"):
        lid, sp, text = row[0], row[1], SPOKEN.get(row[0], row[2])
        meta = dict(kv.split("=") for kv in row[3].split(";"))
        anc = by_id[meta["anchor"]]
        src = find(lid, sp)
        a, iv = prepare(load(src))
        start = anc["start"] + float(meta["pos"]) * (anc["end"] - anc["start"])
        gain = spk_gain[sp] + BC_GAIN_DB + rng.uniform(-LINE_JITTER_DB, LINE_JITTER_DB)
        clips.append({"id": lid, "speaker": sp, "kind": "reaction", "anchor": anc["id"],
                      "start": round(start, 3), "end": round(start + len(a) / SR, 3), "text": text,
                      "file": src, "sha256": sha(src), "gain_db": round(gain, 2),
                      "voiced": [[round(start + x, 3), round(start + y, 3)] for x, y in iv], "_a": a})

clips.sort(key=lambda c: (c["start"], c["id"]))
total = max(c["end"] for c in clips) + 1.0
mix = np.zeros(int(total * SR), dtype=np.float32)
for c in clips:
    s = int(round(c["start"] * SR))
    a = c.pop("_a") * 10 ** (c["gain_db"] / 20)
    mix[s:s + len(a)] += a
peak = float(np.abs(mix).max())
scale = min(1.0, 0.95 / peak)       # one global factor, never per-clip limiting
mix *= scale
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1",
                "-i", "-", "-c:a", "pcm_s16le", outwav], input=mix.tobytes(), check=True)

base = os.path.splitext(outwav)[0]
name = os.path.basename(base)
meta = {"sample_rate": SR, "duration": round(total, 3), "global_scale": round(scale, 5),
        "speaker_gain_db": spk_gain, "seed": 42, "script": tsv, "backchannels": bc_tsv, "reference": ref_tsv}
json.dump({"meta": meta, "clips": clips}, open(base + ".segments.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
open(base + ".ref.txt", "w", encoding="utf-8").write("\n".join(c["text"] for c in clips) + "\n")
with open(base + ".rttm", "w") as f:
    for c in clips:
        for s, e in c["voiced"]:
            f.write(f"SPEAKER {name} 1 {s:.3f} {e - s:.3f} <NA> <NA> {c['speaker']} <NA> <NA>\n")
open(base + ".uem", "w").write(f"{name} 1 0.000 {total:.3f}\n")

# overlap statistics from voiced intervals
ev = sorted([(s, 1) for c in clips for s, e in c["voiced"]] + [(e, -1) for c in clips for s, e in c["voiced"]])
active, last, speech, ovl = 0, 0.0, 0.0, 0.0
for t, d in ev:
    if active >= 1:
        speech += t - last
    if active >= 2:
        ovl += t - last
    active += d; last = t
n_lines = sum(1 for c in clips if c["kind"] == "line")
print(f"{outwav}: {total:.1f}s, {n_lines} lines, {len(clips) - n_lines} reactions, "
      f"speech {speech:.0f}s, overlap {ovl:.1f}s ({100 * ovl / total:.1f}% of time), peak scale {scale:.3f}")

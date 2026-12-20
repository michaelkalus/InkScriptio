# Build the parliament test recording from ParCzech4Speech (unsegmented variant, test split, CC BY).
# Downloads the two test shards at a pinned revision, checks their SHA-256, then joins the segments
# listed in selection.tsv: 0.4 s of silence between segments of one speech, 1.5 s between speeches.
# Writes out.wav (16 kHz mono), out.segments.json (one clip per segment: speech, speaker, start, end,
# official transcript) and out.ref.txt. The reference is the official stenographic record
# ("true_text"); it is lightly edited, so hesitations and repetitions are missing from it.
# Usage:
#   python3 -I build_audio.py workdir selection.tsv out.wav
#   python3 -I build_audio.py workdir --meta test_meta.json        (metadata for select.py)
import sys, os, io, csv, json, tarfile, hashlib, subprocess
import numpy as np

REPO = "ufal/parczech4speech-unsegmented"
REVISION = "dfc45c528d1f46ec6f09af1844b14b64f2ce16e5"     # tag v1.0-full
SHARDS = {
    "test_0000": ("data/test-0000.tar", "e27813b4aefb5ec2eff98b14225187fa4e15f0799a189a2be4584b8545ffdc1e"),
    "test_0001": ("data/test-0001.tar", "1927e98b39ab2533bf4755d57f87dd1088cd52aa5f5e79bda722216de9eabd82"),
}
SR, GAP_SEG, GAP_SPEECH = 16000, 0.4, 1.5


def shard(work, name):
    rel, sha = SHARDS[name]
    path = os.path.join(work, rel)
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        url = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{rel}"
        print("download", url, flush=True)
        subprocess.run(["curl", "-L", "--fail", "-o", path, url], check=True)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() != sha:
        sys.exit(f"{path}: sha256 mismatch")
    return path


def decode(data):
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", "-", "-f", "s16le", "-ac", "1",
                          "-ar", str(SR), "-"], input=data, capture_output=True, check=True).stdout
    return np.frombuffer(pcm, np.int16)


work = sys.argv[1]
if sys.argv[2] == "--meta":
    rows = []
    for name in SHARDS:
        with tarfile.open(shard(work, name)) as tf:
            for m in tf:
                if m.name.endswith(".json"):
                    d = json.load(tf.extractfile(m)); d["key"] = m.name[:-5]; d["tar"] = name; rows.append(d)
    json.dump(rows, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False)
    print(sys.argv[3], len(rows), "segments")
    sys.exit(0)

sel, out = sys.argv[2], sys.argv[3]
picked = list(csv.DictReader(open(sel, encoding="utf-8"), delimiter="\t"))
need = {}
for r in picked:
    need.setdefault(r["tar"], set()).add(r["key"])
found = {}
for name, keys in need.items():
    with tarfile.open(shard(work, name)) as tf:
        for m in tf:
            k, ext = m.name.rsplit(".", 1)
            if k in keys:
                found[(name, k, ext)] = tf.extractfile(m).read()

pieces, clips, t, prev = [], [], 0.0, None
for r in picked:
    if prev is not None:
        gap = GAP_SEG if r["speech"] == prev else GAP_SPEECH
        pieces.append(np.zeros(int(gap * SR), np.int16)); t += gap
    meta = json.loads(found[(r["tar"], r["key"], "json")])
    a = decode(found[(r["tar"], r["key"], "flac")])
    clips.append({"id": f"{r['speech']}-{int(r['seq']):03d}", "speech": r["speech"], "speaker": meta["speaker"],
                  "kind": "line", "start": round(t, 3), "end": round(t + len(a) / SR, 3), "text": meta["true_text"],
                  "source": f"{r['tar']}/{r['key']}"})
    pieces.append(a); t += len(a) / SR; prev = r["speech"]
audio = np.concatenate(pieces)
import wave
with wave.open(out, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(audio.tobytes())
base = out.rsplit(".", 1)[0]
json.dump({"meta": {"sample_rate": SR, "duration": round(len(audio) / SR, 3), "source": f"{REPO}@{REVISION}",
                    "selection": os.path.basename(sel)}, "clips": clips},
          open(base + ".segments.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
open(base + ".ref.txt", "w", encoding="utf-8").write("\n".join(c["text"] for c in clips) + "\n")
print(f"{out}: {len(audio) / SR:.1f} s, {len(clips)} segments, pcm sha256 {hashlib.sha256(audio.tobytes()).hexdigest()}")

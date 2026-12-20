# Generate lines with ElevenLabs TTS. The API key comes from the ELEVENLABS_API_KEY environment
# variable (never printed or logged).
# Usage: elevenlabs_tts.py script.tsv outdir S2=<voice_id> S4=<voice_id> [--model eleven_v4]
import sys, csv, json, os, zlib, urllib.request
args = [a for a in sys.argv[1:] if not a.startswith("--")]
model = "eleven_v4"
if "--model" in sys.argv:
    model = sys.argv[sys.argv.index("--model") + 1]
    args.remove(model)
tsv, out = args[0], args[1]
voices = dict(a.split("=", 1) for a in args[2:])
# Per-line seed suffix for lines whose first take failed the round-trip check (repeatable).
RETAKE = {"1-019": "-r1"}
key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
if not key:
    sys.exit("set ELEVENLABS_API_KEY")
os.makedirs(out, exist_ok=True)
chars = 0
for row in csv.reader(open(tsv, encoding="utf-8"), delimiter="\t"):
    lid, sp, text = row[0], row[1], row[2]
    path = f"{out}/{lid}_{sp}.mp3"
    if sp not in voices or os.path.exists(path):
        continue
    body = {"text": text, "model_id": model, "language_code": "cs",
            "seed": zlib.crc32((lid + RETAKE.get(lid, "")).encode()) % 4294967295}
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voices[sp]}?output_format=mp3_44100_128",
        data=json.dumps(body).encode(), method="POST",
        headers={"xi-api-key": key, "Content-Type": "application/json"})
    try:
        audio = urllib.request.urlopen(req, timeout=120).read()
    except urllib.error.HTTPError as e:
        sys.exit(f"{lid}: HTTP {e.code} {e.read()[:300]!r}")
    open(path, "wb").write(audio)
    chars += len(text)
    print(lid, sp, len(text), "chars", flush=True)
print("total chars", chars)

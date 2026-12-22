# Generate lines with Google Cloud TTS (Chirp 3 HD). Auth: gcloud (GCP_ACCOUNT optional), GCP_PROJECT required.
# Usage: google_tts.py script.tsv outdir S1=Aoede S3=Leda
import sys, csv, json, base64, subprocess, urllib.request, os
tsv, out = sys.argv[1], sys.argv[2]
voices = dict(a.split("=", 1) for a in sys.argv[3:])
PROJECT = os.environ.get("GCP_PROJECT") or sys.exit("set GCP_PROJECT (Google Cloud project with the TTS API)")
ACCOUNT = os.environ.get("GCP_ACCOUNT")
cmd = ["gcloud", "auth", "print-access-token"] + ([f"--account={ACCOUNT}"] if ACCOUNT else [])
token = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
chars = 0
for row in csv.reader(open(tsv, encoding="utf-8"), delimiter="\t"):
    lid, sp, text = row[0], row[1], row[2]
    if sp not in voices:
        continue
    path = f"{out}/{lid}_{sp}.wav"
    if os.path.exists(path):
        continue
    body = {"input": {"text": text},
            "voice": {"languageCode": "cs-CZ", "name": f"cs-CZ-Chirp3-HD-{voices[sp]}"},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}}
    req = urllib.request.Request("https://texttospeech.googleapis.com/v1/text:synthesize",
        data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "x-goog-user-project": PROJECT,
                 "Content-Type": "application/json"})
    audio = base64.b64decode(json.load(urllib.request.urlopen(req))["audioContent"])
    open(path, "wb").write(audio)
    chars += len(text)
    print(lid, sp, voices[sp], len(text), "chars")
print("total chars", chars)

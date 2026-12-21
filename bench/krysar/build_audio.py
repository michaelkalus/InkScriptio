# Build krysar60.wav: the first 3600 s of the LibriVox recording of "Krysar" (Viktor Dyk), public domain
# (archive.org item krysar_2007_librivox, Public Domain Mark 1.0), 16 kHz mono 16-bit PCM.
# Downloads chapters 01-13 (64 kbps MP3), checks each against the SHA-1 published by archive.org,
# joins them with ffmpeg and prints the SHA-256 of the decoded samples (decoder versions may differ
# in the last bit; the WER does not depend on that).
# Usage: python3 -I build_audio.py workdir out.wav
import sys, os, hashlib, subprocess, urllib.request, wave

ITEM = "https://archive.org/download/krysar_2007_librivox/"
FILES = {
    "krysar_01_dyk_64kb.mp3": "c42b79552726c36dc006e365773d8e98a4c0e1ab",
    "krysar_02_dyk_64kb.mp3": "4bec9e351036968df8ed3da896582b0a26b8a71a",
    "krysar_03_dyk_64kb.mp3": "6535a843424083dc60523b26b2345af370b281aa",
    "krysar_04_dyk_64kb.mp3": "99199983c92fe94f5ad3f203aa7739a1013394ef",
    "krysar_05_dyk_64kb.mp3": "03120327fbc1a286fdb4bff3b0366398fbd23b28",
    "krysar_06_dyk_64kb.mp3": "aa0527402c77bfa59376dfe1c4b6ec2a804d7701",
    "krysar_07_dyk_64kb.mp3": "e8793ac0483e23c113bb6bf9e50ff7f0f4b0f84e",
    "krysar_08_dyk_64kb.mp3": "e2feac6a90ec9bf78a03ff773ab3dab33521a130",
    "krysar_09_dyk_64kb.mp3": "f66f58de4410b5bbd2274278b7203e9b5c582ee5",
    "krysar_10_dyk_64kb.mp3": "cdba43a342671f2fa929a6fe529bd27d9bc977de",
    "krysar_11_dyk_64kb.mp3": "6cd7a7241709e26ba75b301476d241cfa48b8a79",
    "krysar_12_dyk_64kb.mp3": "621e073325a340a4fc490dd406fd1a1a11b5353f",
    "krysar_13_dyk_64kb.mp3": "b58ca810f87cd9a84ac86ed9b37cfa76e61256b5",
}

work, out = sys.argv[1], sys.argv[2]
os.makedirs(work, exist_ok=True)
for name, sha1 in FILES.items():
    path = os.path.join(work, name)
    if not os.path.exists(path):
        print("download", name, flush=True)
        urllib.request.urlretrieve(ITEM + name, path)
    got = hashlib.sha1(open(path, "rb").read()).hexdigest()
    if got != sha1:
        sys.exit(f"{name}: sha1 {got} != {sha1}")
lst = os.path.join(work, "list.txt")
with open(lst, "w") as f:
    for name in FILES:
        f.write(f"file '{name}'\n")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                "-t", "3600", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-bitexact", out], check=True)
with wave.open(out) as w:
    pcm = w.readframes(w.getnframes())
    print(f"{out}: {w.getnframes() / w.getframerate():.2f} s, pcm sha256 {hashlib.sha256(pcm).hexdigest()}")

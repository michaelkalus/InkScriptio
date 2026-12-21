# Publish the meeting audio to Hugging Face. Only the audio, SHA256SUMS and the two cards go there;
# everything else stays in this repository (single source). The cards come from bench/meeting/hf/
# with {{GIT_REF}} set to the current commit, which must already be pushed. Files on the Hub that are
# not part of this upload are deleted.
# Needs huggingface_hub and a login with write access (hf auth login).
# Usage: python -I bench/publish_hf.py AUDIO_DIR [--repo InkScriptio/czech-meeting-asr-bench] [--dry-run]
import sys, os, hashlib, subprocess, tempfile

GITHUB = "https://github.com/michaelkalus/InkScriptio"
FILES = ["meeting_v2.wav", "meeting_v2.room.wav", "meeting_v2.room_snr15.wav", "meeting_v2.room_snr5.wav",
         "meeting_v2.phone.wav", "meeting_v2.teams.wav"]
args = sys.argv[1:]
repo = "InkScriptio/czech-meeting-asr-bench"
if "--repo" in args:
    i = args.index("--repo"); repo = args[i + 1]; del args[i:i + 2]
dry = "--dry-run" in args
audio_dir = [a for a in args if not a.startswith("--")][0]
here = os.path.dirname(os.path.abspath(__file__))
ref = subprocess.run(["git", "-C", here, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
if subprocess.run(["git", "-C", here, "status", "--porcelain", "--", "."], capture_output=True, text=True).stdout.strip():
    sys.exit("bench/ has uncommitted changes; commit and push first")

# Expected checksums come from DATASET.md, so the Hub can only receive the documented files.
card = open(os.path.join(here, "meeting", "DATASET.md"), encoding="utf-8").read()
sums = []
for f in FILES:
    h = hashlib.sha256()
    with open(os.path.join(audio_dir, f), "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() not in card:
        sys.exit(f"{f}: sha256 {h.hexdigest()} is not the one in DATASET.md")
    sums.append(f"{h.hexdigest()}  audio/{f}")

with tempfile.TemporaryDirectory() as tmp:
    for name in ("README.md", "README.cs.md"):
        t = open(os.path.join(here, "meeting", "hf", name), encoding="utf-8").read()
        open(os.path.join(tmp, name), "w", encoding="utf-8").write(t.replace("{{GIT_REF}}", ref).replace("{{GITHUB}}", GITHUB))
    open(os.path.join(tmp, "SHA256SUMS"), "w").write("\n".join(sums) + "\n")
    if dry:
        print("dry run:", repo, "ref", ref); print(open(os.path.join(tmp, "SHA256SUMS")).read()); sys.exit(0)
    from huggingface_hub import HfApi, CommitOperationAdd, CommitOperationDelete
    api = HfApi()
    keep = {"README.md", "README.cs.md", "SHA256SUMS", ".gitattributes"} | {f"audio/{f}" for f in FILES}
    have = set(api.list_repo_files(repo, repo_type="dataset"))
    ops = [CommitOperationAdd(n, os.path.join(tmp, n)) for n in ("README.md", "README.cs.md", "SHA256SUMS")]
    ops += [CommitOperationAdd(f"audio/{f}", os.path.join(audio_dir, f)) for f in FILES]   # unchanged files are skipped by the Hub
    ops += [CommitOperationDelete(p) for p in sorted(have - keep)]
    c = api.create_commit(repo, repo_type="dataset", operations=ops, commit_message=f"sync with InkScriptio {ref[:12]}")
    print(c.commit_url)

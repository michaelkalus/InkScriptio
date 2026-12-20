# Per-line round-trip check with Whisper large-v3-turbo (MLX) forced to Czech.
# Usage: venv-mlxw/bin/python -I roundtrip_whisper.py script.tsv dir [dir...]  -> dir/roundtrip_whisper.tsv
import sys, csv, glob, os, re, jiwer, mlx_whisper
text = {r[0]: r[2] for r in csv.reader(open(sys.argv[1], encoding="utf-8"), delimiter="\t")}
def norm(s):
    return " ".join(re.sub(r"[^\w\s]", " ", s.lower()).split())
for d in sys.argv[2:]:
    out = open(os.path.join(d, "roundtrip_whisper.tsv"), "w", encoding="utf-8")
    R, H = [], []
    for f in sorted(glob.glob(d + "/*.wav") + glob.glob(d + "/*.mp3")):
        lid = os.path.basename(f).rsplit("_", 1)[0]
        hyp = mlx_whisper.transcribe(f, path_or_hf_repo="mlx-community/whisper-large-v3-turbo",
                                     language="cs", condition_on_previous_text=False)["text"].strip()
        r, h = norm(text[lid]), norm(hyp)
        w = (jiwer.wer(r, h) if h else 1.0) if r else 0.0
        R.append(r); H.append(h)
        out.write(f"{lid}\t{round(w*100)}\t{text[lid]}\t{hyp}\n")
    out.close()
    keep = [(r, h) for r, h in zip(R, H) if r]
    err = sum(jiwer.process_words(r, h).wer * len(r.split()) if h else len(r.split()) for r, h in keep)
    print(d, "lines", len(R), "WER %.1f" % (100 * err / sum(len(r.split()) for r, _ in keep)))

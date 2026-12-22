# Score FLEURS hypotheses from fleurs_eval.py.
# "theirs" = the normalisation of the BuzzASR evaluation script (lower case, keep letters, marks,
# digits, apostrophe and hyphen) against the FLEURS `transcription` column, corpus CER/WER with jiwer.
# "cs-norm-1" = our normaliser (bench/scripts/normalize_cs.py) against `raw_transcription`.
# Usage: score_fleurs.py DIR_WITH_JSONL
import glob, json, os, re, sys
import jiwer
import regex as rx
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from normalize_cs import normalize as csn, VERSION


def theirs(t):
    t = (t or "").lower()
    t = rx.sub(r"[^\p{L}\p{M}\p{N}\s'\-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


print(f"normaliser {VERSION}")
print(f"{'run':24s} {'theirs CER':>10s} {'WER':>6s} | {'cs-norm-1 CER':>13s} {'WER':>6s}")
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.jsonl"))):
    rows = [json.loads(line) for line in open(f, encoding="utf-8")]
    r = [theirs(x["ref"]) for x in rows]
    h = [theirs(x["hyp"]) for x in rows]
    r2 = [" ".join(csn(x["raw"], "norm")) for x in rows]
    h2 = [" ".join(csn(x["hyp"], "norm")) for x in rows]
    print(f"{os.path.basename(f)[:-6]:24s} {100 * jiwer.cer(r, h):10.2f} {100 * jiwer.wer(r, h):6.2f} | "
          f"{100 * jiwer.cer(r2, h2):13.2f} {100 * jiwer.wer(r2, h2):6.2f}")

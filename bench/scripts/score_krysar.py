# Score transcripts of krysar60.wav against the full spoken reference (v2, 2026-12-19).
# Reference = for chapters I-XI: LibriVox intro + Wikisource text + LibriVox outro, then the start of
# the XII intro (ref/librivox.tsv). Nothing is removed from the hypothesis (v1 dropped inserted runs
# of 6+ words, which gave every model a different scoring range).
# Errors are attributed to chapters through the alignment, which gives a bootstrap 95% CI over chapters.
# Usage: score_krysar.py bench/krysar/ref hyp1.txt [hyp2.txt ...]
import sys, os, re, csv, random, hashlib, jiwer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from normalize_cs import normalize, VERSION as NORM_VERSION

refdir = sys.argv[1]

def clean_wiki(t):
    t = re.sub(r"\{\{[^{}]*\}\}", " ", t, flags=re.S)
    t = re.sub(r"\{\{[^{}]*\}\}", " ", t, flags=re.S)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"<[^>]+>", " ", t)
    return t.replace("''", "")

LEVEL = "raw"
def norm(t):
    return normalize(t, LEVEL)

def norm_hash():
    d = os.path.dirname(os.path.abspath(__file__))
    return hashlib.sha256(b"".join(open(os.path.join(d, f), "rb").read()
                                   for f in ("normalize_cs.py", "normalize_cs.tsv"))).hexdigest()[:12]

print(f"normaliser {NORM_VERSION} sha256:{norm_hash()}")
for LEVEL in ("raw", "norm"):
    ann = {r[0]: r[1:] for r in csv.reader(open(os.path.join(refdir, "librivox.tsv"), encoding="utf-8"),
                                           delimiter="\t") if r and not r[0].startswith("#")}
    chs = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI"]
    ref, owner = [], []          # owner[i] = chapter index of reference word i
    for k, c in enumerate(chs):
        words = norm(ann[c][0]) + norm(clean_wiki(open(os.path.join(refdir, f"ch_{c}.wiki"), encoding="utf-8").read())) \
            + norm(ann[c][1])
        ref += words; owner += [k] * len(words)
    tail = norm(ann["XII"][0])
    ref += tail; owner += [len(chs) - 1] * len(tail)        # count the XII start with chapter XI
    R = " ".join(ref)
    print(f"--- {LEVEL}: reference words {len(ref)} (text + announcements), chapters {len(chs)}")

    def per_chapter(out):
        n = len(chs)
        S, D, I, N = [0] * n, [0] * n, [0] * n, [0] * n
        for k in owner:
            N[k] += 1
        for a in out.alignments[0]:
            k = owner[min(a.ref_start_idx, len(owner) - 1)]
            if a.type == "substitute":
                for j in range(a.ref_start_idx, a.ref_end_idx):
                    S[owner[j]] += 1
            elif a.type == "delete":
                for j in range(a.ref_start_idx, a.ref_end_idx):
                    D[owner[j]] += 1
            elif a.type == "insert":
                I[k] += a.hyp_end_idx - a.hyp_start_idx
        return S, D, I, N

    def bootstrap(S, D, I, N, reps=10000, seed=1):
        rng, n, vals = random.Random(seed), len(N), []
        for _ in range(reps):
            pick = [rng.randrange(n) for _ in range(n)]
            e = sum(S[i] + D[i] + I[i] for i in pick); w = sum(N[i] for i in pick)
            vals.append(100 * e / w)
        vals.sort()
        return vals[int(0.025 * reps)], vals[int(0.975 * reps)]

    for f in sys.argv[2:]:
        hyp = norm(open(f, encoding="utf-8").read())
        H = " ".join(hyp)
        out = jiwer.process_words(R, H)
        S, D, I, N = per_chapter(out)
        lo, hi = bootstrap(S, D, I, N)
        print(f"{os.path.basename(f):34s} WER={out.wer * 100:5.1f}% [{lo:4.1f}-{hi:4.1f}] "
              f"S={out.substitutions} D={out.deletions} I={out.insertions} CER={jiwer.cer(R, H) * 100:4.1f}% "
              f"hyp_words={len(hyp)}")

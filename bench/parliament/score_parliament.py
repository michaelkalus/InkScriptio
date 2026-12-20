# Score transcripts of the parliament test recording (bench/parliament).
# Usage: score_parliament.py parliament_v1.segments.json hyp1.txt [hyp2.txt ...] [--baseline hyp.txt]
# One global alignment per transcript; errors are attributed to the reference segment they belong to
# (insertions to the next reference word). 95 % CI: bootstrap over the 30 speeches (one per speaker);
# with --baseline the same resampled speeches are used for both transcripts (paired difference).
import sys, os, json, random, hashlib, jiwer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
from normalize_cs import normalize, VERSION as NORM_VERSION

args = sys.argv[1:]
baseline = None
if "--baseline" in args:
    i = args.index("--baseline"); baseline = args[i + 1]; del args[i:i + 2]
seg_path, hyps = args[0], args[1:] + ([baseline] if baseline and baseline not in args[1:] else [])
clips = json.load(open(seg_path, encoding="utf-8"))["clips"]
speeches = sorted({c["speech"] for c in clips})
nd = os.path.join(HERE, "..", "scripts")
sha = hashlib.sha256(open(os.path.join(nd, "normalize_cs.py"), "rb").read()
                     + open(os.path.join(nd, "normalize_cs.tsv"), "rb").read()).hexdigest()[:12]


def per_speech(hyp_text, level):
    ref, owner = [], []
    for c in clips:
        w = normalize(c["text"], level); ref += w; owner += [speeches.index(c["speech"])] * len(w)
    hyp = normalize(hyp_text, level)
    out = jiwer.process_words(" ".join(ref), " ".join(hyp) if hyp else "")
    E, N = [0] * len(speeches), [0] * len(speeches)
    for k in owner:
        N[k] += 1
    for a in out.alignments[0]:
        if a.type in ("substitute", "delete"):
            for j in range(a.ref_start_idx, a.ref_end_idx):
                E[owner[j]] += 1
        elif a.type == "insert":
            E[owner[min(a.ref_start_idx, len(owner) - 1)]] += a.hyp_end_idx - a.hyp_start_idx
    cer = jiwer.cer(" ".join(ref), " ".join(hyp) if hyp else "")
    return out, E, N, cer


def boot(E, N, E2=None, reps=10000, seed=1):
    rng, n, vals = random.Random(seed), len(N), []
    for _ in range(reps):
        pick = [rng.randrange(n) for _ in range(n)]
        w = sum(N[i] for i in pick)
        v = 100 * sum(E[i] for i in pick) / w
        if E2 is not None:
            v -= 100 * sum(E2[i] for i in pick) / w
        vals.append(v)
    vals.sort()
    return vals[int(0.025 * reps)], vals[int(0.975 * reps)]


print(f"reference: {len(clips)} segments, {len(speeches)} speeches; normaliser {NORM_VERSION} sha256:{sha}")
for level in ("raw", "norm"):
    print(f"--- {level}")
    res = {}
    for f in hyps:
        out, E, N, cer = per_speech(open(f, encoding="utf-8").read(), level)
        res[f] = (E, N)
        lo, hi = boot(E, N)
        print(f"{os.path.basename(f):34s} WER={out.wer * 100:5.1f}% [{lo:4.1f}-{hi:4.1f}] S={out.substitutions} "
              f"D={out.deletions} I={out.insertions} CER={cer * 100:4.1f}% ref_words={sum(N)}")
    if baseline:
        Eb, N = res[baseline]
        for f in hyps:
            if f == baseline:
                continue
            E, _ = res[f]
            d = 100 * (sum(E) - sum(Eb)) / sum(N)
            lo, hi = boot(E, N, Eb)
            sig = "  (significant)" if lo > 0 or hi < 0 else ""
            print(f"   {os.path.basename(f)} - {os.path.basename(baseline)}: {d:+.1f} pp [{lo:+.1f}, {hi:+.1f}]{sig}")

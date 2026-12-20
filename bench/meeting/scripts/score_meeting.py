# Score transcripts of the synthetic meeting (all variants share one reference).
# Usage: score_meeting.py meeting.segments.json hypdir [--baseline MODEL] [--json out.json]
#   hypdir/<variant>/<model>.txt ; variant "meeting_v2" is the clean mix.
# Reference = clip texts in start-time order (lines + listener reactions, as heard: reference.tsv).
# One global alignment per transcript; every error is attributed to the reference clip it belongs to
# (insertions to the next reference word), which gives WER per TTS source, speaker and clip kind.
# 95% CI: bootstrap over the 12 script blocks (reactions count with their anchor's block); for
# differences against --baseline the same resampled blocks are used for both models (paired).
import sys, os, json, glob, random, hashlib, jiwer
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
from normalize_cs import normalize, VERSION as NORM_VERSION

args = sys.argv[1:]
baseline = json_out = None
if "--baseline" in args:
    i = args.index("--baseline"); baseline = args[i + 1]; del args[i:i + 2]
if "--json" in args:
    i = args.index("--json"); json_out = args[i + 1]; del args[i:i + 2]
seg_path, hypdir = args
clips = json.load(open(seg_path, encoding="utf-8"))["clips"]
anchor_block = {c["id"]: c["id"].split("-")[0] for c in clips if c["kind"] == "line"}
for c in clips:
    c["block"] = anchor_block[c["anchor"]] if c["kind"] == "reaction" else c["id"].split("-")[0]
    c["source"] = os.path.basename(os.path.dirname(c["file"]))
BLOCKS = sorted({c["block"] for c in clips}, key=lambda b: (int(b.rstrip("ab")), b))
norm_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts")
NORM_SHA = hashlib.sha256(open(os.path.join(norm_dir, "normalize_cs.py"), "rb").read() +
                          open(os.path.join(norm_dir, "normalize_cs.tsv"), "rb").read()).hexdigest()[:12]

def reference(level):
    words, owner = [], []
    for k, c in enumerate(clips):
        w = normalize(c["text"], level)
        words += w; owner += [k] * len(w)
    return words, owner

def score(hyp_text, level):
    ref, owner = REF[level]
    hyp = normalize(hyp_text, level)
    out = jiwer.process_words(" ".join(ref), " ".join(hyp) if hyp else "")
    err = [[0, 0, 0] for _ in clips]                       # S, D, I per clip
    for a in out.alignments[0]:
        if a.type == "substitute":
            for j in range(a.ref_start_idx, a.ref_end_idx): err[owner[j]][0] += 1
        elif a.type == "delete":
            for j in range(a.ref_start_idx, a.ref_end_idx): err[owner[j]][1] += 1
        elif a.type == "insert":
            err[owner[min(a.ref_start_idx, len(owner) - 1)]][2] += a.hyp_end_idx - a.hyp_start_idx
    nref = [0] * len(clips)
    for k in owner: nref[k] += 1
    return out, err, nref

def group_wer(err, nref, key):
    g = {}
    for c, e, n in zip(clips, err, nref):
        s = g.setdefault(c[key], [0, 0]); s[0] += sum(e); s[1] += n
    return {k: round(100 * v[0] / v[1], 1) for k, v in sorted(g.items()) if v[1]}

def per_block(err, nref):
    b = {x: [0, 0] for x in BLOCKS}
    for c, e, n in zip(clips, err, nref):
        b[c["block"]][0] += sum(e); b[c["block"]][1] += n
    return [b[x] for x in BLOCKS]

def ci(blocks_a, blocks_b=None, reps=10000, seed=1):
    rng, n, vals = random.Random(seed), len(BLOCKS), []
    for _ in range(reps):
        pick = [rng.randrange(n) for _ in range(n)]
        wa = 100 * sum(blocks_a[i][0] for i in pick) / sum(blocks_a[i][1] for i in pick)
        if blocks_b is not None:
            wa -= 100 * sum(blocks_b[i][0] for i in pick) / sum(blocks_b[i][1] for i in pick)
        vals.append(wa)
    vals.sort()
    return round(vals[int(0.025 * reps)], 1), round(vals[int(0.975 * reps)], 1)

REF = {lvl: reference(lvl) for lvl in ("raw", "norm")}
print(f"reference: {len(clips)} clips, {len(REF['norm'][0])} words (norm), {len(BLOCKS)} blocks; "
      f"normaliser {NORM_VERSION} sha256:{NORM_SHA}")
results = {}
for vdir in sorted(glob.glob(os.path.join(hypdir, "*"))):
    if not os.path.basename(vdir).startswith("meeting_v2"):   # other test sets in the same tree
        continue
    if not os.path.isdir(vdir):
        continue
    variant = os.path.basename(vdir).replace("meeting_v2.", "").replace("meeting_v2", "clean")
    for f in sorted(glob.glob(os.path.join(vdir, "*.txt"))):
        model = os.path.basename(f)[:-4]
        text = open(f, encoding="utf-8").read()
        r = {}
        for lvl in ("raw", "norm"):
            out, err, nref = score(text, lvl)
            blocks = per_block(err, nref)
            r[lvl] = {"wer": round(100 * out.wer, 1), "ci": ci(blocks), "S": out.substitutions,
                      "D": out.deletions, "I": out.insertions, "_blocks": blocks}
            if lvl == "norm":
                r["by_source"] = group_wer(err, nref, "source")
                r["by_speaker"] = group_wer(err, nref, "speaker")
                r["by_kind"] = group_wer(err, nref, "kind")
                le = [e for c, e in zip(clips, err) if c["kind"] == "line"]
                ln = [n for c, n in zip(clips, nref) if c["kind"] == "line"]
                r["lines_only"] = round(100 * sum(map(sum, le)) / sum(ln), 1)
                r["cer"] = round(100 * jiwer.cer(" ".join(REF["norm"][0]), " ".join(normalize(text))), 1)
        results.setdefault(variant, {})[model] = r

order = ["clean", "room", "room_snr15", "room_snr5", "phone", "teams"]
for v in [x for x in order if x in results] + [x for x in results if x not in order]:
    print(f"\n=== {v}")
    print(f"{'model':20s} {'WER raw':>8s} {'WER norm':>9s} {'95% CI':>12s} {'CER':>5s}  "
          f"{'lines':>6s}  {'eleven':>6s} {'google':>6s} {'zonos':>6s}  {'react.':>6s}")
    for m, r in sorted(results[v].items(), key=lambda x: x[1]["norm"]["wer"]):
        s = r["by_source"]
        print(f"{m:20s} {r['raw']['wer']:7.1f}% {r['norm']['wer']:8.1f}% "
              f"[{r['norm']['ci'][0]:4.1f}-{r['norm']['ci'][1]:4.1f}] {r['cer']:4.1f}% {r['lines_only']:5.1f}%  "
              f"{s.get('elevenlabs', 0):5.1f}% {s.get('google', 0):5.1f}% {s.get('zonos', 0):5.1f}%  "
              f"{r['by_kind'].get('reaction', 0):5.1f}%")
    if baseline and baseline in results[v]:
        b = results[v][baseline]["norm"]["_blocks"]
        for m, r in results[v].items():
            if m != baseline:
                lo, hi = ci(r["norm"]["_blocks"], b)
                d = r["norm"]["wer"] - results[v][baseline]["norm"]["wer"]
                sig = "" if lo <= 0 <= hi else "  (significant)"
                print(f"   {m} - {baseline}: {d:+.1f} pp [{lo:+.1f}, {hi:+.1f}]{sig}")
print("\nby speaker (norm WER, clean):")
for m, r in results.get("clean", {}).items():
    print(f"  {m:20s} " + "  ".join(f"{k} {v:4.1f}%" for k, v in r["by_speaker"].items()))
if json_out:
    for v in results.values():
        for r in v.values():
            for lvl in ("raw", "norm"):
                r[lvl].pop("_blocks", None)
    json.dump({"normaliser": NORM_VERSION, "normaliser_sha256": NORM_SHA, "results": results},
              open(json_out, "w", encoding="utf-8"), indent=1)

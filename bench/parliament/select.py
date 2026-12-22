# Pick the parliament test set from the ParCzech4Speech test split (unsegmented variant).
# A "speech" is a run of segments of one speaker in one source recording and one utterance (token id
# prefix up to ".p"), in token order. For each of the 30 test speakers one speech is drawn (seed 2026),
# preferring speeches of at least MIN_S seconds, and its first segments are kept up to CAP_S seconds.
# The speeches are then shuffled. No segment is dropped for disagreeing with Whisper: the corpus was
# already filtered with WhisperX and wav2vec 2.0, and more filtering would favour Whisper further.
# Usage: python3 -I select.py test_meta.json selection.tsv
#   test_meta.json: list of the segments' JSON metadata plus "key" and "tar" (see build_audio.py --meta)
import sys, json, random, collections

MIN_S, CAP_S, SEED = 60.0, 140.0, 2026
rows = json.load(open(sys.argv[1], encoding="utf-8"))


def tok_key(tok):
    # ps2013-004-01-002-020.u8.p1.s3.w12 -> sortable tuple
    head, rest = tok.split(".", 1)
    parts = [int(p[1:]) if p[1:].isdigit() else p for p in rest.split(".")]
    return (head, parts)


def utt(tok):
    return tok.rsplit(".p", 1)[0]


speeches = collections.defaultdict(list)
for r in rows:
    speeches[(r["vert"], utt(r["start_token_id"]))].append(r)
by_speaker = collections.defaultdict(list)
for k, segs in speeches.items():
    segs.sort(key=lambda r: tok_key(r["start_token_id"]))
    by_speaker[segs[0]["speaker"]].append((k, segs))

rng = random.Random(SEED)
picked = []
for spk in sorted(by_speaker):
    cands = sorted(by_speaker[spk], key=lambda x: x[0])
    long_ = [c for c in cands if sum(s["dur"] for s in c[1]) >= MIN_S]
    k, segs = rng.choice(long_) if long_ else max(cands, key=lambda c: sum(s["dur"] for s in c[1]))
    keep, total = [], 0.0
    for s in segs:
        if keep and total + s["dur"] > CAP_S:
            break
        keep.append(s); total += s["dur"]
    picked.append(keep)
rng.shuffle(picked)

with open(sys.argv[2], "w", encoding="utf-8") as f:
    f.write("speech\tseq\ttar\tkey\tspeaker\tvert\tstart_token_id\tdur\n")
    for i, segs in enumerate(picked, 1):
        for j, s in enumerate(segs, 1):
            f.write(f"p{i:02d}\t{j}\t{s['tar']}\t{s['key']}\t{s['speaker']}\t{s['vert']}\t{s['start_token_id']}\t{s['dur']:.3f}\n")
tot = sum(s["dur"] for segs in picked for s in segs)
print(f"{len(picked)} speeches, {sum(len(p) for p in picked)} segments, {tot / 60:.1f} min of speech")

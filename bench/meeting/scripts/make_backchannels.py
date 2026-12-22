# Pick short listener reactions ("jo", "jasne", ...) placed inside longer lines of another speaker.
# Deterministic (seed 7). Output TSV has the same first three columns as script.tsv, so the TTS
# generators can render it unchanged; column 4 holds "anchor=<line id>;pos=<0..1>".
# Usage: python3 -I scripts/make_backchannels.py script.tsv backchannel_words.tsv backchannels.tsv [count]
import sys, csv, random

tsv, words_tsv, out = sys.argv[1], sys.argv[2], sys.argv[3]
count = int(sys.argv[4]) if len(sys.argv) > 4 else 90
rng = random.Random(7)
# Reactions per listener, matching each speaker's style (see README); text is the reference.
WORDS = {r[0]: r[1:] for r in csv.reader(open(words_tsv, encoding="utf-8"), delimiter="\t")}
rows = list(csv.reader(open(tsv, encoding="utf-8"), delimiter="\t"))
long_rows = [r for r in rows if len(r[2]) >= 110]           # roughly 8 s and more
anchors = sorted(rng.sample(long_rows, min(count, len(long_rows))), key=rows.index)
with open(out, "w", encoding="utf-8") as f:
    for i, r in enumerate(anchors, 1):
        listener = rng.choice([s for s in WORDS if s != r[1]])
        word = rng.choice(WORDS[listener])
        pos = round(rng.uniform(0.35, 0.8), 2)
        f.write(f"bc-{i:03d}\t{listener}\t{word}\tanchor={r[0]};pos={pos}\n")
print(out, len(anchors), "reactions from", len(long_rows), "long lines")

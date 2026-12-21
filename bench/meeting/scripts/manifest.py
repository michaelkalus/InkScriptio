# Write or verify manifest.tsv: one row per clip that the meeting uses.
# Columns: id, speaker, source dir, file, text sha256, audio sha256.
# "write" records the current state; "verify" fails when a script text changed after its audio
# was generated (stale clip) or when an audio file changed or disappeared.
# Usage: manifest.py write|verify manifest.tsv script.tsv [backchannels.tsv] -- dir1 dir2 ...
import sys, csv, os, hashlib
mode, man = sys.argv[1], sys.argv[2]
sep = sys.argv.index("--")
tsvs, dirs = sys.argv[3:sep], sys.argv[sep + 1:]
h = lambda b: hashlib.sha256(b).hexdigest()
cur = {}
for t in tsvs:
    for r in csv.reader(open(t, encoding="utf-8"), delimiter="\t"):
        lid, sp, text = r[0], r[1], r[2]
        f = next((f"{d}/{lid}_{sp}.{e}" for d in dirs for e in ("wav", "mp3") if os.path.exists(f"{d}/{lid}_{sp}.{e}")), "")
        cur[lid] = [lid, sp, os.path.basename(os.path.dirname(f)) if f else "", os.path.basename(f),
                    h(text.encode("utf-8")), h(open(f, "rb").read()) if f else ""]
if mode == "write":
    with open(man, "w", encoding="utf-8") as o:
        o.write("id\tspeaker\tsource\tfile\ttext_sha256\taudio_sha256\n")
        for v in cur.values():
            o.write("\t".join(v) + "\n")
    print(man, len(cur), "clips")
else:
    old = {r[0]: r for r in csv.reader(open(man, encoding="utf-8"), delimiter="\t") if r[0] != "id"}
    bad = 0
    for lid, v in cur.items():
        o = old.get(lid)
        if not v[3]:
            print("MISSING AUDIO", lid); bad += 1
        elif not o:
            print("NEW (not in manifest)", lid); bad += 1
        elif o[4] != v[4]:
            print("STALE: text changed after generation", lid); bad += 1
        elif o[5] != v[5]:
            print("AUDIO CHANGED", lid); bad += 1
    for lid in old.keys() - cur.keys():
        print("REMOVED", lid); bad += 1
    print("ok" if not bad else f"{bad} problem(s)")
    sys.exit(1 if bad else 0)

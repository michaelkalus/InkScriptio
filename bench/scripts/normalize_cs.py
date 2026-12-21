# Czech text normalisation for ASR scoring (version 1, 2026-12-20). Tables: normalize_cs.tsv.
#   raw  : NFC, lower case, punctuation removed (what score.py v1 did)
#   norm : raw + numbers in words or digits -> digits, adjacent numbers joined into one token
#          (so "12 400", "12400" and the words for it are equal; an ICO read in pairs is one token),
#          canonical forms (%, Kc, x between numbers, decimal comma), fillers (ehm, hm) dropped.
#          Colloquial forms (bysme, novej, delaj) are NOT changed: the main metric stays verbatim.
# Usage:
#   normalize_cs.py [raw|norm] < text > tokens          (one line in, one line out)
#   normalize_cs.py --test normalize_cs_tests.tsv       (input<TAB>expected per line)
#   from normalize_cs import normalize                  (normalize(text, "norm") -> list of tokens)
import sys, os, re, csv, unicodedata

VERSION = "cs-norm-1"
_TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "normalize_cs.tsv")

def _load():
    t = {"word": {}, "canon": {}, "filler": set(), "dsuffix": [], "decimal": None, "phrase": []}
    ordh, ords, endh, ends, cpre, ctens, octens = {}, {}, [], [], {}, {}, {}
    for r in csv.reader(open(_TABLE, encoding="utf-8"), delimiter="\t"):
        if not r or r[0].startswith("#"):
            continue
        kind, val, forms = r[0], r[1], [f for f in r[2].split(",") if f]
        if kind == "card":
            for f in forms: t["word"][f] = ("add", int(val))
        elif kind == "mult":
            for f in forms: t["word"][f] = ("mult", int(val))
        elif kind == "ordh":
            ordh[val] = forms[0]
        elif kind == "ords":
            ords[val] = forms[0]
        elif kind == "endh":
            endh = forms
        elif kind == "ends":
            ends = forms
        elif kind == "cpre":
            cpre[int(val)] = forms
        elif kind == "ctens":
            ctens[int(val)] = forms
        elif kind == "octens":
            octens[int(val)] = forms[0]
        elif kind == "canon":
            for f in forms: t["canon"][f] = val
        elif kind == "filler":
            t["filler"].update(forms)
        elif kind == "dsuffix":
            t["dsuffix"] = sorted(forms, key=len, reverse=True)
        elif kind == "decimal":
            t["decimal"] = val
        elif kind == "phrase":
            t["phrase"].append((re.compile(r[2]), " " + val + " "))
    for val, stem in ordh.items():
        for e in endh: t["word"].setdefault(stem + e, ("add", int(val)))
    for val, stem in ords.items():
        for e in ends:
            v = int(val)
            t["word"].setdefault(stem + e, ("mult", v) if v >= 1000 else ("add", v))
    for u, pres in cpre.items():          # dva+a+dvacet, pet+a+dvacati, dva+a+dvacat+eho
        for p in pres:
            for tens, forms in ctens.items():
                for f in forms: t["word"][p + "a" + f] = ("add", tens + u)
            for tens, stem in octens.items():
                for e in endh: t["word"][p + "a" + stem + e] = ("add", tens + u)
    return t

T = _load()
BOUNDARY = "\u2016"      # sentence end: numbers are never joined across it

def _place(v):
    """Smallest value that may still be added after v inside one number."""
    if v >= 20 and v < 100 and v % 10 == 0:
        return 10
    if v >= 100 and v < 1000 and v % 100 == 0:
        return 100
    return 1

def _numbers(tokens):
    out, total, cur, small, last_mult, active = [], 0, 0, float("inf"), float("inf"), False

    def flush():
        nonlocal total, cur, small, last_mult, active
        if active:
            out.append(str(total + cur))
        total, cur, small, last_mult, active = 0, 0, float("inf"), float("inf"), False

    for tok in tokens:
        if tok == BOUNDARY:
            flush(); out.append(tok); continue
        if tok.isdigit():
            if tok.startswith("0") and len(tok) > 1 or len(tok) > 9:
                flush(); out.append(tok); continue          # codes, leading zeros: keep as typed
            kind, v = "add", int(tok)
            digit = True
        elif tok in T["word"]:
            kind, v = T["word"][tok]
            digit = False
        else:
            flush(); out.append(tok); continue
        if kind == "add" and v == 0:                               # a spoken zero is always its own digit
            flush(); out.append("0"); continue
        if kind == "add":
            if active and v < small:
                cur += v
                small = 1 if digit else _place(v)
            else:
                flush()
                cur, small, active = v, (1 if digit else _place(v)), True
        else:  # multiplier
            if v == 100:
                if active and 0 < cur < 20 and small == 1:         # dve ste, jedenact set
                    cur, small = cur * 100, 100
                elif active and cur == 0:                          # tisic sto
                    cur, small = 100, 100
                else:
                    flush(); cur, small, active = 100, 100, True
            else:
                if active and v < last_mult and cur > 0:
                    total += cur * v; cur = 0; small = v; last_mult = v
                elif not active:
                    total, cur, small, last_mult, active = v, 0, v, v, True
                else:
                    flush(); total, cur, small, last_mult, active = v, 0, v, v, True
    flush()
    return out

def _join_digits(tokens):
    out = []
    for tok in tokens:
        if tok == BOUNDARY:
            out.append(tok); continue
        if tok.isdigit() and out and out[-1].isdigit():
            out[-1] += tok
        else:
            out.append(tok)
    return out

def normalize(text, level="norm"):
    t = unicodedata.normalize("NFC", text).lower()
    if level == "raw":
        return "".join(c if (c.isalnum() or c.isspace()) else " " for c in t).split()
    for rx, rep in T["phrase"]:
        t = rx.sub(rep, t)
    t = re.sub(r"(\d\s*|\s)[x\u00d7]\s*(?=\d)", lambda m: m.group(1) + " \u00d7 ", t)               # 245 x 4
    t = re.sub(r"(\d)[,.](\d)(?!\d{2}\b)", lambda m: f"{m.group(1)} {T['decimal']} {m.group(2)}", t)  # 0,5
    t = re.sub(r"(\d)\s+(\d{3})\b", r"\1\2", t)                               # 12 400
    t = re.sub(r"(\d)\s+(\d{3})\b", r"\1\2", t)                               # 2 100 000
    if T["dsuffix"]:
        t = re.sub(r"(\d)-?(" + "|".join(map(re.escape, T["dsuffix"])) + r")\b", r"\1", t)  # 15ti
    t = re.sub(r"(\d)(?=[^\W\d_])|(?<=[^\W\d_])(\d)", lambda m: (m.group(1) or "") + " " + (m.group(2) or ""), t)
    t = re.sub(r"[.?!;:](?=\s|$)", " \u2016 ", t)                        # sentence ends
    t = t.replace("%", " % ")
    toks = "".join(c if (c.isalnum() or c.isspace() or c in "%\u00d7\u2016") else " " for c in t).split()
    toks = [T["canon"].get(w, w) for w in toks if w not in T["filler"]]
    return [w for w in _join_digits(_numbers(toks)) if w != BOUNDARY]

def _test(path):
    bad = 0
    for r in csv.reader(open(path, encoding="utf-8"), delimiter="\t"):
        if not r or r[0].startswith("#"):
            continue
        got = " ".join(normalize(r[0]))
        if got != r[1]:
            bad += 1
            print(f"FAIL: {r[0]!r}\n   got      {got!r}\n   expected {r[1]!r}")
    print(f"{VERSION}: {'all tests passed' if not bad else str(bad) + ' failed'}")
    return bad

if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--test":
        sys.exit(1 if _test(sys.argv[2]) else 0)
    lvl = sys.argv[1] if len(sys.argv) > 1 else "norm"
    for line in sys.stdin:
        print(" ".join(normalize(line, lvl)))

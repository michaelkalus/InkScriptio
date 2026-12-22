# Build listen.html: a local page for a blind human check of every synthesized line.
# ASR outputs are deliberately NOT shown. State is kept in the browser (localStorage)
# and exported as review.tsv (id, speaker, status, spoken_reference, note).
# Usage: python3 -I scripts/make_listen.py script.tsv listen.html out/elevenlabs out/google out/zonos
import sys, csv, os, json

tsv, out_html, dirs = sys.argv[1], sys.argv[2], sys.argv[3:]
base = os.path.dirname(os.path.abspath(out_html))
rows = []
for r in csv.reader(open(tsv, encoding="utf-8"), delimiter="\t"):
    lid, sp, text = r[0], r[1], r[2]
    src = next((f"{d}/{lid}_{sp}.{e}" for d in dirs for e in ("wav", "mp3")
                if os.path.exists(f"{d}/{lid}_{sp}.{e}")), None)
    if not src:
        sys.exit(f"missing audio for {lid}")
    rows.append({"id": lid, "sp": sp, "text": text,
                 "audio": os.path.relpath(os.path.abspath(src), base),
                 "src": os.path.basename(os.path.dirname(src))})

data = json.dumps(rows, ensure_ascii=True)
page = r"""<!DOCTYPE html>
<html lang="cs"><head><meta charset="utf-8"><title>Poslech replik</title>
<style>
body{font:15px/1.45 -apple-system,system-ui,sans-serif;margin:0;background:#f6f5f3;color:#222}
header{position:sticky;top:0;background:#093c5b;color:#fff;padding:10px 16px;display:flex;gap:16px;align-items:center;z-index:2}
header button{background:#fff;color:#093c5b;border:0;border-radius:4px;padding:5px 10px;cursor:pointer}
.help{font-size:13px;opacity:.85}
main{max-width:980px;margin:0 auto;padding:12px}
.row{background:#fff;border:2px solid transparent;border-radius:6px;padding:10px 12px;margin:8px 0;display:grid;grid-template-columns:110px 1fr 190px;gap:10px;align-items:start}
.row.cur{border-color:#093c5b}
.row.ok{background:#eef7ee}.row.edit{background:#fff6e0}.row.drop{background:#fbe9e9}
.meta{font-size:13px;color:#555}.meta b{color:#222;font-size:14px}
textarea{width:100%;box-sizing:border-box;font:inherit;border:1px solid #ccc;border-radius:4px;padding:6px;resize:vertical}
textarea.changed{border-color:#c98a00;background:#fffbe9}
.btns button{margin:0 4px 4px 0;padding:4px 8px;border:1px solid #bbb;border-radius:4px;background:#fafafa;cursor:pointer}
.btns button.on{background:#093c5b;color:#fff;border-color:#093c5b}
input.note{width:100%;box-sizing:border-box;margin-top:4px;font-size:13px;padding:4px;border:1px solid #ddd;border-radius:4px}
.orig{font-size:12px;color:#777;margin-top:4px}
</style></head><body>
<header><b>Poslech replik</b><span id="prog"></span>
<label>Rychlost <select id="rate"><option>0.8</option><option selected>1</option><option>1.25</option><option>1.5</option></select></label>
<label><input type="checkbox" id="auto" checked> auto dalsi</label>
<button id="exp">Export review.tsv</button><button id="next">Dalsi nehodnocena</button>
<span class="help">Mezernik = prehrat, 1 = OK, 2 = upravit text, 3 = vyradit, J/K = dalsi/predchozi, Enter v textu = ulozit</span></header>
<main id="list"></main>
<script>
const ROWS = __DATA__;
const KEY = "asr-bench-listen-v1";
const st = JSON.parse(localStorage.getItem(KEY) || "{}");
const audio = new Audio();
let cur = 0;
function save(){ localStorage.setItem(KEY, JSON.stringify(st)); prog(); }
function prog(){ const n = ROWS.filter(r => st[r.id] && st[r.id].status).length;
  document.getElementById("prog").textContent = n + " / " + ROWS.length; }
function el(t, a, c){ const e = document.createElement(t); Object.assign(e, a || {}); (c || []).forEach(x => e.append(x)); return e; }
const list = document.getElementById("list");
ROWS.forEach((r, i) => {
  const s = st[r.id] || {};
  const ta = el("textarea", {rows: 2, value: s.ref !== undefined ? s.ref : r.text});
  const note = el("input", {className: "note", placeholder: "poznamka (volitelne)", value: s.note || ""});
  const btns = el("div", {className: "btns"});
  const box = el("div", {className: "row", id: "r" + i});
  [["ok", "1 OK"], ["edit", "2 Upravit"], ["drop", "3 Vyradit"]].forEach(([k, lab]) => {
    const b = el("button", {textContent: lab}); b.dataset.k = k;
    b.onclick = () => setStatus(i, k); btns.append(b); });
  const play = el("button", {textContent: "Prehrat"}); play.onclick = () => { go(i); playCur(); };
  btns.append(play);
  const orig = el("div", {className: "orig"});
  box.append(el("div", {className: "meta", innerHTML: "<b>" + r.id + "</b><br>" + r.sp + " &middot; " + r.src}),
             el("div", {}, [ta, orig]), el("div", {}, [btns, note]));
  box.onclick = () => go(i, true);
  ta.oninput = () => { mark(i); };
  ta.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); setStatus(i, ta.value.trim() === r.text ? "ok" : "edit"); ta.blur(); } };
  note.oninput = () => { (st[r.id] = st[r.id] || {}).note = note.value; save(); };
  r._ta = ta; r._box = box; r._btns = btns; r._orig = orig;
  list.append(box); paint(i);
});
function mark(i){ const r = ROWS[i]; const ch = r._ta.value.trim() !== r.text;
  r._ta.classList.toggle("changed", ch); r._orig.textContent = ch ? "puvodni: " + r.text : ""; }
function paint(i){ const r = ROWS[i]; const s = st[r.id] || {};
  r._box.classList.remove("ok", "edit", "drop"); if (s.status) r._box.classList.add(s.status);
  r._btns.querySelectorAll("button[data-k]").forEach(b => b.classList.toggle("on", b.dataset.k === s.status)); mark(i); }
function setStatus(i, k){ const r = ROWS[i]; const s = st[r.id] = st[r.id] || {};
  s.status = k; s.ref = r._ta.value.trim(); save(); paint(i);
  if (k === "edit" && r._ta.value.trim() === r.text) { r._ta.focus(); return; }
  if (document.getElementById("auto").checked && i + 1 < ROWS.length) { go(i + 1); playCur(); } }
function go(i, noScroll){ ROWS[cur]._box.classList.remove("cur"); cur = i; ROWS[cur]._box.classList.add("cur");
  if (!noScroll) ROWS[cur]._box.scrollIntoView({block: "center"}); }
function playCur(){ audio.src = ROWS[cur].audio; audio.playbackRate = +document.getElementById("rate").value; audio.play(); }
document.addEventListener("keydown", e => {
  if (["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement.tagName)) return;
  if (e.key === " ") { e.preventDefault(); if (!audio.paused && audio.src.endsWith(ROWS[cur].audio)) audio.pause(); else playCur(); }
  else if (e.key === "1") setStatus(cur, "ok");
  else if (e.key === "2") { setStatus(cur, "edit"); }
  else if (e.key === "3") setStatus(cur, "drop");
  else if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); if (cur + 1 < ROWS.length) go(cur + 1); }
  else if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); if (cur > 0) go(cur - 1); }
});
document.getElementById("next").onclick = () => { const i = ROWS.findIndex(r => !(st[r.id] && st[r.id].status)); if (i >= 0) { go(i); playCur(); } };
document.getElementById("exp").onclick = () => {
  const clean = v => (v || "").replace(/[\t\n]/g, " ");
  const lines = ["id\tspeaker\tsource\tstatus\tspoken_reference\tnote"].concat(ROWS.map(r => { const s = st[r.id] || {};
    return [r.id, r.sp, r.src, s.status || "", clean(s.ref !== undefined ? s.ref : r.text), clean(s.note)].join("\t"); }));
  const a = el("a", {href: URL.createObjectURL(new Blob([lines.join("\n") + "\n"], {type: "text/tab-separated-values"})), download: "review.tsv"});
  a.click(); };
go(0); prog();
</script></body></html>
"""
open(out_html, "w", encoding="ascii").write(page.replace("__DATA__", data))
print(out_html, len(rows), "lines")

#!/usr/bin/env python3
"""
Ollama benchmark script for InkScriptio.

Measures generation speed (tokens/s) across short/medium/long prompts.
Simulates real summarization workload (Czech transcription text).

Standalone script — no Django or pip dependencies required.

Usage:
    python3 scripts/benchmark_ollama.py [base_url] [model]

Examples:
    python3 scripts/benchmark_ollama.py
    python3 scripts/benchmark_ollama.py http://localhost:11434
    python3 scripts/benchmark_ollama.py http://192.168.1.100:11434 qwen3-8b-48k
    python3 scripts/benchmark_ollama.py http://192.168.1.100:11434 qwen2.5-72b-instruct-q4_K_M-120k
"""

import sys
import json
import time
import urllib.request
import urllib.error


# ---------------------------------------------------------------------------
# Test prompts (Czech transcription summaries — realistic workload)
# ---------------------------------------------------------------------------

PROMPT_SHORT = """Napiš stručné shrnutí (3 věty) tohoto přepisu schůzky:

Petr: Dobré ráno všem. Dnes probereme výsledky za Q3.
Jana: Tržby vzrostly o 12 procent oproti minulému čtvrtletí.
Petr: Skvělé. Jaké jsou plány na Q4?
Jana: Plánujeme rozšíření do nových regionů a spuštění nového produktu.
Petr: Děkuji. Příští schůzka bude za dva týdny.

Shrnutí:"""

PROMPT_MEDIUM = """Napiš stručné shrnutí (5 vět) tohoto přepisu pracovní schůzky:

Moderátor: Vítejte na dnešní strategické poradě. Na programu máme tři body.
Tomáš: První bod je aktualizace projektu migrace na cloud. Dokončili jsme přesun prvních dvou serverů.
Eva: Narazili jsme na problém s kompatibilitou starší verze databáze. Potřebujeme přibližně dva týdny na opravu.
Tomáš: Rozumím. Máme záložní plán?
Eva: Ano, v nejhorším případě udržíme stávající infrastrukturu ještě tři měsíce.
Moderátor: Dobře. Druhý bod je náborová situace. Lucie, jak to vypadá?
Lucie: Máme otevřené čtyři pozice. Na dvě z nich jsou kandidáti v závěrečném kole pohovorů.
Moderátor: Výborně. Třetí bod je rozpočet. Martin?
Martin: Čerpáme v souladu s plánem. Rezerva je přibližně osm procent.
Moderátor: Skvělé zprávy. Příští porada bude za čtrnáct dní, opět ve čtvrtek ráno.
Lucie: Mohli bychom ji posunout na pátek? Mám ve čtvrtek konflikt.
Moderátor: Samozřejmě. Pátek ve deset hodin všem vyhovuje?
Tomáš: Mně ano.
Eva: I mně.
Martin: Souhlasím.
Moderátor: Domluveno. Hezký den všem.

Shrnutí:"""

PROMPT_LONG = """Napiš detailní shrnutí (8-10 vět) tohoto přepisu obchodního jednání:

Obchodní ředitel Pavel: Vítám vás na dnešním jednání se zástupci společnosti TechPartner. Máme před sebou důležitá rozhodnutí ohledně partnerství na příští rok.
Zástupce partnera David: Děkujeme za pozvání. Přinášíme nabídku rozšířené spolupráce v oblasti cloudových řešení.
Pavel: Prosím, představte nám konkrétní podmínky.
David: Navrhujeme tříletou smlouvu s garantovanou kapacitou deseti tisíc uživatelů. Cena by byla o patnáct procent nižší než současná tržní sazba.
Finanční ředitelka Alena: To zní zajímavě. Jaké jsou podmínky předčasného ukončení smlouvy?
David: Standardní výpovědní lhůta je šest měsíců s penalizací ve výši třech měsíčních poplatků.
Alena: Potřebujeme kratší výpovědní lhůtu, maximálně tři měsíce, bez penalizace po prvním roce.
David: To je nad rámec našich standardních podmínek. Musím konzultovat s vedením.
Technický ředitel Roman: Mám otázku k migraci dat. Jak dlouho trvá přechod na vaši platformu?
David: Standardní migrace trvá čtyři až šest týdnů v závislosti na objemu dat.
Roman: My máme přibližně padesát terabajtů historických dat. Odhad?
David: V takovém případě počítejte s osmi až dvanácti týdny. Zajistíme vám dedikovaný migrační tým.
Roman: A jaká je dostupnost služby? Potřebujeme alespoň 99,9 procenta.
David: Garantujeme 99,95 procenta s finančními kompenzacemi při výpadcích.
Pavel: To splňuje naše požadavky. Aleno, co finanční stránka?
Alena: Celkové náklady za tři roky by byly přibližně čtyři miliony korun. Oproti současnému řešení ušetříme asi šestset tisíc.
Pavel: Pokud se dohodneme na výpovědních podmínkách, jsem připraven smlouvu podepsat.
David: Vrátím se s odpovědí do pátku.
Pavel: Výborně. Shrneme si tedy akční kroky: David konzultuje výpovědní podmínky, Roman připraví technickou specifikaci migrace a Alena zpracuje finanční analýzu. Schůzka příští úterý ve dvě.

Shrnutí:"""

TESTS = [
    ("Krátký text  ", PROMPT_SHORT,  "~50 slov vstup,   ~3 věty výstup"),
    ("Střední text ", PROMPT_MEDIUM, "~200 slov vstup,  ~5 vět výstup"),
    ("Dlouhý text  ", PROMPT_LONG,   "~400 slov vstup, ~8-10 vět výstup"),
]


# ---------------------------------------------------------------------------
# Ollama API helpers
# ---------------------------------------------------------------------------

def get_models(base_url):
    """Return list of installed model names."""
    try:
        req = urllib.request.Request(f"{base_url}/api/tags")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
            return [m["name"] for m in data.get("models", [])]
    except Exception:
        return []


def generate(base_url, model, prompt, timeout=300):
    """Call /api/generate (non-streaming). Returns full response dict."""
    payload = json.dumps({
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.1},
    }).encode()
    req = urllib.request.Request(
        f"{base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def ns_to_s(ns):
    return ns / 1_000_000_000


# ---------------------------------------------------------------------------
# Benchmark runner
# ---------------------------------------------------------------------------

def run_benchmark(base_url, model):
    print()
    print("=" * 64)
    print(f"  InkScriptio — Ollama Benchmark")
    print(f"  Server : {base_url}")
    print(f"  Model  : {model}")
    print("=" * 64)

    results = []

    for label, prompt, description in TESTS:
        print(f"\n[{label}]  {description}")
        print("  Spouštím... ", end="", flush=True)

        wall_start = time.monotonic()
        try:
            resp = generate(base_url, model, prompt)
        except urllib.error.URLError as e:
            print(f"CHYBA: {e}")
            results.append(None)
            continue
        except Exception as e:
            print(f"CHYBA: {e}")
            results.append(None)
            continue
        wall_elapsed = time.monotonic() - wall_start

        eval_tokens   = resp.get("eval_count", 0)
        eval_dur_s    = ns_to_s(resp.get("eval_duration", 0))
        prompt_tokens = resp.get("prompt_eval_count", 0)
        prompt_dur_s  = ns_to_s(resp.get("prompt_eval_duration", 0))
        load_dur_s    = ns_to_s(resp.get("load_duration", 0))
        total_dur_s   = ns_to_s(resp.get("total_duration", 0))

        tok_per_s = eval_tokens / eval_dur_s if eval_dur_s > 0 else 0
        prompt_tok_per_s = prompt_tokens / prompt_dur_s if prompt_dur_s > 0 else 0

        print("hotovo")
        print(f"  Načtení modelu       : {load_dur_s:.1f}s")
        print(f"  Prompt ({prompt_tokens:4d} tokenů): {prompt_dur_s:.1f}s  ({prompt_tok_per_s:.0f} tok/s)")
        print(f"  Generování ({eval_tokens:4d} tok) : {eval_dur_s:.1f}s  → {tok_per_s:.2f} tok/s")
        print(f"  Celkem (wall clock)  : {wall_elapsed:.1f}s")

        results.append({
            "label": label.strip(),
            "tok_per_s": tok_per_s,
            "eval_tokens": eval_tokens,
            "eval_dur_s": eval_dur_s,
            "total_dur_s": total_dur_s,
            "load_dur_s": load_dur_s,
        })

    # Summary table
    print()
    print("-" * 64)
    print(f"  {'Test':<16} {'Generování':<12} {'tok/s':<10} {'Celkem'}")
    print("-" * 64)
    for r in results:
        if r is None:
            print(f"  {'ERROR':<16}")
            continue
        print(
            f"  {r['label']:<16} "
            f"{r['eval_tokens']:>5} tok / {r['eval_dur_s']:>5.1f}s   "
            f"{r['tok_per_s']:>6.2f}     "
            f"{r['total_dur_s']:>6.1f}s"
        )
    print("-" * 64)

    valid = [r for r in results if r is not None]
    if valid:
        avg = sum(r["tok_per_s"] for r in valid) / len(valid)
        print(f"  Průměr tok/s: {avg:.2f}")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    base_url = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:11434"

    # Check connectivity
    models = get_models(base_url)
    if not models:
        print(f"ERROR: Ollama server na {base_url} není dostupný nebo nemá žádné modely.")
        print("Spusť: ollama serve")
        return 1

    # Determine model
    if len(sys.argv) > 2:
        model = sys.argv[2]
    else:
        # Auto-select: prefer 48k, then 24k, then 120k, then any qwen model
        preferred = [m for m in models if "48k" in m] or \
                    [m for m in models if "24k" in m] or \
                    [m for m in models if "120k" in m] or \
                    [m for m in models if "qwen" in m.lower()]
        model = preferred[0] if preferred else models[0]
        print(f"Model autodetekován: {model}")
        print(f"Dostupné modely: {', '.join(models)}")

    run_benchmark(base_url, model)
    return 0


if __name__ == "__main__":
    sys.exit(main())

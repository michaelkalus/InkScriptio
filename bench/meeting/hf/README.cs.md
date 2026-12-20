# Česká syntetická porada pro měření přesnosti přepisu (meeting_v2)

> **Syntetická řeč, jen k vyhodnocování.** Všechny hlasy jsou strojově vygenerované. Osoby, firmy i čísla jsou smyšlené. Na datech netrénujte modely a nevybírejte podle nich checkpointy.

## O InkScriptiu

[InkScriptio](https://github.com/michaelkalus/InkScriptio) je open-source (MIT) aplikace pro přepis a shrnutí nahrávek, kterou si provozujete sami na vlastním serveru nebo Macu. Nahrávky tak nemusí opustit vaši infrastrukturu. Nabízí několik lokálních modelů pro převod řeči na text (Whisper, NVIDIA Parakeet a Canary, Qwen3-ASR a další) a volitelně i cloudové služby.

Tuto sadu jsme vytvořili, abychom podle dat rozhodli, který model má InkScriptio pro češtinu používat ve výchozím nastavení. Zveřejňujeme ji, aby si naše čísla mohl kdokoli ověřit a stejným způsobem změřit i jakýkoli jiný model.

## Co tu najdete

Tento repozitář obsahuje **pouze zvuk** testovací sady porady.

Reference, časová osa, RTTM, hodnoticí skripty, výsledky a úplný popis datasetu jsou v repozitáři InkScriptio, který je jejich jediným zdrojem: [`bench/meeting/`]({{GITHUB}}/tree/{{GIT_REF}}/bench/meeting). Nahrané soubory odpovídají commitu `{{GIT_REF}}`.

Nahrávka zachycuje 58 minut dlouhou poradu šesti lidí. Obsahuje:

- skákání do řeči a krátké reakce,
- hovorovou češtinu,
- čísla, částky, data a identifikátory,
- anglicismy,
- německý přízvuk.

Stejná časová osa je v šesti verzích, takže pro všechny platí jedna reference. Všechny soubory jsou 16 kHz mono a trvají 3 465,5 s. Kontrolní součty SHA-256 jsou v `SHA256SUMS`.

| Soubor | Verze |
|---|---|
| `audio/meeting_v2.wav` | Čistý mix |
| `audio/meeting_v2.room.wav` | Místnost 7 × 5 × 3 m, dozvuk 0,5 s, jeden mikrofon na stole |
| `audio/meeting_v2.room_snr15.wav` | Místnost a kancelářský šum, odstup 15 dB |
| `audio/meeting_v2.room_snr5.wav` | Místnost a kancelářský šum, odstup 5 dB |
| `audio/meeting_v2.phone.wav` | Telefon (G.711) |
| `audio/meeting_v2.teams.wav` | Videohovor (Opus, výpadky paketů, šum) |

## Jak spustit celý benchmark (všechny tři sady)

Porada je jednou ze tří hodinových testovacích sad. Každá zachycuje jiný typ řeči, takže pořadí modelů neurčuje žádná z nich sama:

| Sada | Řeč | Odkud je zvuk |
|---|---|---|
| Krysař | Audiokniha: jedna čtenářka, čtená řeč | Sestaví ho z volně dostupné nahrávky LibriVox skript `bench/krysar/build_audio.py` |
| Porada | Syntetický dialog, 6 mluvčích, 6 verzí | **Tento repozitář** |
| Sněmovna | Skutečné projevy 30 poslanců | Sestaví ho z korpusu ParCzech4Speech (ÚFAL MFF UK, CC BY) skript `bench/parliament/build_audio.py` |

Úplný postup je v [`bench/README.md`]({{GITHUB}}/blob/{{GIT_REF}}/bench/README.md#run-the-whole-benchmark). Ve zkratce:

```sh
git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio && git checkout {{GIT_REF}}
python3 -m venv .venv-score && .venv-score/bin/pip install -r bench/requirements-score.txt numpy huggingface_hub

# 1. zvuk (skripty ověří každé stažení a vypíšou SHA-256 výsledku)
python3 -I bench/krysar/build_audio.py /tmp/krysar krysar60.wav
.venv-score/bin/python -I bench/parliament/build_audio.py /tmp/parczech bench/parliament/selection.tsv parliament_v1.wav
.venv-score/bin/hf download InkScriptio/czech-meeting-asr-bench --repo-type dataset --local-dir meeting
(cd meeting && shasum -a 256 -c SHA256SUMS)

# 2. každý soubor přepište svým modelem do prostého textu:
#    hyp_krysar/<model>.txt, hyp_parl/<model>.txt, hyp_meeting/<název souboru bez .wav>/<model>.txt

# 3. vyhodnocení
.venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref hyp_krysar/*.txt
.venv-score/bin/python -I bench/meeting/scripts/score_meeting.py bench/meeting/reference/meeting_v2.segments.json hyp_meeting
.venv-score/bin/python -I bench/parliament/score_parliament.py bench/parliament/reference/parliament_v1.segments.json hyp_parl/*.txt
```

Každý skript vypíše WER a CER na dvou úrovních (`raw` a `norm` s českým normalizátorem), 95% interval spolehlivosti a otisk normalizátoru. Výsledky lze porovnávat jen při stejném otisku.

## Jak změřit jen poradu

```sh
git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio && git checkout {{GIT_REF}}
pip install -r bench/requirements-score.txt
# každý soubor přepište do hyp/<název souboru bez .wav>/<model>.txt, potom:
python -I bench/meeting/scripts/score_meeting.py bench/meeting/reference/meeting_v2.segments.json hyp
```

Postup a výsledky popisuje stránka [Měření přesnosti]({{GITHUB}}/blob/{{GIT_REF}}/user_manual/docs/admin/benchmark.md).

## Licence

- Zvuk a referenční soubory InkScriptia jsou pod licencí **CC BY-NC 4.0**.
- **Dodatečné svolení:** s touto sadou smí kdokoli, i firma, vyhodnotit jakýkoli model, včetně komerčních, a výsledky zveřejnit s uvedením zdroje.
- Hlasy pocházejí z Google Cloud TTS (S1, S3), ElevenLabs (S2, S4) a ZONOS3-Mini (S5, S6). Vedle naší licence platí i podmínky těchto poskytovatelů.
- **Zakázáno je:**
    - trénovat nebo dolaďovat modely, vybírat podle sady checkpointy,
    - stavět syntézu řeči nebo klonování hlasu,
    - prodávat dataset,
    - vydávat hlasy za skutečné lidi.

Úplné podmínky jsou v [DATASET.md]({{GITHUB}}/blob/{{GIT_REF}}/bench/meeting/DATASET.md).

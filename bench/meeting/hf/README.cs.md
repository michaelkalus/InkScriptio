# Česká syntetická porada pro měření přesnosti přepisu (meeting_v2)

> **Syntetická řeč, jen k vyhodnocování.** Všechny hlasy jsou strojově vygenerované. Osoby, firmy i čísla jsou smyšlené. Na datech netrénujte modely a nevybírejte podle nich checkpointy.

Dataset obsahuje 58 minut dlouhou poradu fiktivní firmy, na které mluví šest lidí. Vytvořili jsme ji, abychom mohli porovnávat modely pro přepis češtiny na tom, co dělá potíže na skutečných poradách:

- skákání do řeči a krátké reakce („jo“, „přesně“),
- hovorová čeština, nedokončené věty a opravy,
- čísla, částky, data, čísla faktur a IČO,
- anglicismy,
- německý přízvuk.

Stejná časová osa je ve šesti verzích, takže pro všechny platí jedna reference:

| Soubor | Verze |
|---|---|
| `audio/meeting_v2.wav` | Čistý mix |
| `audio/meeting_v2.room.wav` | Místnost 7 × 5 × 3 m, dozvuk 0,5 s, jeden mikrofon na stole |
| `audio/meeting_v2.room_snr15.wav` | Místnost a kancelářský šum, odstup 15 dB |
| `audio/meeting_v2.room_snr5.wav` | Místnost a kancelářský šum, odstup 5 dB |
| `audio/meeting_v2.phone.wav` | Telefon (G.711) |
| `audio/meeting_v2.teams.wav` | Videohovor (Opus, výpadky paketů, šum) |

Všechny soubory jsou 16 kHz mono a trvají 3 465,5 s. Kontrolní součty SHA-256 jsou v `audio/SHA256SUMS`.

## Reference

- Obsahuje 442 replik a 90 krátkých reakcí, celkem 532 klipů. Po normalizaci je to 7 470 slov. Lidé mluví přes sebe celkem 144 s.
- Každý klip poslechl člověk. Kde hlas řekl něco jiného, než stálo ve scénáři, odpovídá reference tomu, co skutečně zaznělo. Seznam takových replik je v `bench/meeting/reference.tsv`.
- Složka `bench/meeting/reference/` obsahuje:
    - `meeting_v2.segments.json`: každý klip s mluvčím, začátkem, koncem, textem a zdrojem hlasu,
    - `meeting_v2.ref.txt`: referenční text,
    - `meeting_v2.rttm` a `meeting_v2.uem`: podklady pro měření diarizace,
    - `meeting_v2.variants.json`: parametry zhoršených verzí.

## Jak změřit vlastní model

1. Přepište každou verzi svým modelem.
2. Výsledek uložte jako prostý text do `hyp/<verze>/<model>.txt`. Verze se jmenuje stejně jako zvukový soubor bez `.wav`, například `meeting_v2` nebo `meeting_v2.room`.
3. Spusťte vyhodnocení:

```sh
pip install -r bench/requirements-score.txt
python -I bench/meeting/scripts/score_meeting.py bench/meeting/reference/meeting_v2.segments.json hyp \
    [--baseline JINY_MODEL] [--json vysledky.json]
```

Skript vypíše:

- WER ve dvou úrovních: `raw` a `norm` (v `norm` platí čísla napsaná slovy i číslicemi za totéž),
- 95% interval spolehlivosti metodou bootstrap přes 12 bloků scénáře,
- CER,
- WER zvlášť podle zdroje hlasu a pro krátké reakce,
- s volbou `--baseline` párové rozdíly proti zvolenému modelu.

Čísla jsou srovnatelná, jen když se shoduje hash normalizátoru, který skript vypíše. Normalizátor otestujete příkazem:

```sh
python -I bench/scripts/normalize_cs.py --test bench/scripts/normalize_cs_tests.tsv
```

## Hlasy

| Mluvčí | Zdroj | Hlas |
|---|---|---|
| S1, S3 | Google Cloud TTS, Chirp 3 HD | Aoede, Leda |
| S2, S4 | ElevenLabs `eleven_v4` | Knihovní hlasy „Karel – Czech Broadcast Reporter“ a „HoMar – Friendly“ |
| S5, S6 | ZONOS3-Mini (Zyphra, Apache-2.0) | Vestavěný hlas `wolfgang`; směs tří embeddingů, nejde o klon skutečné osoby |

## Licence

- **Scénář, reference a soubory časové osy** jsou pod licencí CC BY-NC 4.0.
- **Dodatečné svolení:** dataset smí kdokoli, i firma, použít k vyhodnocení jakéhokoli modelu, včetně komerčních, a výsledky zveřejnit s uvedením zdroje.
- **Zvuk** vznikl u uvedených poskytovatelů a vedle naší licence platí i jejich podmínky. ElevenLabs zakazuje použít výstup k vývoji konkurenčních produktů a modelů. Google zakazuje trénovat jím konkurenční syntézu řeči.

| Použití | Smí se? |
|---|---|
| Měřit libovolný model, i komerční, i ve firmě | Ano |
| Zveřejňovat výsledky (články, srovnání, stránky produktu) | Ano, s uvedením zdroje |
| Šířit dataset dál, i upravený | Ano, nekomerčně, s uvedením zdroje a pod CC BY-NC 4.0 |
| Trénovat nebo dolaďovat model, vybírat podle sady checkpointy či nastavení | **Ne** |
| Stavět syntézu řeči nebo klonování hlasu | **Ne** |
| Prodávat dataset nebo ho zahrnout do placeného produktu | **Ne** |
| Vydávat hlasy za skutečné lidi | **Ne** |

Podrobnosti jsou v `bench/meeting/DATASET.md` (anglicky). Toto shrnutí není právní rada, rozhoduje text licence a aktuální podmínky poskytovatelů.

Citace: „InkScriptio synthetic Czech meeting benchmark (meeting_v2)“, https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench

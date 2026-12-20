# Česká syntetická porada pro měření přesnosti přepisu (meeting_v2)

> **Syntetická řeč, jen k vyhodnocování.** Všechny hlasy jsou strojově vygenerované. Osoby, firmy i čísla jsou smyšlené. Na datech netrénujte modely a nevybírejte podle nich checkpointy.

Tento repozitář obsahuje **pouze zvuk** testovací sady porady z projektu [InkScriptio](https://github.com/michaelkalus/InkScriptio).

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

## Jak změřit model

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

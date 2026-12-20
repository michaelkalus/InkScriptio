# Měření přesnosti modelů

Tato stránka popisuje, jak měříme přesnost a rychlost modelů pro přepis češtiny a jak měření může zopakovat kdokoliv. Stejný postup funguje i pro model, který InkScriptio nenabízí.

Skripty a data jsou v repozitáři ve složce [`bench/`](https://github.com/michaelkalus/InkScriptio/tree/dev/bench). K vyhodnocení stačí přepis v podobě prostého textu. Nezáleží tedy na tom, jaký model ho vytvořil ani na jakém hardwaru běžel.

## Co měříme

Používáme tři testovací sady, které se navzájem doplňují. O výchozím modelu nerozhoduje žádná z nich sama.

| Sada | Obsah | Délka | Co ukáže |
|---|---|---|---|
| **Krysař** | Audiokniha LibriVox (Viktor Dyk, volné dílo), jedna čtenářka | 60 min | Čtenou řeč, starší češtinu a vlastní jména |
| **Porada** | Syntetická porada fiktivní firmy, 6 mluvčích, 5 zhoršených variant | 58 min | Dialog, překrývání mluvčích, hovorovou řeč, čísla, přízvuk, ozvěnu, šum a telefon |
| **Sněmovna** | Skutečné projevy 30 poslanců z let 2014–2023 (ParCzech4Speech) | 60 min | Skutečné lidi, sál a ozvučení, spontánnější řeč a různé hlasy |

Hlavní metrikou je **WER**, tedy podíl chybných slov: záměn, vynechaných a vložených slov vůči počtu slov reference. Doplňuje ji **CER**, stejná míra počítaná po znacích. Nižší hodnota je lepší.

## Jak jsme k výsledkům došli

### Krysař

- **Zvuk:** prvních 3 600 s nahrávky `krysar_2007_librivox` z archive.org. Skript `bench/krysar/build_audio.py` stáhne kapitoly 1–13, ověří jejich kontrolní součty SHA-1 zveřejněné na archive.org a spojí je do 16 kHz mono WAV. Na konci vypíše SHA-256 výsledných vzorků. Správná hodnota je `e71d6d3bb6b4d5c13f1737c5fa543b74c629956ebc449461eb623a8ce329ac2a` (ověřeno s ffmpeg 8.1).
- **Reference:** text kapitol I–XI z české Wikisource. K němu patří i to, co čtenářka nahlas říká navíc: úvodní a závěrečné hlášky LibriVox ke každé kapitole a začátek kapitoly XII, který se do 60 minut ještě vejde. Celkem jde o 7 407 slov. Z přepisu se nic nevyřazuje.

!!! note "Na přesné podobě zvuku záleží"
    Stejný model na stejné nahrávce, jen jinak dekódované z MP3, dal WER 16,6 % a 15,8 %. Všechna zveřejněná čísla proto pocházejí z jedné a téže sestavy zvuku, kterou vytvoří `build_audio.py`. Při porovnávání s našimi čísly používejte stejný skript.

### Porada

Scénář jsme napsali tak, aby obsahoval to, co dělá potíže na skutečných poradách:

- čísla, částky, data, čísla faktur a IČO,
- anglicismy a zkratky,
- hovorovou češtinu, nedokončené věty a opravy,
- německý přízvuk,
- skákání do řeči a krátké reakce („jo“, „přesně“).

Hlasy pocházejí ze tří zdrojů, každý namluvil dva mluvčí: Google Chirp 3 HD, ElevenLabs `eleven_v4` a ZONOS3-Mini. Chybovost tak lze sledovat i podle zdroje hlasu.

Postup:

1. **Kontrola zpětným přepisem.** Každou repliku jsme přepsali Whisperem. Repliky, které hlas zkomolil, jsme vygenerovali znovu s jiným seedem.
2. **Kontrola poslechem.** Všech 532 klipů poslechl člověk a porovnal je s textem. Kde hlas řekl něco jiného, upravili jsme referenci podle toho, co skutečně zaznělo. Takových replik bylo pět.
3. **Sestavení.** Skript `assemble.py` poskládá klipy na časovou osu:
    - každý mluvčí má jinou hlasitost,
    - 40 % přechodů mezi mluvčími se překrývá,
    - do delších replik vloží 90 krátkých reakcí ostatních.

    Všechna náhodná rozhodnutí jsou daná seedem, takže stejné vstupy dají bajt po bajtu stejný výsledek.
4. **Zhoršené varianty.** Skript `degrade.py` připraví pět variant na stejné časové ose, takže pro všechny platí jedna reference:

    | Varianta | Co simuluje |
    |---|---|
    | `room` | Místnost 7 × 5 × 3 m s dozvukem 0,5 s a jedním mikrofonem na stole |
    | `room_snr15` | Totéž plus kancelářský šum, odstup 15 dB |
    | `room_snr5` | Totéž plus kancelářský šum, odstup 5 dB |
    | `phone` | Telefon (G.711) |
    | `teams` | Videohovor (Opus, výpadky paketů, šum) |

Podrobný popis včetně licence je v [`bench/meeting/DATASET.md`](https://github.com/michaelkalus/InkScriptio/blob/dev/bench/meeting/DATASET.md). Sada slouží **jen k vyhodnocování**. Model, který se na ní učil nebo se podle ní vybíral, už na ní nelze férově porovnat.

### Sněmovna

- **Zvuk:** testovací část korpusu [ParCzech4Speech](https://huggingface.co/datasets/ufal/parczech4speech-unsegmented) (ÚFAL MFF UK, CC BY). Vybrali jsme jeden projev od každého z 30 poslanců, nejvýš jeho prvních 140 s. Výběr dělá skript `bench/parliament/select.py` se seedem a jeho výsledek je v repu (`selection.tsv`). Skript `build_audio.py` stáhne data v pevně dané verzi, ověří kontrolní součty a sestaví hodinovou nahrávku.
- **Reference:** oficiální stenozáznam. Není doslovný: chybí v něm zaváhání a opakování, za která pak všechny modely dostanou chybu.
- **Zkreslení:** korpus byl zarovnán a vyčištěn pomocí WhisperX. Pasáže, na kterých Whisper selhal, se do něj zčásti nedostaly, takže sada může Whisperu mírně nadržovat. Podrobnosti jsou v [`bench/parliament/README.md`](https://github.com/michaelkalus/InkScriptio/blob/dev/bench/parliament/README.md).

### Vyhodnocení

- **Dvě úrovně normalizace.**
    - `raw`: malá písmena, bez interpunkce.
    - `norm`: navíc převádí čísla napsaná slovy i číslicemi na jednotnou podobu, takže „dvanáct tisíc čtyři sta“, „12 400“ a „12400“ jsou totéž. Sjednocuje zápis jednotek (procent, Kč, ×) a vypouští citoslovce (ehm, hm). Hovorové tvary jako „bysme“ nebo „novej“ nemění.

    Normalizér `cs-norm-1` má vlastní tabulky a 67 testů. Každý výpis uvádí jeho verzi a hash, aby šlo poznat, že dvě čísla vznikla stejně.
- **Jedno zarovnání na celý přepis.** Každou chybu přiřadíme k replice, ke které patří. Díky tomu vidíme chybovost podle zdroje hlasu, mluvčího a druhu klipu: repliky zvlášť, krátké reakce zvlášť.
- **Interval spolehlivosti 95 %.** Počítá se metodou bootstrap přes kapitoly Krysaře, přes 12 bloků scénáře porady nebo přes 30 projevů ve Sněmovně. Rozdíl dvou modelů se počítá párově, na stejných vzorcích bloků. Rozdíl, jehož interval obsahuje nulu, nepovažujeme za prokázaný.
- **Kontrola správnosti.** Když se jako přepis vyhodnotí samotná reference, musí vyjít 0,0 %. To spolu s testy normalizéru ověřuje CI při každé změně.

### Jak jsme modely spouštěli

| Prostředí | Modely | Skript |
|---|---|---|
| MacBook Pro M2 Pro (MLX) | Whisper large-v3-turbo (`mlx-whisper`), Phonon 2.5 (MLX i CPU), Parakeet TDT 0.6B v3 (`parakeet-mlx`, úseky po 120 s) | `bench/meeting/scripts/run_mac.py` |
| Intel i7-10700 + RTX 3060 12 GB | Produkční funkce InkScriptia v kontejneru `celery-local`, se stejným dělením na úseky a diarizací jako při skutečném přepisu | `bench/scripts/run_server.py` |
| Stejné CPU bez GPU | Phonon 2.5 (`FERMION_DEVICE=cpu`) | `bench/scripts/run_phonon_cpu.sh` |

Whisper na Macu běží stejně jako v InkScriptiu: detektor Silero najde řeč, ta se rozdělí na okna nejvýš 30 s a každé okno se dekóduje samostatně (`mlx_whisper_vad.py`). Dekódování celého souboru jedním průchodem na Krysaři vynechalo 310 slov (WER 15,3 % místo 12,1 %) a s výchozím nastavením se na poradě zacyklilo.

## Výsledky: porada, Mac (MLX)

WER `norm` [95% interval]. Sloupec „repliky“ nezahrnuje krátké reakce: ty žádný model téměř nezapisuje a jejich WER je přes 90 %.

| Model | Čistá | Místnost | Šum 15 dB | Šum 5 dB | Telefon | Videohovor | Repliky (čistá) | Čas (čistá) |
|---|---|---|---|---|---|---|---|---|
| Whisper large-v3-turbo (MLX) | **7,2 %** [6,2–8,3] | **9,6 %** | **10,9 %** | **14,7 %** | **9,3 %** | **13,3 %** | 5,9 % | 2 min 33 s |
| Phonon 2.5 (CPU) | 11,1 % [9,7–12,5] | 12,6 % | 14,0 % | 17,6 % | 12,8 % | 15,5 % | 9,8 % | 44 s |
| Phonon 2.5 (MLX) | 11,4 % [9,9–13,0] | 12,7 % | 13,9 % | 17,2 % | 12,6 % | 15,3 % | 10,1 % | 2 min 37 s |
| Parakeet TDT 0.6B v3 (MLX) | 23,0 % [21,5–24,6] | 23,2 % | 28,3 % | 36,9 % | 22,7 % | 31,2 % | 21,8 % | 1 min 2 s |

Phonon je ve všech šesti verzích horší než Whisper o 2,0 až 3,9 bodu a rozdíl je prokázaný (párový interval nikde neobsahuje nulu). Na CPU je ale 3,5× rychlejší. Parakeet je horší o 13 až 22 bodů. Část jeho ztráty na Macu jde nejspíš na vrub dělení nahrávky na 2minutové úseky v `parakeet-mlx`.

Krysař na Macu, WER `norm` [95% interval]:

| Model | WER | CER | Vynechaná slova | Čas |
|---|---|---|---|---|
| Whisper large-v3-turbo (MLX) | **12,1 %** [10,4–13,7] | 2,9 % | 61 | 2 min 39 s |
| Phonon 2.5 (CPU) | 15,8 % [14,1–17,8] | 3,7 % | 86 | 43 s |
| Phonon 2.5 (MLX) | 15,9 % [14,3–17,9] | 3,7 % | 87 | 3 min |
| Parakeet TDT 0.6B v3 (MLX) | 21,3 % [19,5–23,8] | 5,8 % | 154 | 1 min 15 s |

## Jak měření zopakovat nebo změřit vlastní model

1. **Získejte repozitář a hodnoticí prostředí:**

    ```sh
    git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio
    python3 -m venv .venv-score && .venv-score/bin/pip install -r bench/requirements-score.txt
    python3 -I bench/scripts/normalize_cs.py --test bench/scripts/normalize_cs_tests.tsv
    ```

2. **Připravte zvuk.**
    - Krysař: `python3 -I bench/krysar/build_audio.py /tmp/krysar krysar60.wav`. Ověřte, že vypsaný SHA-256 vzorků odpovídá hodnotě v této dokumentaci.
    - Porada: stáhněte zvukové soubory z [Hugging Face](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench) a ověřte je podle kontrolních součtů v `DATASET.md`. Tam je také popsané, jak zvuk sestavit z klipů.

3. **Přepište nahrávky libovolným modelem** a výsledek uložte jako prostý text v UTF-8, jeden soubor na nahrávku. Na formátování, řádcích ani interpunkci nezáleží. U porady dodržte strukturu `hyp/<varianta>/<model>.txt`, kde varianta je `meeting_v2` (čistá), `meeting_v2.room`, `meeting_v2.room_snr15`, `meeting_v2.room_snr5`, `meeting_v2.phone` nebo `meeting_v2.teams`.

4. **Vyhodnoťte:**

    ```sh
    .venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref muj_model.txt
    .venv-score/bin/python -I bench/meeting/scripts/score_meeting.py \
        bench/meeting/reference/meeting_v2.segments.json hyp --baseline muj_model --json vysledky.json
    ```

5. **Porovnejte** svůj výsledek s tabulkami výše. Čísla jsou srovnatelná, jen když se shoduje hash normalizéru ve výpisu.

Své výsledky můžete poslat jako issue nebo pull request. Uveďte:

- model a jeho verzi,
- nastavení (jazyk, dekódování, délku úseků),
- hardware,
- čas běhu,
- výpis obou hodnoticích skriptů.

## Omezení

- Porada je syntetická. Hlasy jsou čistší a pravidelnější než skuteční lidé, takže absolutní WER na skutečné poradě bude vyšší. Sada slouží hlavně k **pořadí modelů** a k tomu, jak modely snášejí ozvěnu, šum a přenos.
- Krysař je čtená řeč jedné čtenářky. Nahrávka je veřejná, takže ji některé modely mohly vidět při trénování.
- Jeden z poskytovatelů hlasů (ElevenLabs) prodává i rozpoznávání řeči. Případné zvýhodnění jeho modelu ukáže sloupec podle zdroje hlasu.
- Měření je vždy jeden běh. U modelů, které běží deterministicky, dává opakovaný běh stejný přepis; ověřili jsme to u Phononu.

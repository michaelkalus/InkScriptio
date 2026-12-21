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
| Intel i7-10700 + RTX 3060 12 GB | Produkční funkce InkScriptia v kontejneru `celery-local` (Whisper large-v3-turbo, WhisperX large-v3, Parakeet TDT 0.6B v3, Parakeet Ultra, Canary 1B v2, Qwen3-ASR), se stejným dělením na úseky jako při skutečném přepisu; navíc BuzzASR přes faster-whisper | `bench/scripts/run_server.py` |
| Stejné CPU bez GPU | Phonon 2.5 (`FERMION_DEVICE=cpu`) | `bench/scripts/run_phonon_cpu.sh` |

Whisper na Macu běží stejně jako v InkScriptiu: detektor Silero najde řeč, ta se rozdělí na okna nejvýš 30 s a každé okno se dekóduje samostatně (`mlx_whisper_vad.py`). Dekódování celého souboru jedním průchodem na Krysaři vynechalo 310 slov (WER 15,3 % místo 12,1 %) a s výchozím nastavením se na poradě zacyklilo.

## Výsledky

Všechna čísla jsou WER `norm` a v hranatých závorkách je 95% interval spolehlivosti. Tučně je vyznačen nejlepší model v daném sloupci. Měřeno v prosinci 2026.

Hvězdička u prostředí znamená, že model InkScriptio nenabízí. Týká se to modelu **BuzzASR**, což je dotrénovaný Whisper large-v3 od třetí strany. Změřili jsme ho kvůli srovnání s výsledky, které jeho autoři uvádějí (viz [níže](#srovnani-s-oficialnimi-benchmarky)).

### Souhrn

| Model | Porada, čistá | Porada, šum 5 dB | Krysař | Sněmovna |
|---|---|---|---|---|
| Whisper large-v3-turbo (Mac, MLX) | **7,2 %** [6,2–8,3] | 14,7 % | 12,1 % [10,4–13,7] | 9,0 % [8,0–10,0] |
| BuzzASR Czech (GPU*) | 8,3 % [7,0–9,7] | 14,5 % | 13,6 % [12,2–15,6] | 9,0 % [7,9–10,2] |
| WhisperX large-v3 (InkScriptio, GPU) | 8,6 % [6,4–11,3] | **13,3 %** | 12,5 % [10,5–15,4] | 9,0 % [7,4–11,2] |
| Parakeet Ultra (InkScriptio, GPU) | 8,7 % [7,7–9,8] | 14,6 % | 13,1 % [11,8–14,6] | 12,7 % [8,3–18,7] |
| Whisper large-v3-turbo (InkScriptio, GPU) | 8,8 % [7,0–11,2] | 14,3 % | 12,0 % [10,4–13,7] | 8,8 % [7,7–10,0] |
| BuzzASR Czech, VAD (GPU*) | 8,9 % [7,3–10,3] | 17,1 % | 14,0 % [12,0–16,3] | 8,1 % [6,8–9,6] |
| Whisper large-v3, VAD (GPU) | 10,2 % [7,8–13,1] | 15,1 % | **11,3 %** [10,0–12,7] | 7,9 % [7,0–8,8] |
| Phonon 2.5 (CPU) | 11,1 % [9,7–12,5] | 17,6 % | 15,8 % [14,1–17,8] | 7,5 % [6,7–8,3] |
| Phonon 2.5 (Mac, MLX) | 11,4 % [9,9–13,0] | 17,2 % | 15,9 % [14,3–17,9] | **7,4 %** [6,7–8,1] |
| Canary 1B v2 po opravě (InkScriptio, GPU) | 12,5 % [10,7–14,2] | 18,2 % | 16,8 % [14,9–18,5] | 8,5 % [7,5–9,6] |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 14,8 % [13,0–16,7] | 28,4 % | 19,0 % [17,7–20,8] | 13,4 % [11,7–15,2] |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 23,0 % [21,5–24,6] | 36,9 % | 21,3 % [19,5–23,8] | 14,1 % [12,3–16,2] |
| Canary 1B v2 před opravou (InkScriptio, GPU) | 29,6 % [25,1–34,2] | 31,3 % | 19,2 % [17,1–21,8] | 10,1 % [8,3–12,3] |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 76,1 % [64,6–86,5] | 93,8 % | 60,1 % [58,3–61,8] | 66,5 % [61,1–72,2] |

- **Whisper (turbo i WhisperX)** je nejvyrovnanější volba na všech třech sadách. Rozdíly mezi turbo na GPU, turbo na Macu a WhisperX jsou většinou uvnitř intervalu spolehlivosti. Na čisté poradě vychází prokazatelně lépe turbo na Macu, o 1,6 bodu.
- **Phonon 2.5** je na Sněmovně nejlepší, o 1,4 bodu lepší než Whisper turbo [−2,2; −0,5]. Na poradě a v Krysaři je ale o 2–4 body horší. Na CPU MacBooku je 3,5× rychlejší než Whisper na jeho grafice, proto ho InkScriptio nabízí [na Macu](hardware.md#phonon-macos), kde běží na CPU. Je to i kandidát pro ostatní počítače bez grafické karty ([issue #7](https://github.com/michaelkalus/InkScriptio/issues/7)).
- **Parakeet Ultra** se na poradě a v Krysaři vyrovná Whisperu, ale na Sněmovně selhal na dvou projevech ze třiceti. Na jednom z nich uprostřed věty přešel do litevštiny a polštiny („tato uprava satyka vyukteriausia…“), na druhém zkomolil začátek projevu na hranici 10minutového úseku. Na ostatních 28 projevech je srovnatelný s Whisperem. Široký interval [8,3–18,7] je důsledek právě těchto dvou selhání.
- **Canary 1B v2** dřív vynechávala celé pasáže: na poradě 26 mezer o délce 8–31 s, dohromady 7 minut řeči. Příčinou bylo dekódování 10minutových úseků najednou. Oprava ([issue #9](https://github.com/michaelkalus/InkScriptio/issues/9)) dělí řeč detektorem Silero na okna nejvýš 20 s. WER na poradě klesla z 29,6 % na 12,5 % a na Sněmovně je Canary teď srovnatelná s Whisperem.
- **Parakeet TDT 0.6B v3** je o 4–14 bodů horší než Whisper. Na Macu (`parakeet-mlx`, úseky po 120 s) je horší ještě víc.
- **BuzzASR** (Whisper large-v3 dotrénovaný na FLEURS a Common Voice) se Whisperu turbo vyrovná na poradě a na Sněmovně, v Krysaři je horší. Na FLEURS jsme zopakovali WER, kterou uvádějí autoři, ale proti nedotrénovanému Whisperu zlepšení nevidíme (viz [níže](#srovnani-s-oficialnimi-benchmarky)).
- **Qwen3-ASR 1.7B** je pro češtinu nepoužitelný. Výstup je foneticky zkomolený („křesář“ místo „krysař“), model vynechává celé pasáže a vymýšlí si úvodní větu.

### Porada podle variant

Sloupec „repliky“ nezahrnuje krátké reakce: ty žádný model téměř nezapisuje a jejich WER je přes 90 %.

| Model | Čistá | Místnost | Šum 15 dB | Šum 5 dB | Telefon | Videohovor | Repliky (čistá) | CER (čistá) |
|---|---|---|---|---|---|---|---|---|
| Whisper large-v3-turbo (Mac, MLX) | **7,2 %** | 9,6 % | 10,9 % | 14,7 % | 9,3 % | 13,3 % | 5,9 % | 3,6 % |
| BuzzASR Czech (GPU*) | 8,3 % | 10,1 % | 12,0 % | 14,5 % | 9,6 % | 13,5 % | 7,0 % | 4,9 % |
| WhisperX large-v3 (InkScriptio, GPU) | 8,6 % | **9,5 %** | **10,3 %** | **13,3 %** | 8,8 % | **11,4 %** | 7,4 % | 5,4 % |
| Parakeet Ultra (InkScriptio, GPU) | 8,7 % | 10,4 % | 11,6 % | 14,6 % | 9,3 % | 12,9 % | 7,4 % | 4,9 % |
| Whisper large-v3-turbo (InkScriptio, GPU) | 8,8 % | 10,1 % | 11,3 % | 14,3 % | **8,5 %** | 11,9 % | 7,5 % | 5,4 % |
| BuzzASR Czech, VAD (GPU*) | 8,9 % | 11,2 % | 12,3 % | 17,1 % | 9,0 % | 13,3 % | 7,6 % | 5,6 % |
| Whisper large-v3, VAD (GPU) | 10,2 % | 10,3 % | 12,0 % | 15,1 % | 9,0 % | 13,6 % | 9,0 % | 7,0 % |
| Phonon 2.5 (CPU) | 11,1 % | 12,6 % | 14,0 % | 17,6 % | 12,8 % | 15,5 % | 9,8 % | 6,9 % |
| Phonon 2.5 (Mac, MLX) | 11,4 % | 12,7 % | 13,9 % | 17,2 % | 12,6 % | 15,3 % | 10,1 % | 7,1 % |
| Canary 1B v2 po opravě (InkScriptio, GPU) | 12,5 % | 13,0 % | 14,0 % | 18,2 % | 13,5 % | 14,9 % | 11,2 % | 9,0 % |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 14,8 % | 18,4 % | 21,2 % | 28,4 % | 16,3 % | 23,6 % | 13,6 % | 9,5 % |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 23,0 % | 23,2 % | 28,3 % | 36,9 % | 22,7 % | 31,2 % | 21,8 % | 15,8 % |
| Canary 1B v2 před opravou (InkScriptio, GPU) | 29,6 % | 24,0 % | 26,2 % | 31,3 % | 24,6 % | 28,9 % | 28,6 % | 26,3 % |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 76,1 % | 85,1 % | 87,3 % | 93,8 % | 77,6 % | 93,1 % | 75,7 % | 59,1 % |

Pořadí modelů je napříč variantami stabilní. Ozvěna a šum zhorší všechny modely zhruba stejně, jen Parakeet v3 ztrácí v šumu víc (z 14,8 % na 28,4 %).

### Krysař

| Model | WER | CER | Vynechaná slova |
|---|---|---|---|
| Whisper large-v3, VAD (GPU) | **11,3 %** [10,0–12,7] | 2,5 % | 58 |
| Whisper large-v3-turbo (InkScriptio, GPU) | 12,0 % [10,4–13,7] | 2,9 % | 76 |
| Whisper large-v3-turbo (Mac, MLX) | 12,1 % [10,4–13,7] | 2,9 % | 61 |
| WhisperX large-v3 (InkScriptio, GPU) | 12,5 % [10,5–15,4] | 3,5 % | 120 |
| Parakeet Ultra (InkScriptio, GPU) | 13,1 % [11,8–14,6] | 3,0 % | 63 |
| BuzzASR Czech (GPU*) | 13,6 % [12,2–15,6] | 3,9 % | 103 |
| BuzzASR Czech, VAD (GPU*) | 14,0 % [12,0–16,3] | 4,4 % | 139 |
| Phonon 2.5 (CPU) | 15,8 % [14,1–17,8] | 3,7 % | 86 |
| Phonon 2.5 (Mac, MLX) | 15,9 % [14,3–17,9] | 3,7 % | 87 |
| Canary 1B v2 po opravě (InkScriptio, GPU) | 16,8 % [14,9–18,5] | 4,4 % | 120 |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 19,0 % [17,7–20,8] | 5,0 % | 153 |
| Canary 1B v2 před opravou (InkScriptio, GPU) | 19,2 % [17,1–21,8] | 6,9 % | 271 |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 21,3 % [19,5–23,8] | 5,8 % | 154 |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 60,1 % [58,3–61,8] | 24,3 % | 612 |

### Sněmovna

| Model | WER | CER | Vynechaná slova |
|---|---|---|---|
| Phonon 2.5 (Mac, MLX) | **7,4 %** [6,7–8,1] | 2,4 % | 50 |
| Phonon 2.5 (CPU) | 7,5 % [6,7–8,3] | 2,5 % | 54 |
| Whisper large-v3, VAD (GPU) | 7,9 % [7,0–8,8] | 2,7 % | 50 |
| BuzzASR Czech, VAD (GPU*) | 8,1 % [6,8–9,6] | 3,0 % | 72 |
| Canary 1B v2 po opravě (InkScriptio, GPU) | 8,5 % [7,5–9,6] | 3,6 % | 117 |
| Whisper large-v3-turbo (InkScriptio, GPU) | 8,8 % [7,7–10,0] | 3,0 % | 31 |
| BuzzASR Czech (GPU*) | 9,0 % [7,9–10,2] | 3,5 % | 80 |
| Whisper large-v3-turbo (Mac, MLX) | 9,0 % [8,0–10,0] | 3,3 % | 30 |
| WhisperX large-v3 (InkScriptio, GPU) | 9,0 % [7,4–11,2] | 4,1 % | 133 |
| Canary 1B v2 před opravou (InkScriptio, GPU) | 10,1 % [8,3–12,3] | 5,1 % | 187 |
| Parakeet Ultra (InkScriptio, GPU) | 12,7 % [8,3–18,7] | 5,1 % | 101 |
| Parakeet TDT 0.6B v3 (InkScriptio, GPU) | 13,4 % [11,7–15,2] | 5,1 % | 130 |
| Parakeet TDT 0.6B v3 (Mac, MLX) | 14,1 % [12,3–16,2] | 5,2 % | 159 |
| Qwen3-ASR 1.7B (InkScriptio, GPU) | 66,5 % [61,1–72,2] | 39,1 % | 1375 |

Párové srovnání s Whisper turbo (GPU): prokazatelně lepší jsou Phonon (−1,4 a −1,5 bodu) a Whisper large-v3 s dávkovým dekódováním (−1,0 [−1,8; −0,1]), prokazatelně horší jsou Parakeet v3 (+4,5) a Qwen3-ASR. U Parakeet Ultra (+3,9 [−0,5; +9,8]) a Canary po opravě (−0,3 [−1,4; +0,8]) rozdíl prokázaný není.

### Rychlost

Hodinová nahrávka, bez diarizace:

| Model | Prostředí | Čas na 58 min porady |
|---|---|---|
| Whisper large-v3-turbo | RTX 3060 | 1 min 55 s |
| Canary 1B v2 po opravě | RTX 3060 | 1 min 57 s (špička 9,6 GiB VRAM) |
| Phonon 2.5 | MacBook M2 Pro, CPU | 44 s |
| Parakeet TDT 0.6B v3 | MacBook M2 Pro, MLX | 1 min 2 s |
| Whisper large-v3-turbo | MacBook M2 Pro, MLX | 2 min 33 s |
| Phonon 2.5 | MacBook M2 Pro, MLX | 2 min 37 s |

### Diarizace

Rozpoznání mluvčích (pyannote 3.1, model, který InkScriptio používá) jsme měřili na čisté poradě. Metrikou je DER, tedy podíl času přiřazeného špatnému mluvčímu, vynechané a falešně detekované řeči. Uvádíme ho bez tolerance a s tolerancí 0,25 s na hranicích promluv. Výchozí nastavení měří skript `bench/scripts/diar_bench.py`. Delší krok segmentace jsme nastavili přes `pipeline._segmentation.step`.

| Nastavení | Prostředí | Čas | DER | Nalezení mluvčí (skutečně 6) |
|---|---|---|---|---|
| Výchozí (krok segmentace 1 s) | RTX 3060 | 1 min 40 s | 10,1 % / 4,7 % | 7 |
| Výchozí (krok segmentace 1 s) | i7-10700, CPU | 34 min 52 s | 10,1 % / 4,7 % | 7 |
| **Krok segmentace 2,5 s** | i7-10700, CPU | **13 min 48 s** | **10,0 % / 4,8 %** | **6** |
| Krok segmentace 5 s | i7-10700, CPU | 6 min 54 s | 12,3 % / 7,3 % | 6 |

Delší krok segmentace zrychlí diarizaci na CPU 2,5× a přesnost nezhorší. Na variantě s ozvěnou a šumem 15 dB je DER 13,6 % / 7,6 %. Alternativa sherpa-onnx (TitaNet) byla horší (DER 14,1 % / 8,1 %, 9 mluvčích) a nebyla rychlejší.

## Srovnání s oficiálními benchmarky

Výrobci modelů obvykle uvádějí výsledky na sadách FLEURS a Common Voice. Ty se od našeho měření liší v několika věcech:

- **Krátké přečtené věty.** Nahrávky mají 3–30 s, jsou předem rozstříhané a čtené z textu. Model nemusí dlouhou nahrávku dělit na úseky, takže se vůbec neprojeví vynechané pasáže, chyby na hranicích úseků ani přeskakování do jiného jazyka. Přesně tyhle chyby jsme ale na dlouhých nahrávkách viděli (Canary před opravou, Parakeet Ultra).
- **Jednoduchá normalizace.** Malá písmena a odstranění interpunkce. Čísla se nesjednocují: FLEURS má číslovky vypsané slovy, modely píšou číslice, a každé takové slovo se počítá jako chyba.
- **Jedno číslo bez intervalu spolehlivosti.** Rozdíl o desetiny bodu pak nejde odlišit od náhody.
- **Stejný zdroj dat pro trénink i test.** Model dotrénovaný na trénovací části FLEURS a Common Voice se testuje na testovací části téhož korpusu, tedy na stejném typu nahrávek, mikrofonů i textů.
- **Nastavení dekódování se liší.** Greedy dekódování, beam search, penalizace opakování. Jak ukazuje tabulka níže, samotné nastavení změní WER o 3–5 bodů.

Na našich sadách proto vycházejí čísla jinak. Ty mají za cíl ukázat, jak model zvládne skutečnou hodinovou nahrávku.

### BuzzASR: dají se zopakovat výsledky autorů?

[BuzzASR Czech](https://huggingface.co/BuzzASR/czech) je Whisper large-v3 dotrénovaný na FLEURS a Common Voice 25 (licence MIT, revize `a008fcc7`). Na kartě modelu autoři uvádějí pro FLEURS CER 3,13 % a WER 12,07 %, proti 3,37 % CER pro nedotrénovaný Whisper large-v3.

Měřili jsme na celé testovací sadě FLEURS cs_cz (723 nahrávek, 147 minut) s jejich normalizací (malá písmena, odstranění znaků kromě písmen, číslic, apostrofu a spojovníku), WER a CER počítané přes celý korpus pomocí `jiwer`. Normalizace `cs-norm-1` dává výsledky lišící se nejvýš o 0,3 bodu.

| Model a dekódování | CER | WER |
|---|---|---|
| BuzzASR, údaj autorů | 3,13 % | 12,07 % |
| BuzzASR, beam 5 (faster-whisper) | 3,62 % | 12,21 % |
| Whisper large-v3, beam 5 | 4,09 % | **11,26 %** |
| Whisper large-v3-turbo, beam 5 | **3,31 %** | 11,52 % |
| BuzzASR, greedy s penalizací opakování 1,2 (skript autorů) | 5,00 % | 17,24 % |
| Whisper large-v3, greedy s penalizací opakování 1,2 | 4,03 % | 14,02 % |

- **WER autorů jsme zopakovali** (12,2 % proti 12,07 %), CER nám vyšla o půl bodu vyšší.
- **Proti nedotrénovanému Whisperu není BuzzASR jednoznačně lepší.** Má nižší CER, ale vyšší WER. Whisper large-v3-turbo je na FLEURS lepší v CER i ve WER. Už vlastní souhrnná tabulka autorů (FLEURS + Common Voice dohromady) ukazuje CER 3,41 % proti 3,07 % u nedotrénovaného Whisperu.
- **Dekódování ze skriptu autorů** (greedy, penalizace opakování 1,2) zhoršuje oba modely, BuzzASR víc. Pravděpodobně proto, že penalizace postihuje i části slov, které se v češtině opakují oprávněně.

Na našich dlouhých nahrávkách jsme BuzzASR spustili dvakrát. Poprvé postupným dekódováním bez detektoru řeči (faster-whisper, beam 5). Podruhé s dávkovým dekódováním po úsecích z detektoru řeči, stejně jako nedotrénovaný Whisper large-v3 pro srovnání:

| Model | Porada, čistá | Krysař | Sněmovna | Čas na 58 min porady (RTX 3060) |
|---|---|---|---|---|
| Whisper large-v3-turbo (InkScriptio) | 8,8 % | 12,0 % | 8,8 % | 1 min 55 s |
| BuzzASR, postupně | 8,3 % | 13,6 % | 9,0 % | 5 min 51 s |
| BuzzASR, VAD | 8,9 % | 14,0 % | 8,1 % | 1 min 46 s |
| Whisper large-v3, VAD | 10,2 % | 11,3 % | 7,9 % | 1 min 51 s |

Proti Whisper turbo není rozdíl prokazatelný ani na poradě (−0,5 [−1,8; +0,7]), ani na Sněmovně (+0,1 [−0,8; +1,1]). V Krysaři je BuzzASR o 1,6 bodu horší. Proti nedotrénovanému large-v3 se stejným dekódováním je na poradě o 1,3 bodu lepší (rozdíl neprokázaný, [−3,9; +1,0]), na Sněmovně srovnatelný a v Krysaři o 2,7 bodu horší. Postupné dekódování je navíc třikrát pomalejší než turbo.

Dotrénování na krátkých přečtených větách tedy na dlouhých nahrávkách nepřineslo měřitelné zlepšení. Do InkScriptia BuzzASR nepřidáváme. Výstupy jsou v `bench/results/2026-12/` (`buzz-seq-gpu`, `buzz-vad-gpu`, `large-v3-vad-gpu`) a skripty pro FLEURS v `bench/fleurs/`.

## Jak měření zopakovat nebo změřit vlastní model

1. **Získejte repozitář a hodnoticí prostředí:**

    ```sh
    git clone https://github.com/michaelkalus/InkScriptio.git && cd InkScriptio
    python3 -m venv .venv-score && .venv-score/bin/pip install -r bench/requirements-score.txt
    python3 -I bench/scripts/normalize_cs.py --test bench/scripts/normalize_cs_tests.tsv
    ```

2. **Připravte zvuk.**
    - Krysař: `python3 -I bench/krysar/build_audio.py /tmp/krysar krysar60.wav`. Ověřte, že vypsaný SHA-256 vzorků odpovídá hodnotě v této dokumentaci.
    - Sněmovna: `python3 -I bench/parliament/build_audio.py /tmp/parl bench/parliament/selection.tsv parliament_v1.wav`. Skript ověří kontrolní součty stažených dat a vypíše SHA-256 vzorků, správná hodnota je `2fa620068ab389ce1ec38496cb1e80e387ca0cad993deea599dc099370d7ba53`.
    - Porada: stáhněte zvukové soubory z [Hugging Face](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench) a ověřte je podle kontrolních součtů v `DATASET.md`. Tam je také popsané, jak zvuk sestavit z klipů.

3. **Přepište nahrávky libovolným modelem** a výsledek uložte jako prostý text v UTF-8, jeden soubor na nahrávku. Na formátování, řádcích ani interpunkci nezáleží. U porady dodržte strukturu `hyp/<varianta>/<model>.txt`, kde varianta je `meeting_v2` (čistá), `meeting_v2.room`, `meeting_v2.room_snr15`, `meeting_v2.room_snr5`, `meeting_v2.phone` nebo `meeting_v2.teams`.

4. **Vyhodnoťte:**

    ```sh
    .venv-score/bin/python -I bench/scripts/score_krysar.py bench/krysar/ref muj_model.txt
    .venv-score/bin/python -I bench/meeting/scripts/score_meeting.py \
        bench/meeting/reference/meeting_v2.segments.json hyp --baseline muj_model --json vysledky.json
    .venv-score/bin/python -I bench/parliament/score_parliament.py \
        bench/parliament/reference/parliament_v1.segments.json muj_model_snemovna.txt
    ```

5. **Porovnejte** svůj výsledek s tabulkami výše. Čísla jsou srovnatelná, jen když se shoduje hash normalizéru ve výpisu.

Své výsledky můžete poslat jako issue nebo pull request. Uveďte:

- model a jeho verzi,
- nastavení (jazyk, dekódování, délku úseků),
- hardware,
- čas běhu,
- výpis hodnoticích skriptů.

## Omezení

- Porada je syntetická. Hlasy jsou čistší a pravidelnější než skuteční lidé, takže absolutní WER na skutečné poradě bude vyšší. Sada slouží hlavně k **pořadí modelů** a k tomu, jak modely snášejí ozvěnu, šum a přenos.
- Krysař je čtená řeč jedné čtenářky. Nahrávka je veřejná, takže ji některé modely mohly vidět při trénování.
- Jeden z poskytovatelů hlasů (ElevenLabs) prodává i rozpoznávání řeči. Případné zvýhodnění jeho modelu ukáže sloupec podle zdroje hlasu.
- Měření je vždy jeden běh. U modelů, které běží deterministicky, dává opakovaný běh stejný přepis; ověřili jsme to u Phononu.

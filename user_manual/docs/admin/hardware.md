# Hardware a platformy

## Podporované platformy

| Platforma | Stav | Poznámky |
|---|---|---|
| Linux + GPU NVIDIA, Docker | **Podporováno** | Platforma, na které se InkScriptio vyvíjí a provozuje |
| Linux bez GPU, Docker | Experimentální | Modely Whisper na CPU s překryvným souborem pro CPU. Pro toto vydání neprošlo zkušebním spuštěním |
| macOS Apple Silicon (M1 a novější), Docker + nativní worker | Experimentální | Lokální přepis běží v nativním workeru na GPU Applu (MLX, Metal); modely Whisper a Parakeet, diarizace na MPS. Změřeno na M2 Pro, viz [macOS](#macos) |
| macOS Intel, Docker Desktop | Experimentální | Pouze CPU s překryvným souborem pro CPU. Pro toto vydání neprošlo zkušebním spuštěním |
| Windows 11 + GPU NVIDIA, Docker Desktop (WSL 2) | Otestováno | Otestováno na jednom počítači s RTX 5070 Ti, viz [Windows](#windows) |

„Experimentální“ znamená, že konfigurace je součástí projektu a měla by
fungovat, ale nebyla součástí testování vydání. Zprávy o zkušenostech uvítáme.

## Doporučený hardware

Jde o doporučení z provozu aplikace a z jednotlivých běhů v části
[Měření](#mereni), nikoli o záruku.

| Komponenta | Minimum | Doporučeno |
|---|---|---|
| GPU | NVIDIA s 8 GB VRAM (modely Whisper) | NVIDIA s 12 GB VRAM a více (všechny lokální modely, diarizace) |
| RAM | 16 GB | 32 GB |
| Disk | 25 GB pro image a výchozí modely | SSD s místem pro nahrávky; každý volitelný model přidá 2,5 až 6,4 GB |
| CPU | 4 jádra | 8 jader a více, zejména pokud Ollama spouští model s velkým kontextem na CPU |

Lokální přepis zpracovává **jednu úlohu najednou** (worker `celery-local` má
souběžnost 1), takže uživatelé sdílejí GPU přes frontu a nesoupeří o paměť.
Délku fronty ukazuje nástěnka. Kolik uživatelů jeden server obslouží, závisí
na délce nahrávek, zvoleném modelu a na tom, kolik úloh přijde současně;
výsledky zátěžových testů zatím zveřejněné nejsou, ale
[vlastní server si můžete změřit](#load-benchmark).

Pokud Ollama běží na stejné GPU, soupeří model pro přepis a LLM o VRAM. Na
kartě s 12 GB použijte pro Ollamu variantu modelu s malým kontextovým oknem
a nastavte `OLLAMA_NUM_PARALLEL=1`, nebo Ollamu provozujte na druhé GPU či na
jiném stroji.

## Měření

Jak měříme přesnost a jak měření zopakovat s libovolným modelem popisuje stránka [Měření přesnosti](benchmark.md).

Jednotlivé běhy na jednom stroji: **NVIDIA RTX 3060 12 GB**, délka chunku
10 minut, modely se pro každou úlohu načítají z disku (jako v běžném provozu).
Časy jsou skutečně uplynulá doba od nahrání po hotový přepis.

**60minutová nahrávka** (syntetická česká řeč, dva hlasy, 3 638 s):

| Model | Celkem, s diarizací | Jen rozpoznání řeči | Rychlost (celkem) | Špička paměti GPU |
|---|---|---|---|---|
| WhisperX `large-v3` | 5 min 53 s | asi 4 min 15 s včetně zarovnání slov | 10x rychleji než reálný čas | 11,4 GB |
| NVIDIA Parakeet TDT 0.6B v3 | 2 min 32 s | 20 s | 24x rychleji než reálný čas | 7,1 GB |
| NVIDIA Canary 1B v2 | 4 min 14 s | 1 min 50 s | 14x rychleji než reálný čas | 11,5 GB |

Diarizace mluvčích (pyannote) zabrala z každého celkového času asi 1 min 37 s;
běží nad celou nahrávkou a na modelu pro rozpoznání řeči nezávisí. Špička
paměti GPU je celá karta, jak ji hlásí `nvidia-smi`, včetně až asi 1 GB, který
na tom serveru používá jiný software.

**32minutová nahrávka** (skutečná česká schůzka, 4 mluvčí):

| Model | Jen rozpoznání řeči | Celkem, s diarizací | Špička paměti GPU |
|---|---|---|---|
| NVIDIA Parakeet TDT 0.6B v3 | asi 12 s | asi 95 s | asi 10 GB |
| NVIDIA Canary 1B v2 | asi 60 s | asi 160 s | 10,7 GB |

**60minutová audiokniha** (skutečná česká řeč, jeden čtenář, volně dostupná
nahrávka z LibriVox, 3 600 s):

| Model | Celkem, s diarizací | Rychlost (celkem) | Přepsaných znaků |
|---|---|---|---|
| WhisperX `large-v3` | 9 min 1 s | 6,7x rychleji než reálný čas | 45 114 |
| NVIDIA Parakeet TDT 0.6B v3 | 2 min 40 s | 22x rychleji než reálný čas | 44 657 |
| NVIDIA Canary 1B v2 | 4 min 42 s | 13x rychleji než reálný čas | 44 520 |
| Qwen3-ASR 1.7B | 13 min 12 s | 4,5x rychleji než reálný čas | 42 894 |
| Parakeet Ultra 0.6B (Moondream) | 2 min 44 s | 22x rychleji než reálný čas | 45 260 |
| Whisper `turbo` (faster-whisper, bez diarizace) | 2 min 9 s | 28x rychleji než reálný čas | 45 387 |

Parakeet Ultra a Whisper `turbo` byly změřeny později (prosinec 2026) stejnými
funkcemi, jaké používá worker; Parakeet v3 změřený znovu ve stejné relaci
trval 2 min 47 s, řádky jsou tedy srovnatelné. Samotné rozpoznání řeči trvalo
36 s s Parakeet Ultra, 42 s s Parakeet v3 a 2 min 9 s s `turbo`; zbytek úlohy
u modelů Parakeet je diarizace. Čisté modely Whisper diarizaci nedělají.
Špička paměti GPU byla asi 10,7 GB u obou modelů Parakeet (10minutové chunky)
a 3,1 GB u `turbo`.

Qwen3-ASR generuje text token po tokenu, takže je na dlouhých nahrávkách
několikrát pomalejší než ostatní modely; při zpracování 10minutových chunků
bylo obsazeno asi 10,7 GB paměti GPU. Na syntetické nahrávce, která opakuje
stejný krátký dialog, generoval opakované věty a vrátil asi dvojnásobek
očekávaného textu; na skutečné řeči se to nestalo.

### Přesnost na audioknize

!!! note "Jen čeština"
    Všechny údaje o přesnosti na této stránce (WER, CER) jsou změřené na
    **české** řeči, na české audioknize popsané výše. O angličtině ani jiných
    jazycích nic neříkají, pořadí modelů tam může být jiné.

Stejná 60minutová česká audiokniha porovnaná s původním českým textem knihy
(6 974 slov).
Chybovost slov (WER) a chybovost znaků (CER) po převodu na malá písmena
a odstranění interpunkce; hlášení čtenářky, která v knize nejsou, se
nezapočítávají. Nižší hodnota je lepší.

| Model | WER | CER | Slova chybějící v přepisu |
|---|---|---|---|
| WhisperX `large-v3`, detekce řeči Silero (výchozí) | 13,6 % | 3,6 % | 108 |
| Whisper `turbo` (faster-whisper, beam 5) | 13,0 % | 3,1 % | 68 |
| Parakeet Ultra 0.6B (Moondream) | 13,6 % | 3,2 % | 64 |
| NVIDIA Parakeet TDT 0.6B v3 | 17,4 % | 4,2 % | 97 |
| NVIDIA Canary 1B v2 | 18,7 % | 5,9 % | 129 |
| WhisperX `large-v3`, detekce řeči pyannote | 19,3 % | 10,1 % | 523 |
| Qwen3-ASR 1.7B | 61,0 % | 25,4 % | 502 |

WhisperX přepisuje jen ten zvuk, který jeho detektor řeči označí za řeč.
S výchozím detektorem WhisperX (pyannote) bylo 20 pasáží nahrávky, dlouhých
až 31 sekund a dohromady 438 slov, vyhodnoceno jako ticho a nepřepsáno. Se
Silero chyběly dvě krátké pasáže. InkScriptio proto používá Silero;
`WHISPERX_VAD_METHOD=pyannote` přepne zpět. Řádek s pyannote byl změřen před
přepnutím, kdy stejná úloha trvala 7 min 3 s a vrátila 42 259 znaků.

Čísla berte jako pořadí modelů na jedné nahrávce, ne jako přesnost, kterou
lze čekat na schůzce: jde o jednu čtenářku, čtenou řeč, starší češtinu
a německá vlastní jména, která každý model zapisuje foneticky a která zvyšují
chybovost slov všem modelům. Qwen3-ASR byl na češtině výrazně slabší než
ostatní modely. Parakeet Ultra snížil chyby proti Parakeet v3 asi o pětinu
(17,2 % na 13,6 % WER ve stejné relaci) a blíží se Whisper `turbo` za čtvrtinu
jeho času rozpoznání. Délka chunku nehrála roli: s 5minutovými chunky a plnou
pozorností měl Ultra také 13,6 %. Na skutečné řeči ze Sněmovny ale Ultra ve 2
projevech ze 30 přešel do jiného jazyka (litevština, polština) nebo zkomolil
začátek úseku, viz [Měření přesnosti](benchmark.md).

Časy výše nejsou výsledky přesnosti: první 60minutová nahrávka je syntetická
řeč, která je snazší než skutečná schůzka. Zatím neměřeno: menší modely
Whisper, přesnost na schůzkách s více mluvčími, chybovost diarizace,
souběžná zátěž a jiné GPU než RTX 3060 a [RTX 5070 Ti](#rtx-5070-ti).
Reprodukovatelná měření uvítáme; uveďte prosím model, typ výpočtu, hardware, délku nahrávky a nastavení.

<a id="mac-m2-pro"></a>
### MacBook Pro M2 Pro, 16 GB

Nativní worker (MLX a MPS), stejné dvě 60minutové nahrávky jako u RTX 3060
výše. Časy celé úlohy v aplikaci včetně načtení modelu a diarizace:

| Model | Syntetická nahrávka (3 638 s) | Audiokniha (3 600 s) | Rychlost (celkem) | Proti RTX 3060 |
|---|---|---|---|---|
| NVIDIA Parakeet TDT 0.6B v3 | 4 min 4 s | 3 min 58 s | 15x rychleji než reálný čas | 1,5x až 1,6x pomaleji |
| WhisperX `large-v3` (MLX `large-v3` + diarizace) | 12 min 13 s | 11 min 31 s | 5x rychleji než reálný čas | 1,3x až 2,1x pomaleji |
| NVIDIA Canary 1B v2 | nenabízí se | nenabízí se | | |

Přesnost na stejné české audioknize a stejným postupem jako výše:

| Model | WER | CER | Slova chybějící v přepisu | Přepsaných znaků |
|---|---|---|---|---|
| WhisperX `large-v3` (MLX, detekce řeči Silero) | 13,3 % | 3,0 % | 62 | 45 487 |
| NVIDIA Parakeet TDT 0.6B v3 (MLX) | 20,3 % | 5,3 % | 120 | 44 455 |

MLX Whisper přepisuje stejně jako WhisperX na Linuxu jen úseky, které detektor
Silero označí za řeč, v oknech nejvýš 30 s, každé okno samostatně. Dřívější
verze dekódovala celý soubor jedním průchodem: na audioknize vynechala
502 slov (WER 20,7 %) a trvala 30 min 31 s. Parakeet na Macu dělí nahrávku
na 2minutové úseky (parakeet-mlx), na Linuxu na 10minutové; to je
pravděpodobná příčina horší WER než na RTX 3060 (17,4 %).

Na 3minutovém úseku skutečné porady trvalo samotné rozpoznání řeči 4,7 s
s Parakeetem (MLX), 18 s s Whisperem `turbo` (MLX) a 39 s s `large-v3` (MLX);
faster-whisper `turbo` na CPU (`int8`), tedy cesta bez nativního workeru,
potřeboval 62 s. Diarizace pyannote trvala 15 s na MPS a 129 s na CPU.
Špička paměti procesu workeru byla 9,3 GB s WhisperX a až 12,8 GB, když
v jednom procesu běžel Parakeet a po něm WhisperX (MLX a pyannote ve sdílené
paměti), takže na Macu s 16 GB nespouštějte současně velký model v Ollamě.
Jednotlivé běhy. MLX Whisper dekóduje bez beam search.

Phonon 2.5 (CPU) zpracoval 58minutovou syntetickou poradu z
[Měření přesnosti](benchmark.md) za 4 min 4 s, tedy 14x rychleji než reálný
čas: 46 s trvalo rozpoznání řeči, zbytek diarizace. Proces Phononu potřeboval
1,4 GB paměti. WER přepisu byla 11,4 % ze souboru AAC (m4a) a 11,1 % z WAV.

<a id="rtx-5070-ti"></a>
### NVIDIA RTX 5070 Ti 16 GB na Windows 11

Windows 11 Pro, Docker Desktop s WSL 2, Ryzen 7 5700X, 32 GB RAM, verze 0.8.1,
prosinec 2026. Stejná 60minutová audiokniha jako výše a čistá 58minutová
syntetická porada z [Měření přesnosti](benchmark.md), chunky po 10 minutách.
Čas celé úlohy včetně načtení modelu a diarizace (Whisper `turbo` diarizaci
nedělá):

| Model | Audiokniha, modely ve složce Windows (výchozí) | Audiokniha, modely na disku WSL 2 | Porada, modely na disku WSL 2 | Audiokniha na RTX 3060 (Linux) | Špička paměti GPU |
|---|---|---|---|---|---|
| Parakeet Ultra 0.6B | 2 min 37 s | 1 min 32 s | 1 min 36 s | 2 min 44 s | 7,7 GiB |
| NVIDIA Parakeet TDT 0.6B v3 | 2 min 43 s | 1 min 36 s | 1 min 34 s | 2 min 40 s | 9,5 GiB |
| NVIDIA Canary 1B v2 | 5 min 35 s | 2 min 50 s | 2 min 53 s | 4 min 42 s | 10,7 GiB |
| Whisper `turbo` | 2 min 59 s | 2 min 53 s | 2 min 27 s | 2 min 9 s | 3,2 GiB |
| WhisperX `large-v3` | 6 min 18 s | 4 min 11 s | 3 min 58 s | 9 min 1 s | 12,3 GiB |
| Qwen3-ASR 1.7B | 22 min 39 s | 20 min 33 s | neměřeno | 13 min 12 s | 12,1 GiB |

Co z měření plyne:

- **U modelů NVIDIA trvá načtení ze složky Windows déle než samotné rozpoznání
  řeči.** Tyto modely načítá aplikace z disku pro každou úlohu. Z `DATA_DIR` na disku `C:`
  to trvalo 62 až 79 s u modelů Parakeet a asi 3 min u Canary, z disku WSL 2
  15 s a 25 s. Pro druhý sloupec jsme modely do kontejneru zkopírovali ručně,
  instalace na to nemá nastavení.
- **Kde karta může počítat bez přestávek, je rychlá.** Parakeet rozpoznal
  60 minut řeči asi za 9 s. Diarizace trvala asi 65 s, z toho 42 s výpočet na
  kartě a zbytek načtení a přiřazení mluvčích k textu; na RTX 3060 asi
  1 min 37 s.
- **Whisper `turbo` a Qwen3-ASR byly pomalejší než na RTX 3060**, i když je
  karta výkonnější. Průměrně byla vytížená jen asi na 25 % a u Qwen3-ASR běželo
  jedno jádro procesoru na 100 %. Jaký podíl na tom má WSL 2 a jaký procesor
  nebo knihovny, jsme nezjistili.
- **Režim napájení Windows téměř nerozhoduje:** mezi „Úsporným režimem“
  a „Vysokým výkonem“ se časy modelů `turbo`, Parakeet, Parakeet Ultra a Canary
  lišily o méně než 5 %. První sloupec je změřený v úsporném režimu, sloupce
  s WSL 2 s vysokým výkonem.

Počítače se liší i procesorem a operačním systémem, tabulku proto neberte jako
srovnání samotných karet. Časy z RTX 3060 jsou starší a Canary od té doby dělí
řeč jiným způsobem. Každá kombinace je změřená jednou. Špička paměti je za celou
kartu ve vyšším z běhů, včetně asi 0,6 GiB, které používají Windows.

Přesnost odpovídá ostatním strojům: na audioknize, vyhodnocené jako v
[Měření přesnosti](benchmark.md) (WER `norm`), měl `turbo` 12,0 %, WhisperX
12,4 %, Parakeet Ultra 13,0 %, Canary 16,8 %, Parakeet v3 18,4 až 19,0 %
a Qwen3-ASR 60,4 %. Na poradě běžel Qwen3-ASR s výchozí instalací 34 min 38 s
a vrátil jen asi polovinu textu (WER 73,8 %), na dlouhé české porady ho proto
nepoužívejte.

<a id="load-benchmark"></a>
## Měření zátěže na vlastním serveru

`scripts/benchmark_load.py` měří, jak se instalace chová, když ji používá víc
lidí najednou. Spustíte ho z libovolného počítače, který se k serveru dostane.
Výsledkem jsou tabulky; `--json SOUBOR` uloží i surová čísla, bez adresy
serveru a přihlašovacích údajů.

| Scénář | Co dělá | Co měří |
|---|---|---|
| `queue` | Nahraje přes API N nahrávek najednou | Čekání ve frontě, dobu zpracování, hodiny zvuku za hodinu, neúspěšné úlohy |
| `live` | Spustí N živých přepisů současně, v reálném čase | O kolik je text pozadu za řečí |
| `web` | Simuluje N lidí, kteří otevírají nástěnku, seznam a přepisy | Dobu odezvy (medián, p95, p99) a chyby |

```bash
export INK_API_KEYS=...        # klic s opravnenim upload; vice klicu oddelte carkou
python3 scripts/benchmark_load.py queue --url http://localhost:8000 \
    --audio meeting.m4a --jobs 5 --gpu local

# accounts.txt: na kazdem radku uzivatel:heslo, lokalni ucty
pip install websockets         # jen pro scenar live, ktery potrebuje i ffmpeg
python3 scripts/benchmark_load.py live --url http://localhost:8000 \
    --accounts accounts.txt --audio meeting.m4a --sessions 1 2 3 --model large-v3 --gpu local
python3 scripts/benchmark_load.py web --url http://localhost:8000 \
    --accounts accounts.txt --users 10 50 100
```

- **Použijte testovací účty a klidnou dobu.** Běhy vytvářejí skutečné přepisy
  a auditní záznamy a úlohy ostatních čekají ve stejné frontě. Jiný server než
  localhost je nutné potvrdit volbou `--allow-remote`. Testovací přepisy potom
  smažte; o smazání nahrávek po přepisu skript server požádá sám.
- Scénář `queue` používá výchozí model účtu, kterému klíč patří. Chcete-li do
  zátěže zahrnout i AI shrnutí, nastavte tomuto účtu
  [automatizaci](../user/automations.md), která shrne každý přepis.
- Limity aplikace platí i tady: 20 nahrání přes API za hodinu na uživatele,
  5 přihlášení za minutu z jedné adresy, jedna živá relace na účet a celkem
  `max_concurrent_live_sessions`.
- `--gpu` sleduje paměť první GPU přes `nvidia-smi`, na tomto počítači
  (`local`) nebo přes SSH (`--gpu muj-server`).
- Jestli se živý přepis a fronta vejdou na jednu GPU zároveň, zjistíte
  současným spuštěním `queue` a `live` ve dvou terminálech.

## Poznámky k modelům

- **faster-whisper / WhisperX**: váhy `large-v3` potřebují zhruba 5 GB VRAM ve
  `float16`, ale úloha WhisperX se zarovnáním slov a diarizací měla na kartě
  s 12 GB špičku 11,4 GB (viz výše). Menší modely potřebují méně a běží i na
  CPU (`int8`).
- **Parakeet TDT 0.6B v3**: nahrávky delší než 5 minut se zpracovávají
  s lokální pozorností (local attention), aby spotřeba paměti zůstala omezená.
  S 10minutovými chunky je špička asi 10 GB; na menších GPU délku chunku snižte.
- **Parakeet Ultra 0.6B**: dotrénovaný Parakeet TDT 0.6B v3 od Moondream
  (CC-BY-4.0), stejná velikost i paměť jako Parakeet v3, běží stejnou cestou
  přes NeMo. Moondream ho vydává jen ve formátu Hugging Face transformers,
  proto `scripts/download_parakeet_ultra_models.py` z něj a z checkpointu
  Parakeet v3 sestaví checkpoint NeMo
  (`PARAKEET_MODELS_DIR/parakeet-ultra/parakeet-ultra.nemo`, 2,5 GB); pak
  povolte `parakeet-ultra` v Enabled Models. Na workeru pro macOS se nenabízí.
  Vlastní runtime Moondream (Photon), díky kterému je menší Parakeet Redux
  rychlý na CPU, je proprietární a nepoužívá se. Jazyk nejde nastavit a na
  češtině model občas přejde do jiného jazyka (viz [Měření přesnosti](benchmark.md));
  je na uživatelích, zda ho pro důležité nahrávky použijí.
- **Canary 1B v2**: potřebuje jazyk zvolený při nahrání. Každý chunk se
  přepisuje po úsecích řeči dlouhých nejvýš 20 s (detektor Silero); na celých
  chuncích model vynechával pasáže porad. Špička asi 10 GB.
- **Qwen3-ASR 1.7B**: asi 6 GB pro samotný model, víc při zpracování dlouhého
  chunku (viz výše). Model vrací text bez časových značek; časy segmentů se
  odhadují z délky vět a jsou přibližné. Na dlouhých nahrávkách je pomalý.
- **Diarizace (pyannote)**: běží nad celou nahrávkou navíc k přepisu a znatelně
  prodlužuje dobu zpracování.
- **Živý přepis** je dostupný lokálně s modely `large-v3`, `turbo`
  a `whisperx-large-v3`, nebo v cloudu s Deepgram Nova-3.

## Windows

Instalace: [Windows](installation.md#windows). Otestováno v prosinci 2026 na
jednom počítači: Windows 11 Pro, Ryzen 7 5700X, 32 GB RAM, RTX 5070 Ti 16 GB,
Docker Desktop 4.103 s WSL 2, kód i data na disku `C:`.

- Fungovalo: sestavení image, přihlášení, nahrání, přepis na GPU se zarovnáním
  slov a diarizací, úpravy, export, administrace, živý přepis s mluvčími, záloha
  a obnova databáze, automatický start po restartu, NVIDIA Parakeet, shrnutí
  přes Ollamu z profilu `ollama` (`qwen3:8b`, celý na GPU).
- WhisperX `large-v3` s diarizací: 39sekundová nahrávka asi za 31 s,
  20minutová za 2 min 20 s (syntetická česká řeč, vždy jeden běh).
- Rychlost šesti modelů na hodinových nahrávkách: [měření](#rtx-5070-ti).
- Neotestováno: Windows 10, Ollama nainstalovaná přímo
  ve Windows, profil Tailscale, počítače bez GPU NVIDIA.

## Provoz bez GPU NVIDIA

`docker-compose.yml` rezervuje GPU NVIDIA pro kontejnery `web`
a `celery-local`, takže se na serveru bez ní nespustí. Použijte překryvný
soubor pro CPU (vyžaduje Docker Compose v2.24 nebo novější):

```bash
docker compose -f docker-compose.yml -f docker-compose.cpu.yml up -d --build
```

```ini
WHISPER_DEVICE=cpu
WHISPER_COMPUTE=int8
WHISPER_DEFAULT_MODEL=small
```

Počítejte s tím, že přepis malými a středními modely Whisper potrvá zhruba
stejně dlouho jako nahrávka, nebo déle. Modely NVIDIA NeMo (Parakeet, Canary)
a Qwen3-ASR nejsou na CPU prakticky použitelné. Image je velký, protože vždy
obsahuje knihovny CUDA.

### macOS

Docker Desktop (i colima) spouští kontejnery v linuxovém virtuálním stroji,
který nemá přístup ke GPU Applu. Na Macu s Apple Silicon proto běží web,
Postgres, Redis a ostatní workery v Dockeru, ale **worker pro lokální přepis
běží nativně v macOS** a využívá GPU přes Apple MLX (Metal) a PyTorch MPS.
Bez nativního workeru by přepis běžel na CPU zhruba 3x až 13x pomaleji
(viz [měření](#mac-m2-pro)).

| Model | Na macOS | Backend |
|---|---|---|
| Whisper `tiny` až `large-v3`, `turbo` | Ano | mlx-whisper (GPU) |
| WhisperX `large-v3` | Ano | mlx-whisper `large-v3` + diarizace pyannote (GPU); bez zarovnání slov |
| NVIDIA Parakeet TDT 0.6B v3 | Ano | parakeet-mlx (GPU) |
| Phonon 2.5 | Ano, [volitelně](#phonon-macos) | fermion-research (CPU) |
| NVIDIA Canary 1B v2, Qwen3-ASR 1.7B | Ne | Nenabízí se, nemají port pro MLX |
| Diarizace (pyannote) | Ano | PyTorch MPS (GPU) |
| Živý přepis | Ano, pomalejší | faster-whisper na CPU v kontejneru `web` |

**1. Docker** s překryvným souborem pro macOS (odebere rezervace GPU NVIDIA,
vypne kontejner `celery-local`, zpřístupní Postgres a Redis na `127.0.0.1`
a omezí nabídku modelů na ty, které na Macu fungují):

```bash
docker compose -f docker-compose.yml -f docker-compose.macos.yml up -d --build
```

Místo `-f` můžete do `.env` přidat
`COMPOSE_FILE=docker-compose.yml:docker-compose.macos.yml`.

**2. Nativní worker** (Python 3.11 a ffmpeg z Homebrew). Virtuální prostředí
nezakládejte ve složce synchronizované přes iCloud (např. Plocha nebo
Dokumenty), iCloud z ní odsouvá soubory a import pak visí:

```bash
brew install python@3.11 ffmpeg
python3.11 -m venv .venv-macos
.venv-macos/bin/pip install -r requirements-macos.txt
scripts/macos-worker.sh
```

Skript čte `.env` stejně jako kontejnery (hesla, `WHISPERX_HF_TOKEN`) a přepíše
jen to, co se na hostiteli liší: připojení k Postgres a Redis přes `127.0.0.1`,
`MEDIA_ROOT` a adresáře modelů pod `DATA_DIR`, `WHISPER_DEVICE=mps`. Modely
MLX se stáhnou při prvním použití do `DATA_DIR/models/mlx` (Whisper `turbo`
1,6 GB, `large-v3` 3,1 GB, Parakeet 2,5 GB); `WHISPER_LOCAL_FILES_ONLY` z `.env`
platí jen pro kontejnery, stahování modelů MLX zakáže `MLX_LOCAL_FILES_ONLY=True`.

Worker zpracovává jednu úlohu najednou v jednom vlákně (`--pool=threads`),
protože Metal nepřežije `fork()`. Vlákno nejde násilně ukončit: zrušený přepis
se zastaví až na konci rozpoznávání řeči, před diarizací (Phonon i během rozpoznávání). Opakování jedné
neúspěšné části (chunku) není na Macu dostupné, přepište soubor znovu.

<a id="phonon-macos"></a>
**3. Phonon 2.5 (volitelně).** Rychlý model, silný na formální řeč a slabší na
poradách (viz [Modely](../user/models.md)). Nainstalujete ho takto:

```bash
scripts/setup_phonon.sh
```

Skript založí druhé virtuální prostředí `.venv-phonon` (1 GB) a stáhne model do
`DATA_DIR/models/phonon` (0,3 GB). Potom restartujte worker; máte-li v Enabled
Models nastavený seznam, zaškrtněte v něm `phonon-2.5`. Dokud model není
nainstalovaný, aplikace ho nenabízí a přepis ho nikdy sám nestahuje.

- **Proč druhé prostředí:** Phonon potřebuje `transformers` 5, a tím
  `huggingface-hub` 1.3 nebo novější, kdežto pyannote.audio 3.4 ve workeru
  potřebuje `huggingface-hub` 0.x. Worker proto spouští Phonon jako samostatný
  proces. Ten po skončení vrátí všechnu paměť a při zrušení přepisu během
  rozpoznávání řeči se do několika sekund zastaví.
- **`FERMION_DEVICE`** v `.env` vybírá výpočet: `cpu` (výchozí) nebo `mlx`
  (pak spusťte instalační skript znovu). Nechte `cpu`: na M2 Pro s 16 GB trvalo
  deset minut zvuku na CPU 9 s a zabralo 1,3 GB paměti, na MLX 15 s a 10,6 GB.
  Paměť MLX roste s délkou nahrávky a hodinová nahrávka zaplnila paměť a potom
  swapem i disk. Na CPU stačilo na dvouhodinovou nahrávku 1,6 GB.
- **`PHONON_VENV`** umístí prostředí jinam. Nastavte ho v `.env`, aby ho viděl
  skript i worker, a zvolte místo mimo repozitář, jinak skončí v Docker image.
- **Licence:** Phonon 2.5, Fermion Research, CC-BY-4.0, vychází z NVIDIA
  Parakeet TDT 0.6B v3. Knihovna `fermion-research` má licenci Apache-2.0.

Ollamu nainstalujte jako nativní aplikaci pro macOS, která GPU Applu využívá,
a `OLLAMA_BASE_URL` nasměrujte na `http://host.docker.internal:11434/v1`. Na
Macu s 16 GB sdílí model pro přepis, LLM i systém jednu paměť; pro Ollamu
volte malý model (do 8B) a malé kontextové okno.

**Řešení potíží:**

- Pokud na Macu běží Redis nebo Postgres (např. z Homebrew) na portu 6379
  nebo 5432, Docker port nepublikuje a worker by se připojil k cizímu serveru;
  úlohy by zůstaly ve stavu „čeká“. Skript to pozná a nespustí se. Nastavte
  v `.env` volný port, např. `REDIS_HOST_PORT=6380` nebo
  `POSTGRES_HOST_PORT=55432`, a Docker znovu spusťte.
- S colimou místo Docker Desktopu může stahování image viset na
  `load metadata`, pokud `~/.docker/config.json` obsahuje
  `"credsStore": "desktop"` a Docker Desktop neběží. Klíč odstraňte, nebo
  spusťte Docker Desktop.

Na Macu s procesorem Intel MLX nefunguje; použijte překryvný soubor pro CPU
popsaný výše.

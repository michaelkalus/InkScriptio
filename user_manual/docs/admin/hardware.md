# Hardware a platformy

## Podporované platformy

| Platforma | Stav | Poznámky |
|---|---|---|
| Linux + GPU NVIDIA, Docker | **Podporováno** | Platforma, na které se InkScriptio vyvíjí a provozuje |
| Linux bez GPU, Docker | Experimentální | Modely Whisper na CPU s překryvným souborem pro CPU. Pro toto vydání neprošlo zkušebním spuštěním |
| macOS (Apple Silicon nebo Intel), Docker Desktop | Experimentální | Pouze CPU. Backend pro Metal ani MLX neexistuje, takže se GPU Macu nevyužije. Pro toto vydání neprošlo zkušebním spuštěním |
| Windows | Netestováno | WSL 2 s GPU NVIDIA může fungovat stejně jako Linux; nikdo to neověřil |

„Experimentální“ znamená, že konfigurace je součástí projektu a měla by
fungovat, ale nebyla součástí testování vydání. Zprávy o zkušenostech uvítáme.

## Doporučený hardware

Formální sada benchmarků zatím neexistuje, takže jde o doporučení z provozu
aplikace, nikoli o záruku.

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
zátěžové testy zatím neproběhly.

Pokud Ollama běží na stejné GPU, soupeří model pro přepis a LLM o VRAM. Na
kartě s 12 GB použijte pro Ollamu variantu modelu s malým kontextovým oknem
a nastavte `OLLAMA_NUM_PARALLEL=1`, nebo Ollamu provozujte na druhé GPU či na
jiném stroji.

## Měření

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
| WhisperX `large-v3` | 7 min 3 s | 8,5x rychleji než reálný čas | 42 259 |
| NVIDIA Parakeet TDT 0.6B v3 | 2 min 40 s | 22x rychleji než reálný čas | 44 657 |
| NVIDIA Canary 1B v2 | 4 min 42 s | 13x rychleji než reálný čas | 44 520 |
| Qwen3-ASR 1.7B | 13 min 12 s | 4,5x rychleji než reálný čas | 42 894 |

Qwen3-ASR generuje text token po tokenu, takže je na dlouhých nahrávkách
několikrát pomalejší než ostatní modely; při zpracování 10minutových chunků
bylo obsazeno asi 10,7 GB paměti GPU. Na syntetické nahrávce, která opakuje
stejný krátký dialog, generoval opakované věty a vrátil asi dvojnásobek
očekávaného textu; na skutečné řeči se to nestalo.

### Přesnost na audioknize

Stejná 60minutová audiokniha porovnaná s původním textem knihy (6 974 slov).
Chybovost slov (WER) a chybovost znaků (CER) po převodu na malá písmena
a odstranění interpunkce; hlášení čtenářky, která v knize nejsou, se
nezapočítávají. Nižší hodnota je lepší.

| Model | WER | CER | Slova chybějící v přepisu |
|---|---|---|---|
| WhisperX `large-v3`, detekce řeči Silero (výchozí) | 13,3 % | 3,6 % | 105 |
| NVIDIA Parakeet TDT 0.6B v3 | 17,4 % | 4,2 % | 97 |
| NVIDIA Canary 1B v2 | 18,7 % | 5,9 % | 129 |
| WhisperX `large-v3`, detekce řeči pyannote | 19,3 % | 10,1 % | 523 |
| Qwen3-ASR 1.7B | 61,0 % | 25,4 % | 502 |

WhisperX přepisuje jen ten zvuk, který jeho detektor řeči označí za řeč.
S výchozím detektorem WhisperX (pyannote) bylo 20 pasáží nahrávky, dlouhých
až 31 sekund a dohromady 438 slov, vyhodnoceno jako ticho a nepřepsáno. Se
Silero chyběly dvě krátké pasáže. InkScriptio proto používá Silero;
`WHISPERX_VAD_METHOD=pyannote` přepne zpět. Řádek se Silero byl změřen se
stejným modelem a dělením na chunky mimo frontu úloh, jeho čas proto není
v tabulce výše.

Čísla berte jako pořadí modelů na jedné nahrávce, ne jako přesnost, kterou
lze čekat na schůzce: jde o jednu čtenářku, čtenou řeč, starší češtinu
a německá vlastní jména, která každý model zapisuje foneticky a která zvyšují
chybovost slov všem modelům. Qwen3-ASR byl na češtině výrazně slabší než
ostatní modely.

Časy výše nejsou výsledky přesnosti: první 60minutová nahrávka je syntetická
řeč, která je snazší než skutečná schůzka. Zatím neměřeno: menší modely
Whisper, přesnost na schůzkách s více mluvčími, chybovost diarizace,
souběžná zátěž a jakákoli jiná GPU. Reprodukovatelná měření uvítáme; uveďte
prosím model, typ výpočtu, hardware, délku nahrávky a nastavení.

## Poznámky k modelům

- **faster-whisper / WhisperX**: váhy `large-v3` potřebují zhruba 5 GB VRAM ve
  `float16`, ale úloha WhisperX se zarovnáním slov a diarizací měla na kartě
  s 12 GB špičku 11,4 GB (viz výše). Menší modely potřebují méně a běží i na
  CPU (`int8`).
- **Parakeet TDT 0.6B v3**: nahrávky delší než 5 minut se zpracovávají
  s lokální pozorností (local attention), aby spotřeba paměti zůstala omezená.
  S 10minutovými chunky je špička asi 10 GB; na menších GPU délku chunku snižte.
- **Canary 1B v2**: potřebuje jazyk zvolený při nahrání. Špička asi 10,7 GB
  s 10minutovými chunky.
- **Qwen3-ASR 1.7B**: asi 6 GB pro samotný model, víc při zpracování dlouhého
  chunku (viz výše). Model vrací text bez časových značek; časy segmentů se
  odhadují z délky vět a jsou přibližné. Na dlouhých nahrávkách je pomalý.
- **Diarizace (pyannote)**: běží nad celou nahrávkou navíc k přepisu a znatelně
  prodlužuje dobu zpracování.
- **Živý přepis** je dostupný lokálně s modely `large-v3`, `turbo`
  a `whisperx-large-v3`, nebo v cloudu s Deepgram Nova-3.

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

Na Macu běží aplikace v linuxovém virtuálním stroji Docker Desktopu, který
nemá přístup ke GPU Applu. Použijte výše uvedený překryvný soubor pro CPU
a přidělte Docker Desktopu dostatek paměti (8 GB nebo více). Ollamu
nainstalujte jako nativní aplikaci pro macOS, která GPU Applu využívá,
a `OLLAMA_BASE_URL` nasměrujte na `http://host.docker.internal:11434/v1`.

Nativní worker pro macOS s akcelerací na GPU není k dispozici.

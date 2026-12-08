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

Jednotlivé běhy na jednom stroji: **NVIDIA RTX 3060 12 GB**, 32minutová česká
nahrávka se 4 mluvčími, délka chunku 10 minut.

| Model | Přepis | Včetně diarizace | Špička VRAM |
|---|---|---|---|
| NVIDIA Parakeet TDT 0.6B v3 | asi 12 s | asi 95 s | asi 10 GB |
| NVIDIA Canary 1B v2 | asi 60 s | asi 160 s | 10,7 GB |

Zatím neměřeno: modely Whisper a WhisperX, Qwen3-ASR, chybovost slov (WER)
proti referenčním přepisům, chybovost diarizace, souběžná zátěž a jakákoli jiná
GPU. Reprodukovatelná měření uvítáme; uveďte prosím model, typ výpočtu,
hardware, délku nahrávky a nastavení.

## Poznámky k modelům

- **faster-whisper / WhisperX**: `large-v3` potřebuje zhruba 5 GB VRAM ve
  `float16`; menší modely potřebují méně a běží i na CPU (`int8`).
- **Parakeet TDT 0.6B v3**: nahrávky delší než 5 minut se zpracovávají
  s lokální pozorností (local attention), aby spotřeba paměti zůstala omezená.
  S 10minutovými chunky je špička asi 10 GB; na menších GPU délku chunku snižte.
- **Canary 1B v2**: potřebuje jazyk zvolený při nahrání. Špička asi 10,7 GB
  s 10minutovými chunky.
- **Qwen3-ASR 1.7B**: asi 6 GB. Model vrací text bez časových značek; časy
  segmentů se odhadují z délky vět a jsou přibližné.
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

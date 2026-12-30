<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/logo-dark.png">
    <img src=".github/assets/logo-light.png" alt="InkScriptio" width="300">
  </picture>
</h1>

<p align="center"><a href="README.md">English</a> · <strong>Čeština</strong></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue" alt="Licence: MIT"></a>
  <a href="#stav-projektu"><img src="https://img.shields.io/badge/stav-ve%C5%99ejn%C3%A1%20beta-orange" alt="Stav: veřejná beta"></a>
  <a href="https://github.com/michaelkalus/InkScriptio/actions/workflows/ci.yml"><img src="https://github.com/michaelkalus/InkScriptio/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="#hardware-a-platformy"><img src="https://img.shields.io/badge/platforma-Linux%20%2B%20NVIDIA%20GPU-76b900" alt="Platforma: Linux + NVIDIA GPU"></a>
  <a href="user_manual/docs/admin/hardware.md#macos"><img src="https://img.shields.io/badge/macOS%20%28Apple%20Silicon%29-experiment%C3%A1ln%C3%AD-dfb317?logo=apple" alt="macOS (Apple Silicon): experimentální"></a>
  <a href="user_manual/docs/admin/installation.md#windows"><img src="https://img.shields.io/badge/Windows%2011%20%28WSL%202%29-otestov%C3%A1no-0078d4" alt="Windows 11 (WSL 2): otestováno"></a>
  <img src="https://img.shields.io/badge/nasazen%C3%AD-Docker%20Compose-2496ed" alt="Nasazení: Docker Compose">
  <img src="https://img.shields.io/badge/python-3.11-3776ab" alt="Python 3.11">
  <img src="https://img.shields.io/badge/django-5.2-0c4b33" alt="Django 5.2">
</p>

<p align="center"><strong>Vaše nahrávky. Vaše infrastruktura. Vaše AI.</strong></p>

<p align="center">
Přepis a shrnutí nahrávek pomocí AI na vlastním serveru, pro jednotlivce i týmy.<br>
Lokální rozpoznávání řeči, rozlišení mluvčích, živé nahrávání, shrnutí přes Ollamu a volitelní cloudoví poskytovatelé.
</p>

<p align="center">
  <a href="user_manual/docs/admin/installation.md">Instalace</a> ·
  <a href="user_manual/docs/admin/configuration.md">Konfigurace</a> ·
  <a href="user_manual/docs/admin/hardware.md">Hardware</a> ·
  <a href="user_manual/docs/admin/privacy-and-data-flow.md">Soukromí</a> ·
  <a href="user_manual/docs/admin/operations.md">Provoz</a> ·
  <a href="ROADMAP.md">Roadmapa</a> ·
  <a href="SECURITY.md">Bezpečnost</a>
</p>

---

InkScriptio je webová aplikace, kterou provozujete na vlastním serveru. Lidé
v prohlížeči nahrají nebo natočí zvuk či video; server je přepíše lokálními
modely pro rozpoznávání řeči, rozliší mluvčí a výsledek umí shrnout lokálním
jazykovým modelem. Jeden server s GPU obslouží celý tým a nikdo si nemusí nic
instalovat na svůj počítač.

![Detail přepisu s přehrávačem a průběhem zvuku](user_manual/docs/assets/screenshots/transcription-detail.png)

<details>
<summary>Další snímky obrazovky</summary>

| Přehled | Nahrání souboru |
|---|---|
| ![Přehled](user_manual/docs/assets/screenshots/dashboard.png) | ![Nahrání souboru](user_manual/docs/assets/screenshots/upload.png) |

| Přepis s mluvčími | AI shrnutí |
|---|---|
| ![Segmenty](user_manual/docs/assets/screenshots/transcription-segments.png) | ![Shrnutí](user_manual/docs/assets/screenshots/transcription-summary.png) |

Snímky ukazují české rozhraní; k dispozici je i anglické.

</details>

## Proč InkScriptio?

- **Běží na vaší infrastruktuře.** Nahrávky, přepisy i shrnutí jsou uložené na
  vašem serveru. Lokální modely je zpracují, aniž by obsah odcházel třetí
  straně.
- **Žádné povinné předplatné.** Aplikace i lokální modely, které používá, jsou
  k provozu zdarma. Cloudoví poskytovatelé jsou volitelný doplněk, který musí
  nastavit administrátor.
- **Není vázané na jeden model.** Vyberte si z několika lokálních modelů pro
  rozpoznávání řeči (rodina Whisper, NVIDIA Parakeet a Canary, Qwen3-ASR) podle
  jazyka, přesnosti a hardwaru.
- **Stavěné pro týmy.** Od začátku víceuživatelské: soubory a přepisy patří
  konkrétnímu uživateli, jednotné přihlášení přes libovolného poskytovatele
  OpenID Connect (Entra ID, Google Workspace, Keycloak, AD FS…), sdílené
  fronty zpracování, pravidla uchovávání dat, auditní log a administrace.
- **Česky a anglicky.** Rozhraní i celý postup přepisu podporují češtinu
  a angličtinu.

Provoz softwaru na vlastním serveru sám o sobě nezaručuje soulad s GDPR ani
s jiným předpisem a žádný software není dokonale bezpečný. Co InkScriptio dělá
a co ne, popisuje stránka
[Soukromí a tok dat](user_manual/docs/admin/privacy-and-data-flow.md).

## Funkce

| Oblast | Co je součástí |
|---|---|
| Vstup | Nahrání souboru (zvuk i video, až 10 souborů najednou), stažení z URL (včetně odkazů pro sdílení ze SharePointu / OneDrivu), nahrávání v prohlížeči, HTTP API s uživatelskými API klíči pro skripty a nahrávací zařízení |
| Lokální rozpoznávání řeči | faster-whisper, WhisperX, NVIDIA Parakeet TDT 0.6B v3, NVIDIA Canary 1B v2, Qwen3-ASR 1.7B |
| Rozlišení mluvčích | pyannote.audio, mluvčí lze v přepisu přejmenovat |
| Živý přepis | Mikrofon (a zvuk sdílené karty nebo obrazovky, pokud to prohlížeč umí) přenášený přes WebSocket s průběžným náhledem; mluvčí se přiřadí po skončení nahrávání |
| Editor přepisu | Úprava segmentů synchronizovaná s přehrávačem, označení mluvčích, příznaky, štítky, hledání a filtry |
| AI shrnutí | Lokální jazykový model přes Ollamu, nebo Anthropic Claude, pokud ho administrátor povolí; opakovaně použitelné šablony shrnutí |
| Automatizace | [Vlastní pravidla každého uživatele](user_manual/docs/user/automations.md): po dokončení přepisu (volitelně jen s danými štítky nebo z daného zdroje) vytvořit shrnutí podle zvolené šablony a případně ho poslat e-mailem vlastníkovi; vypnuto, dokud je nepovolí administrátor |
| Export | TXT, PDF a DOCX z rozhraní; SRT a VTT přes API pro zařízení |
| Uživatelé a přístup | Lokální účty, [jednotné přihlášení](user_manual/docs/admin/sso.md) přes libovolného poskytovatele OpenID Connect (Microsoft Entra ID, Google Workspace, Keycloak, AD FS, Authentik, Okta…) s omezením na skupiny a e-mailové domény, uživatelské API klíče, oddělení dat jednotlivých uživatelů |
| Administrace | Správa povolených modelů, zabezpečený režim (cloudové zpracování vypnuto), pravidla uchovávání dat, auditní log, přehled využití, diagnostika systému, sledování front |
| Nasazení | Docker Compose s PostgreSQL, Redisem, Celery workery a ASGI serverem; volitelné profily Nginx, Ollama a [Tailscale](user_manual/docs/admin/tailscale.md) (soukromý vzdálený přístup) |

Volitelní cloudoví poskytovatelé převodu řeči na text: OpenAI Whisper API,
Google Cloud Speech-to-Text (Chirp 3), ElevenLabs Scribe v2 a Deepgram Nova-3.

### Podporované modely

| Model | Typ | Jazyky | Časové značky | Živě | Poznámky |
|---|---|---|---|---|---|
| faster-whisper (`tiny` … `large-v3`, `turbo`) | Lokální | 100 | Po segmentech | `large-v3`, `turbo` | Běží na CPU nebo GPU NVIDIA |
| WhisperX (`whisperx-large-v3`) | Lokální | 100 (časové značky slov pro 40) | Po slovech (zarovnané) | Ano | Doporučená výchozí volba s rozlišením mluvčích |
| NVIDIA Parakeet TDT 0.6B v3 | Lokální | 25 evropských jazyků | Po slovech | Ne | Nejrychlejší změřený model; automatická detekce jazyka |
| NVIDIA Canary 1B v2 | Lokální | 25 evropských jazyků | Po slovech | Ne | Používá jazyk zvolený při nahrání |
| Phonon 2.5 | Lokální, jen macOS | 25 evropských jazyků | Po slovech | Ne | Volitelný; na Macu nejrychlejší, silný na formální řeč; automatická detekce jazyka |
| Qwen3-ASR 1.7B | Lokální | 30 jazyků a čínské dialekty | Odhad podle délky vět | Ne | Model vrací jen text |
| OpenAI Whisper API | Cloud | Vícejazyčný | Po segmentech | Ne | Volitelné |
| Google Cloud STT (Chirp 3) | Cloud | Vícejazyčný | Po slovech | Ne | Volitelné; vyžaduje GCS bucket |
| ElevenLabs Scribe v2 | Cloud | Vícejazyčný | Po slovech | Ne | Volitelné; vestavěné rozlišení mluvčích |
| Deepgram Nova-3 | Cloud | Vícejazyčný | Po slovech | Ano | Volitelné; vestavěné rozlišení mluvčích |

### Jazyky

Administrátor volí, které jazyky přepisu se uživatelům nabídnou
(**Site Settings → Transcription Languages**; ve výchozím stavu čeština
a angličtina, k dispozici je 100 jazyků). Modely se liší v tom, co podporují,
a kombinaci, která nefunguje, aplikace odmítne s vysvětlením:

| Model | Jazyky | Zdroj |
|---|---|---|
| faster-whisper, WhisperX | 100, včetně češtiny, slovenštiny, angličtiny, němčiny, japonštiny a arabštiny | [seznam jazyků](https://github.com/openai/whisper/blob/main/whisper/tokenizer.py) |
| NVIDIA Parakeet TDT 0.6B v3, Canary 1B v2 | 25 evropských: bg, cs, da, de, el, en, es, et, fi, fr, hr, hu, it, lt, lv, mt, nl, pl, pt, ro, ru, sk, sl, sv, uk | [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), [Canary](https://huggingface.co/nvidia/canary-1b-v2) |
| Qwen3-ASR 1.7B | 30: ar, cs, da, de, el, en, es, fa, fi, fr, hi, hu, id, it, ja, ko, mk, ms, nl, pl, pt, ro, ru, sv, th, tl, tr, vi, yue, zh | [karta modelu](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) |
| Cloudoví poskytovatelé | Určuje poskytovatel | [Google](https://docs.cloud.google.com/speech-to-text/v2/docs/speech-to-text-supported-languages), [OpenAI](https://developers.openai.com/api/docs/guides/speech-to-text), [ElevenLabs](https://elevenlabs.io/docs/overview/capabilities/speech-to-text), [Deepgram](https://developers.deepgram.com/docs/models-languages-overview) |

Úplnou tabulku, jeden řádek na jazyk, najdete na stránce
[Jazyky přepisu](user_manual/docs/admin/languages.md). Samotné rozhraní je
dostupné v češtině a angličtině.

## Rychlý start

Požadavky: linuxový server s Dockerem a Docker Compose v2, GPU NVIDIA
s [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
a přístup k internetu pro první stažení modelů. Podrobnosti, provoz bez GPU
a macOS na Apple Silicon popisuje stránka
[Hardware a platformy](user_manual/docs/admin/hardware.md). Na Windows 11
postupujte podle části [Windows](user_manual/docs/admin/installation.md#windows),
některé příkazy se liší.

```bash
git clone https://github.com/michaelkalus/InkScriptio.git inkscriptio
cd inkscriptio
cp .env.example .env
```

Upravte `.env` a nastavte alespoň:

```ini
SECRET_KEY=<vystup prikazu nize>
DB_PASSWORD=<silne heslo>
POSTGRES_PASSWORD=<stejne heslo>
DJANGO_SUPERUSER_PASSWORD=<heslo administratora>
ALLOWED_HOSTS=localhost,<nazev nebo IP vaseho serveru>
WHISPER_DEVICE=cuda
WHISPER_COMPUTE=float16
```

```bash
# Vygenerovani tajneho klice
docker run --rm python:3.11-slim python -c "import secrets; print(secrets.token_urlsafe(50))"

# Sestaveni a spusteni (APP_VERSION se zobrazuje v paticce stranky)
APP_VERSION=$(git describe --tags --always) docker compose up -d --build
docker compose logs -f web
```

První spuštění provede migrace databáze, stáhne výchozí model pro rozpoznávání
řeči a vytvoří účet administrátora. Aplikace se odmítne spustit se zástupnou
hodnotou `SECRET_KEY` a účet administrátora nevytvoří, dokud je
`DJANGO_SUPERUSER_PASSWORD` stále `change-me`.

Otevřete **http://localhost:8000**, přihlaste se jako administrátor a projděte
**Admin → Site Settings** (výchozí model, povolené modely, uchovávání dat,
zabezpečený režim).

Pokračujte [instalačním návodem](user_manual/docs/admin/installation.md), který
popisuje rozlišení mluvčích, shrnutí přes Ollamu, HTTPS za reverzní proxy
a další modely.

## Hardware a platformy

| Platforma | Stav |
|---|---|
| Linux + GPU NVIDIA (Docker) | Podporováno. Vyvíjeno a provozováno na RTX 3060 12 GB |
| Linux, pouze CPU (Docker) | Funguje s modely Whisper a s override souborem pro CPU; pomalé, pro toto vydání neověřeno testem |
| macOS / Apple Silicon | Experimentální. Webová aplikace v Dockeru a nativní worker, který spouští Whisper a Parakeet na GPU Applu (MLX), Phonon 2.5 na CPU a rozlišení mluvčích na MPS; Canary a Qwen3-ASR nejsou k dispozici. Změřeno na M2 Pro 16 GB, viz [macOS](user_manual/docs/admin/hardware.md#macos) |
| Windows 11 + GPU NVIDIA (Docker Desktop, WSL 2) | Otestováno na jednom počítači s RTX 5070 Ti 16 GB, viz [Windows](user_manual/docs/admin/installation.md#windows) |

Orientační měření na RTX 3060 12 GB s 32minutovou českou nahrávkou:
Parakeet TDT 0.6B ji přepsal přibližně za 12 s (asi 95 s včetně rozlišení
4 mluvčích); Canary 1B v2 přibližně za 60 s (asi 160 s včetně rozlišení
mluvčích, špička 10,7 GB VRAM). Jde o jednotlivé běhy na jednom stroji, ne
o sadu benchmarků. Podrobnosti a doporučení k VRAM najdete na stránce
[Hardware a platformy](user_manual/docs/admin/hardware.md).

## Měření přesnosti

Přesnost přepisu češtiny měříme na třech hodinových sadách:

- audioknize *Krysař*,
- syntetické poradě šesti mluvčích s pěti zhoršenými variantami (místnost, šum, telefon, videohovor),
- 30 skutečných projevech z Poslanecké sněmovny (ParCzech4Speech).

Při měření v prosinci 2026 vyšly nejvyrovnaněji Whisper large-v3-turbo a WhisperX (WER kolem 9 % na poradě i ve Sněmovně, 12 % v Krysaři). Na projevech ze Sněmovny byl nejlepší Phonon 2.5. Qwen3-ASR je pro češtinu nepoužitelný.

Každý výsledek má 95% interval spolehlivosti. Skripty, reference a přepisy jsou ve složce [`bench/`](bench/) a jejich jediným zdrojem je tento repozitář. Hugging Face uchovává jen zvuk porady, který je pro git příliš velký: [huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench).

Změřit se dá libovolný model, protože skriptům stačí přepis v podobě prostého textu. Postup, výsledky a návod najdete na stránce [Měření přesnosti](user_manual/docs/admin/benchmark.md).

## Architektura

```
Prohlížeč ──HTTPS / WebSocket──▶ web (Django + Daphne, ASGI)
                                   │
                   ┌───────────────┼──────────────────────┐
                   ▼               ▼                      ▼
             PostgreSQL          Redis              svazek s médii
                                   │
          ┌────────────────────────┼─────────────────────────┐
          ▼                        ▼                         ▼
    celery-local             celery-summary             celery-cloud
    lokální ASR + mluvčí     shrnutí přes Ollamu        volitelná cloudová API
    (GPU, jedna úloha)       (jedna úloha)              (jen pokud jsou povolena)
```

- **Lokální cesta (výchozí):** zvuk zůstává na serveru. `celery-local` spouští
  na GPU model pro rozpoznávání řeči a rozlišení mluvčích (pyannote);
  `celery-summary` posílá text přepisu na váš server s Ollamou.
- **Cloudová cesta (volitelná):** pokud administrátor nastavil API klíč
  poskytovatele a uživatel zvolí cloudový model, `celery-cloud` pošle tomuto
  poskytovateli zvuk (u shrnutí přes Claude text přepisu). Zabezpečený režim
  tuto cestu na serveru vypíná.

Více informací: [Soukromí a tok dat](user_manual/docs/admin/privacy-and-data-flow.md).

## Dokumentace

| Příručka | Obsah |
|---|---|
| [Instalace](user_manual/docs/admin/installation.md) | Postup krok za krokem, povinná nastavení, první přihlášení, stažení modelů |
| [Konfigurace](user_manual/docs/admin/configuration.md) | Rozlišení mluvčích, Ollama, SSO, reverzní proxy a HTTPS, cloudoví poskytovatelé, datové adresáře |
| [Jednotné přihlášení](user_manual/docs/admin/sso.md) | Nastavení OpenID Connect pro Entra ID, Google Workspace, Keycloak a AD FS, kontroly relací, audit, řešení potíží |
| [Vzdálený přístup přes Tailscale](user_manual/docs/admin/tailscale.md) | Volitelný soukromý přístup přes HTTPS z vlastních zařízení bez veřejné IP adresy |
| [Jazyky přepisu](user_manual/docs/admin/languages.md) | Který model podporuje který jazyk, jak jazyky povolit |
| [Hardware a platformy](user_manual/docs/admin/hardware.md) | Doporučení ke GPU a VRAM, provoz jen na CPU a na macOS, měření |
| [Soukromí a tok dat](user_manual/docs/admin/privacy-and-data-flow.md) | Co a kdy opouští server, zabezpečený režim, uchovávání dat, síťové požadavky |
| [Provoz](user_manual/docs/admin/operations.md) | Zálohování a obnova, aktualizace, monitoring, řešení potíží |
| [Uživatelská příručka](user_manual/docs/user/index.md) | Příručka pro uživatele v češtině a angličtině (`*.en.md`), dostupná i přímo v aplikaci na `/manual/` |
| [API](user_manual/docs/user/api.md) | Nahrávání záznamů a stahování přepisů ze skriptů a nahrávacích zařízení |
| [Překlady](TRANSLATING.md) | Jak přidat nebo vylepšit překlad (anglicky) |

## Stav projektu

InkScriptio používá jeho autor v produkčním provozu a komunitě se otevírá jako
**veřejná beta**. Počítejte s nedodělky; známá omezení a plánovanou práci uvádí
[roadmapa](ROADMAP.md) (anglicky). Podpora je poskytována podle možností
prostřednictvím GitHub issues.

## Jak přispět

Hlášení chyb, překlady i pull requesty jsou vítány. Přečtěte si prosím nejdřív
[CONTRIBUTING.md](CONTRIBUTING.md) (anglicky). Bezpečnostní problémy hlaste
neveřejně podle [SECURITY.md](SECURITY.md), ne ve veřejných issues.

## Licence

InkScriptio je vydáno pod [licencí MIT](LICENSE).

Modely pro rozpoznávání řeči a jazykové modely, které InkScriptio stahuje za
běhu, mají vlastní licence a podmínky (například modely pyannote vyžadují
přijetí podmínek na Hugging Face a modely NVIDIA jsou vydané pod CC-BY-4.0).
Viz [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Poděkování

InkScriptio staví na práci mnoha open-source projektů, mimo jiné
[faster-whisper](https://github.com/SYSTRAN/faster-whisper),
[WhisperX](https://github.com/m-bain/whisperX),
[pyannote.audio](https://github.com/pyannote/pyannote-audio),
[NVIDIA NeMo](https://github.com/NVIDIA/NeMo), Qwen3-ASR,
[Silero VAD](https://github.com/snakers4/silero-vad),
[Ollama](https://ollama.com),
[Django](https://www.djangoproject.com), [Celery](https://docs.celeryq.dev),
[Django Channels](https://channels.readthedocs.io),
[Django Unfold](https://unfoldadmin.com), [HTMX](https://htmx.org),
[Alpine.js](https://alpinejs.dev), [Tailwind CSS](https://tailwindcss.com) a
[wavesurfer.js](https://wavesurfer.xyz).

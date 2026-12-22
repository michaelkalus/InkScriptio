# Historie verzí

## Připravuje se

### Přidáno

- **API: volba metody přepisu při nahrání** — `POST /api/v1/recordings` přijímá v `meta` nepovinná pole `model` a `strategy` (jen `local` nebo `cloud`); nastavení organizace má vždy přednost a nepovolená volba vrátí `400 transcription method not allowed`. Odpověď `201` nově uvádí použitý `model` a `strategy`. Viz [Metoda přepisu](api.md#metoda-prepisu)
- **API verze 1 (`/api/v1/`)** — kromě nahrávání umí API vypsat vaše přepisy, hledat v nich na serveru a číst jejich obsah po stránkách, třeba pro AI asistenta (například Claude přes MCP). Klíče mají oprávnění `read` a `upload`, administrátor API zapíná hlavním vypínačem a zabezpečený režim pro shrnutí čtení blokuje. Čtení funguje, jen pokud jste se do webu přihlásili v posledních 30 dnech. Popis API je také strojově čitelný (`/api/v1/openapi.json`). Viz [API přístup](api.md)

- **Rozšíření pro Claude Desktop** — soubor `inkscriptio.mcpb` (dostanete ho od administrátora) připojí Claude Desktop k InkScriptio jedním dvojklikem. Asistent v něm vypisuje, hledá a čte přepisy a navíc umí nahrát zvukový nebo video soubor ze složek, které povolíte (výchozí Stažené soubory a Plocha), počkat na přepis a pracovat s ním ve stejné konverzaci. Nahrává jen do vašeho účtu a dodržuje povolené metody přepisu. Viz [Claude Desktop](mcp.md#claude-desktop)

- **Phonon 2.5 na Macu** — nový lokální model pro servery na Macu s Apple Silicon, pokud ho administrátor nainstaluje. Je tam nejrychlejší a na formální řeči nejpřesnější; na porady je pořád lepší Whisper. Viz [Modely](models.md#phonon-25)

- **AI asistenti přes MCP** — InkScriptio má koncový bod `/mcp`, přes který AI asistent (například Claude Code nebo lokální model v opencode) vypisuje vaše přepisy, hledá v nich a čte je po stránkách. Jen čtení, stejná viditelnost jako čtecí API, vypínač `mcp_enabled` v nastavení webu. Viz [AI asistenti (MCP)](mcp.md)

### Změněno

- **Nahrávání přes API dodržuje povolené metody přepisu.** Výchozí metodu, kterou nelze použít (organizace ji nepovoluje, jde o cloud v zabezpečeném režimu nebo model není nainstalovaný), nahradí povolený lokální model, který daný jazyk umí. Dřív se nepovolený výchozí model použil tak, jak byl uložen; jen nenainstalovaný lokální model skončil úlohou, která selhala. Když žádný povolený lokální model daný jazyk neumí, nahrání skončí `400 no transcription method available`. Požadavek bez `model` a `strategy`, jehož výchozí metodu nelze použít a jehož výchozí model jazyk neumí, nyní projde s jiným povoleným lokálním modelem, který jazyk umí (dřív `400`); když takový není, chyba je nově `no transcription method available` místo hlášky o jazyku. Pole `model` a `strategy` v `meta` se dřív ignorovala, nyní se čtou. Firmware zařízení nemusí nic měnit, ledaže výchozí metodu účtu už nelze použít
- **Cloudový přepis čekající ve frontě se před spuštěním znovu ověří.** Když mezitím administrátor zapnul zabezpečený režim nebo cloudový model vypnul, přepis skončí chybou a zvuk k poskytovateli neodejde
- **Nahrávka ze živého přepisu bez živého textu** se přepíše jen povolenou metodou. Jinak nahrávku z relace spuštěné lokálně přepíše vždy povolený lokální model; nahrávku z relace spuštěné v cloudu přepíše vaše výchozí metoda, pokud je povolená a jazyk umí, jinak povolený lokální model. Když prohlížeč po ztracené odpovědi nahrávku odešle znovu, dostane stejnou odpověď jako poprvé a nic se neuloží dvakrát; když úlohu nelze zařadit do fronty, nahrání skončí chybou, nic se neuloží a lze ho zopakovat
- **Ověření před spuštěním platí i pro přepis bez vyplněného vlastníka:** rozhoduje vlastník nahraného souboru; přepis bez jakéhokoli vlastníka nebo profilu do cloudu nejde
- **I lokální přepis čekající ve frontě se před spuštěním znovu ověří:** když mezitím administrátor model vypnul, přepis skončí chybou *This model is no longer enabled.* a model se nespustí
- **Živý přepis dodržuje povolené metody přepisu i během nahrávání.** Při spuštění se ověří zvolený model (a u modelu WhisperX i model, který se pro živý přepis skutečně načte). Když během nahrávání přestane nastavení organizace metodu povolovat (zabezpečený režim u cloudu, vypnutý model nebo vypnutý živý přepis), živý přepis se okamžitě ukončí, nahrávání pokračuje a po dokončení se celá nahrávka přepíše povolenou metodou. Viz [Živé nahrávání](record.md)
- **Nahrávku ze živého přepisu lze nahrát, i když organizace metodu mezitím zakázala.** Dřív nahrání skončilo chybou (například po zapnutí zabezpečeného režimu u cloudového živého přepisu) a nahrávka se nedala uložit. Nyní se živý text zahodí a celá nahrávka se přepíše povolenou metodou. U cloudové relace, jejíž model administrátor vypnul (bez zabezpečeného režimu), to může být vaše výchozí cloudová metoda. Když jste na stránce nahrávání zvolili lokální přepis a živý přepis se nespustil, nahrávka se přepíše lokálně
- **Dvě souběžná nahrání nahrávky téže živé relace** už nespustí dva přepisy: druhé dostane odpověď, že se nahrávka ještě zpracovává, dokud první nahrání úlohu nezařadí; nepovedené nahrání vrátí jen své vlastní změny (i nově založené štítky) a relaci uvolní pro opakování
- **Nekompatibilní změna:** staré cesty `/api/device/*` byly odstraněny. `ping` nahrazuje `GET /api/v1/me`, stav úlohy `GET /api/v1/jobs/<id>` (vidí jen úlohy téhož klíče), dočasné poznámky se nahrávají přes `POST /api/v1/recordings` s `meta.ephemeral: true`. Stávající klíče fungují dál s oprávněním `upload`. Viz [Přechod z Device API](api.md#prechod-z-device-api)

### Opraveno

- **Model Canary 1B v2 vynechával části porad.** Při rychlém střídání mluvčích model občas předčasně ukončil výstup a celé pasáže chyběly (na testovací poradě asi 7 z 58 minut), i když se přepis tvářil jako dokončený. Canary teď přepisuje krátké úseky řeči (nejvýš 20 s). Chybovost na testovací poradě klesla z 29,6 % na 12,5 % a přepis je asi dvakrát rychlejší. (issue #9)
- Nahrání přes API, které server odmítne, už po sobě nenechá uložený soubor

## 0.6.0 — prosinec 2026

### Přidáno

- **Volitelné jazyky přepisu** — administrátor v nastavení webu určí, které jazyky se uživatelům nabízejí (na výběr je 100 jazyků včetně mimoevropských; výchozí je čeština a angličtina). Seznam platí pro nahrání souboru, stránku Soubory, živé nahrávání i API. Viz [Nahrání souboru](upload.md)
- **Kontrola jazyka podle modelu** — model, který zvolený jazyk neumí (například japonština s modelem Parakeet), přepis odmítne se srozumitelnou hláškou místo nekvalitního výsledku. Přehled jazyků podle modelů je na stránce [Modely](models.md)
- Formulář předvybere jazyk rozhraní, pokud je mezi povolenými jazyky přepisu
- **Označení textu vytvořeného AI** — exporty shrnutí (TXT, PDF, DOCX) a text zkopírovaný do schránky nově obsahují větu „Shrnutí vytvořila AI"; stejná informace je zapsána i do vlastností souboru (metadata PDF a DOCX), aby byla čitelná strojově. Text i zapnutí nastavuje administrátor, volitelně lze označovat i přepisy. Podrobnosti na stránce [Export](export.md#oznaceni-textu-vytvoreneho-ai)

### Změněno

- WhisperX přepíše i jazyky, pro které nemá model pro zarovnání slov — časové značky jsou pak po větách místo po slovech
- **WhisperX už nevynechává části nahrávky** — model používá spolehlivější rozpoznání řeči a ticha. Dříve mohl některé pasáže vyhodnotit jako ticho a nepřepsat je (v hodinové zkušební nahrávce chybělo asi 6 % textu)
- AI shrnutí se píše v jazyce přepisu u všech jazyků, nejen u češtiny a angličtiny
- **E-mail o dokončení přepisu** místo doby zpracování uvádí, kdy bude nahrávka a přepis automaticky smazán (podle nastavené doby uchování), případně že byla nahrávka smazána hned po přepisu

### Opraveno

- Stránka živého nahrávání nabízela jazyky rozhraní místo jazyků přepisu
- U dlouhých nahrávek přepsaných modely WhisperX a Qwen3-ASR mohla na hranici desetiminutových úseků vypadnout věta
- Model **Qwen3-ASR** u delších nahrávek přepsal jen zhruba první minutu z každého desetiminutového úseku; nyní přepisuje celou nahrávku
- Nahrávky, jejichž délka byla přesným násobkem délky úseku (například přesně 60 minut), selhaly u modelů Parakeet a Canary

## 0.5.0 — prosinec 2026

První verze připravená ke zveřejnění jako open source (licence MIT).

### Přidáno

- **Nový lokální model NVIDIA Canary 1B v2** — 25 evropských jazyků včetně češtiny, přesné časové značky slov. Na rozdíl od Parakeetu se řídí jazykem zvoleným při nahrání (nedetekuje ho sám). Administrátor ho zpřístupní po stažení modelu, viz [Modely](models.md#nvidia-canary-1b-v2)
- **Přepis s časy a řečníky přes API** — stavové endpointy `GET /api/device/recordings/{job_id}` a `/api/device/notes/{job_id}` přijímají volitelný parametr `format`: `segments` (pole segmentů s časy a řečníky), `txt` (shodné s TXT exportem z webu), `srt` a `vtt` (titulky). Bez parametru se odpověď nemění. Podrobnosti na stránce [API přístup](api.md#obsah-prepisu)
- **Přehlednější automatické mazání (retence)** — v Nastavení je vidět aktuálně platná doba uchování i maximum; detail přepisu a stránka Soubory ukazují datum plánovaného smazání (žlutě, zbývá-li méně než 7 dní); u smazané nahrávky je uvedeno, zda ji smazala retence, uživatel, nebo volba „smazat po přepisu“. Podrobnosti v [Nastavení](settings.md#automaticke-mazani-retence)
- **Ochrana dat v auditu** — u AI shrnutí je uvedeno datum smazání; obsah shrnutí a živých přepisů se už neukládá do auditních záznamů (a byl z nich odstraněn); auditní záznamy se mažou po době nastavené administrátorem a ze statistik se odstraňují názvy souborů. Přehled na stránce [Bezpečnost a soukromí dat](privacy.md#jak-dlouho-inkscriptio-data-uchovava)
- **Zachycení zvuku schůzky při živém nahrávání** — nový přepínač „Zachytit i zvuk schůzky / systému" na stránce [Živé nahrávání](record.md). Kromě mikrofonu lze nyní zaznamenat i hlas ostatních účastníků online schůzky nebo zvuk přehrávaného videa; zvuk sdílené obrazovky/záložky se automaticky smíchá s mikrofonem (v nahrávce i v živém přepisu). Dostupnost a postup se liší podle operačního systému a prohlížeče — viz [Zachycení zvuku schůzky](record.md#zachyceni-zvuku-schuzky)

### Opraveno

- Model **NVIDIA Parakeet TDT 0.6B** je nyní skutečně použitelný — dosud byl v nabídce, ale každý přepis selhal kvůli chybějícím knihovnám v instalaci. Administrátor ho zpřístupní po stažení modelu (viz [Modely](models.md#nvidia-parakeet-tdt-06b))
- Dobu uchování dat nelze nastavit delší, než povolil administrátor (dříve se vyšší hodnota uložila a potichu ořízla až při mazání)
- Automatické mazání přepisů nyní funguje i u přepisů, jejichž nahrávka už byla smazána
- Živé nahrávání i Beta živý přepis dříve zaznamenávaly pouze mikrofon uživatele — po zapnutí nového přepínače zachytí i zvuk schůzky (webové schůzky na macOS i Windows, systémový zvuk na Windows)

### Zabezpečení

- **Bezpečný režim platí i pro živý přepis** — server sám ověřuje, že uživatel v bezpečném režimu nemůže spustit cloudový živý přepis, a kontroluje seznam povolených modelů
- **Nahrání z URL odmítá interní adresy** — odkaz, který vede do vnitřní sítě serveru, se nestáhne
- Po přihlášení už nelze být přesměrován na cizí web
- Limit pokusů o přihlášení se počítá podle adresy uživatele, ne společně pro všechny
- Aktualizované knihovny webové části aplikace

### Opraveno (rozhraní)

- Jazyk rozhraní zvolený v Nastavení se nyní skutečně uloží a použije

---

## 0.4.0 — srpen 2026

### Přidáno

- **API pro zařízení a aplikace** — nahrávání zvuku a stahování přepisů přes HTTP API s Bearer autentizací (endpointy `ping`, nahrání nahrávky, stav přepisu). Podrobnosti na stránce [API přístup](api.md)
- **API klíče v Nastavení** — vytváření a revokace vlastních API klíčů (klíč se zobrazí pouze jednou, v databázi se ukládá jen otisk); správa dostupná i v administraci
- Ochrana proti duplicitním nahrávkám ze zařízení — opakované odeslání téže nahrávky vrátí původní přepis místo vytvoření kopie
- Štítky přes API: pole `tags` v metadatech nahrávky + automatický štítek podle názvu API klíče (filtrování podle zařízení)
- **Rychlé poznámky přes API** (`/api/device/notes`) — poznámka se ve výchozím stavu nikde v aplikaci nezobrazuje: zvuk se po přepisu okamžitě smaže a text přepisu je dostupný ke stažení jen dočasně (výchozí 24 hodin, nastavitelné administrátorem), poté je natrvalo odstraněn. Pole `meta.save: true` poznámku změní na běžnou trvalou nahrávku se štítky. Podrobnosti na stránce [API přístup](api.md)

### Bezpečnost

- Přibalená nginx konfigurace (`--profile nginx`) nyní přepisuje hlavičku `X-Forwarded-For` — zabraňuje podvržení IP adresy pro API limity a audit. Při použití vlastní reverse proxy (např. Nginx Proxy Manager) je potřeba ekvivalentní nastavení provést v její konfiguraci

---

## 0.3.0 — duben 2026

### Přidáno

- **Demo přístup** — časově omezené magické odkazy pro automatické přihlášení jako demo uživatel; generují se v administraci, aktivní je vždy jen jeden odkaz a lze ho kdykoli zneplatnit
- **Stahování z URL na pozadí** — odeslání URL už neblokuje stránku; průběh stahování se zobrazuje u souboru i na dashboardu a probíhající stahování lze zrušit
- **Indikátory průběhu** při nahrávání souborů (progress bar s procenty) a při stahování z URL

### Opraveno

- Nahrávací formuláře správně odesílají soubory — oprava chyby „zadejte soubor nebo URL"
- Spolehlivější stahování ze SharePointu (automatické opakování při přechodných chybách sítě)
- Extrakce audia z videa: oprava chyby 405
- Velmi dlouhé názvy souborů už nezpůsobí chybu při nahrání
- Exporty za reverse proxy používají správnou doménu

### Bezpečnost

- Zapnutá hlavička Content Security Policy a další bezpečnostní hlavičky (Permissions-Policy)
- Cookies se v produkci vždy odesílají pouze přes HTTPS (Secure flag)
- Přidán soubor `security.txt` a `autocomplete` atributy na přihlašovacích formulářích

---

## 0.2.1 — březen 2026

### Opraveno

- WhisperX: automatický fallback `batch_size` při chybě CUDA out-of-memory — velikost dávky se postupně snižuje (až 3 pokusy)
- Sumarizace přes Anthropic: explicitní vynucení jazyka výstupu pomocí systémového pokynu — dříve záviselo na implicitním chování modelu

---

## 0.2.0 — březen 2026

### Přidáno

- Zobrazení stavu front na dashboardu — karty lokálního přepisu, cloud přepisu a lokální sumarizace
- Widget zpracování na dashboardu zobrazuje čekající a probíhající přepisy i shrnutí
- Rozdělení zobrazení front na „X zpracovává, Y čeká" pro přepis i sumarizaci
- Informační banner o stavu front na stránce nového přepisu
- Indikátor „Čeká ve frontě" při generování shrnutí v detailu přepisu
- Zobrazení stavu fronty sumarizace v záložce Souhrn u všech přepisů
- Stránka [Fronty zpracování](queues.md) v uživatelském manuálu se screenshoty

### Opraveno

- Pole pro štítky na stránce nového přepisu a v detailu přepisu nyní vizuálně odpovídá ostatním formulářovým polím
- Automatické označení zaseknutých sumarizací jako neúspěšných po restartu serveru
- Waveform přehrávač nyní funguje i pro WebM/Opus nahrávky z mikrofonu
- Nahrávky z mikrofonu (WebM) se správně zobrazují s waveformem místo video přehrávače
- Viditelnost textu ve vyhledávacím poli uživatelského manuálu

---

## 0.1.0 — březen 2026

Toto je první veřejná beta verze Inkscriptia, připravená pro testování.

### Přidáno

**Přepis**

- Nahrání audio/video souboru nebo stažení z URL (včetně SharePoint/OneDrive)
- Lokální přepis pomocí Whisper (faster-whisper, WhisperX, Qwen3-ASR)
- NVIDIA Parakeet TDT 0.6B — implementován, v této verzi nedostupný kvůli závislostem
- Cloudový přepis přes OpenAI, Google Cloud, ElevenLabs nebo Deepgram
- Automatická identifikace mluvčích (diarizace) a přejmenování mluvčích
- Automatické rozdělení dlouhých nahrávek do bloků pro spolehlivé zpracování

**Živé nahrávání**

- Nahrávání přes mikrofon přímo v prohlížeči
- Režim „pouze záznam" (diktafon) nebo „živý přepis" s real-time zobrazením textu
- Přiřazení mluvčích probíhá automaticky na pozadí po ukončení nahrávání

**Správa přepisů**

- Seznam přepisů s filtrováním podle stavu, jazyka, modelu a štítků
- Detail přepisu se synchronizovaným přehrávačem (klik na segment → přeskočení na místo v nahrávce)
- Inline editace textu v jednotlivých segmentech
- Přejmenování mluvčího pro jeden segment nebo všechna jeho vystoupení
- Označení segmentů praporkem pro snadné vyhledání klíčových míst
- Export do TXT, PDF a DOCX

**Správa souborů**

- Přehled všech nahrávek s inline přehrávačem
- Extrakce audia z video souboru (stáhnout jako MP3 nebo uložit do knihovny)
- Možnost smazat pouze nahrávku (text přepisu zůstane zachován)

**Štítky**

- Vlastní štítky pro organizaci přepisů
- Automatické doplňování při zadávání
- Filtrování v seznamu přepisů podle štítku

**AI shrnutí**

- Generování strukturovaného shrnutí z dokončeného přepisu
- Tři předdefinované šablony: Klíčové body a akce, Komplexní shrnutí, Rychlý brief
- Vlastní šablony shrnutí
- Historie všech vygenerovaných shrnutí
- Export shrnutí do TXT, PDF a DOCX

**Uživatelské nastavení**

- Výběr jazyka rozhraní (čeština / angličtina)
- Výchozí model a strategie zpracování
- E-mailová upozornění po dokončení přepisu
- Konfigurovatelná automatická správa uložených dat

**Přihlášení**

- Přihlášení jménem a heslem
- Single Sign-On přes Azure AD (Microsoft účty)

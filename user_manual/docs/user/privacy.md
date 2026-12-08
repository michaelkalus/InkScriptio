# Bezpečnost a soukromí dat

Tato stránka shrnuje, jak jednotlivé modely nakládají s vašimi nahrávkami — kde se zpracovávají, zda jsou ukládány a zda jsou využívány pro trénování AI.

!!! warning "Upozornění"
    Informace níže jsou souhrnem veřejně dostupných podmínek platných v době vzniku této dokumentace. Podmínky poskytovatelů se mohou měnit. Před zpracováním citlivých dat vždy ověřte aktuální znění přímo u poskytovatele (odkaz u každého modelu).

---

## Lokální modely — data neopustí váš server

Všechny lokální modely běží výhradně na vašem serveru. Nahrávky ani přepisy **nikdy neopustí vaši infrastrukturu** — nejsou odesílány žádné třetí straně.

### WhisperX

WhisperX využívá architekturů modelu Whisper od OpenAI, ale **běží zcela lokálně** — bez jakéhokoli připojení k serverům OpenAI. Diarizace mluvčích (pyannote) také probíhá lokálně.

- Kde se zpracovává: váš server
- Trénování na datech: ne
- Přenos dat třetím stranám: žádný

### Qwen3-ASR

Model od Alibaba (DAMO Academy), provozovaný lokálně po stažení vah.

- Kde se zpracovává: váš server
- Trénování na datech: ne
- Přenos dat třetím stranám: žádný

### NVIDIA Parakeet TDT 0.6B

Model NeMo od NVIDIA, provozovaný lokálně.

- Kde se zpracovává: váš server
- Trénování na datech: ne
- Přenos dat třetím stranám: žádný

### NVIDIA Canary 1B v2

Větší model NeMo od NVIDIA, provozovaný lokálně.

- Kde se zpracovává: váš server
- Trénování na datech: ne
- Přenos dat třetím stranám: žádný

---

## Cloudové modely pro přepis

Při použití cloudového modelu je nahrávka odeslána poskytovateli ke zpracování. Data opustí váš server.

!!! info "Secure mode"
    Pokud administrátor nebo vy sami zapnete **Secure mode**, cloudové modely jsou v aplikaci skryty a nelze je použít.

### OpenAI Whisper v3

| | |
|---|---|
| **Trénování na datech** | Ne — API data OpenAI nevyužívá pro trénování modelů (od března 2023) |
| **Retence dat** | 30 dní od zpracování (výchozí); enterprise zákazníci mohou sjednat nulovou retenci |
| **Lokace serverů** | Primárně USA |
| **GDPR** | DPA (Data Processing Agreement) dostupné |
| **Privacy policy** | [openai.com/policies/privacy-policy](https://openai.com/policies/privacy-policy) |

### Google Cloud STT (Chirp 3)

| | |
|---|---|
| **Trénování na datech** | Ne — Google Cloud API data nevyužívá pro zlepšování produktů bez souhlasu |
| **Retence dat** | Audio po zpracování není dlouhodobě uchováváno; konfigurovatelné přes projekt |
| **Lokace serverů** | Konfigurovatelná — InkScriptio používá **EU region** (snižuje přenos dat mimo Evropu) |
| **GDPR** | Standardní smluvní doložky (SCC), DPA součástí Cloud podmínek |
| **Privacy policy** | [cloud.google.com/terms/cloud-privacy-notice](https://cloud.google.com/terms/cloud-privacy-notice) |

### ElevenLabs Scribe v2

| | |
|---|---|
| **Trénování na datech** | Dle podmínek: enterprise zákazníci mohou sjednat opt-out z využití dat pro trénování |
| **Retence dat** | Dle aktuálních podmínek poskytovatele |
| **Lokace serverů** | USA (primárně); EU varianta dostupná v enterprise plánech |
| **GDPR** | DPA dostupné na vyžádání |
| **Privacy policy** | [elevenlabs.io/privacy](https://elevenlabs.io/privacy) |

### Deepgram Nova-3

| | |
|---|---|
| **Trénování na datech** | InkScriptio zasílá parametr `mip_opt_out=true` — **automaticky opt-out** z programu zlepšování modelů |
| **Retence dat** | Dle podmínek; audio po přepisu není standardně uchováváno |
| **Lokace serverů** | InkScriptio používá **EU region** (Frankfurt, `api.eu.deepgram.com`) |
| **GDPR** | SOC 2 Type II; DPA dostupné |
| **Privacy policy** | [deepgram.com/privacy](https://deepgram.com/privacy) |

---

## Cloudový model pro sumarizaci

### Anthropic Claude Haiku

Sumarizace pomocí Claude probíhá přes Anthropic API — text přepisu je odeslán ke zpracování Anthropic.

!!! note
    Pro sumarizaci se neodesílá nahrávka (audio), ale pouze **text přepisu**. Audio soubor zůstává na vašem serveru.

| | |
|---|---|
| **Trénování na datech** | Ne — Anthropic API data nevyužívá pro trénování modelů bez výslovného souhlasu |
| **Retence dat** | Anthropic standardně neukládá vstupy/výstupy API po zpracování požadavku |
| **Lokace serverů** | USA |
| **GDPR** | DPA dostupné; standard contractual clauses (SCC) |
| **Privacy policy** | [anthropic.com/privacy](https://www.anthropic.com/privacy) |

---

## Lokální sumarizace (Ollama)

Pokud administrátor nakonfiguroval lokální AI model přes Ollama (např. Qwen3:8B), sumarizace probíhá plně na vašem serveru — žádná data neopustí infrastrukturu.

---

## Jak dlouho InkScriptio data uchovává

| Data | Kdy se smažou |
|---|---|
| **Nahrávka** (audio/video) | Podle doby uchování souborů — viz [Automatické mazání](settings.md#automaticke-mazani-retence) |
| **Přepis** | Podle doby uchování přepisů; se smazáním přepisu zmizí i jeho shrnutí a záznam živého nahrávání |
| **AI shrnutí** | Spolu s přepisem, případně dříve, pokud administrátor nastavil kratší dobu pro shrnutí. Datum smazání je uvedeno u každého shrnutí |
| **Auditní záznamy** (kdo, kdy, jaká akce) | Po době nastavené administrátorem (výchozí 730 dní) — slouží k dohledání bezpečnostních incidentů |
| **Statistiky využití** | Počty a délky zůstávají pro přehledy; **názvy souborů se po uplynutí stejné doby odstraní** |

Obsah přepisů a shrnutí se do auditních záznamů **neukládá** — audit obsahuje jen metadata (kdo, kdy, co).

!!! info "Zálohy"
    Server může být zálohován. Smazaná data mohou v zálohách přetrvat po dobu jejich uchování podle pravidel vaší organizace.

---

## Doporučení pro citlivá data

| Scénář | Doporučená konfigurace |
|--------|----------------------|
| Interní schůzky, osobní údaje | Local přepis + Local sumarizace (Ollama) |
| Důvěrné obchodní jednání | Local přepis + Secure mode zapnuto |
| Méně citlivý obsah, rychlé zpracování | Cloud přepis s EU regionem (Google/Deepgram) |
| Velmi dlouhé nahrávky s rychlým shrnutím | Cloud přepis + zvážit Cloud sumarizaci |

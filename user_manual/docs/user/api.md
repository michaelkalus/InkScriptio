# API přístup

InkScriptio má HTTP API (verze 1, základní cesta `/api/v1/`) pro externí zařízení a aplikace. Slouží ke dvěma věcem:

- **Nahrání a dotazování na úlohu** — hardwarový diktafon nebo interní nástroj nahraje zvuk a vyzvedne hotový přepis.
- **Čtení a hledání** — aplikace nebo AI asistent (například Claude přes MCP konektor) vypíše vaše přepisy, hledá v nich na serveru a čte jejich obsah po stránkách, aniž byste text kopírovali ručně. Strojově čitelný popis celého API vrací `GET /api/v1/openapi.json`.

AI asistenty lze připojit i přes standard MCP, bez vlastního programování: viz [AI asistenti (MCP)](mcp.md).

Přístup se ověřuje pomocí **API klíčů**.

## Než začnete

- **Administrátor musí API zapnout** (Nastavení webu, sekce *API*). Dokud je vypnuté, každé volání vrací `403 {"error": "api disabled"}` a stránka API klíčů to říká. Viz [Nastavení webu](../admin/site-settings.md).
- Každý klíč má **oprávnění (scope)**: `read` (výpis, hledání a čtení přepisů) a `upload` (nahrávání a dotazování na úlohy tohoto klíče), nebo samostatně `automation` (čtení jen těch přepisů, které oznámil signál webhooku, viz [Klíč pro automatizace](#automation-key)). Vyberete je při vytvoření klíče; oprávnění se v Nastavení dodatečně nemění, vytvořte nový klíč.
- **Zabezpečený režim pro shrnutí** čtení blokuje, protože by text jinak mohl odejít k externímu AI asistentovi. Účet v tomto režimu nemůže vytvořit klíč `read` ani `automation` a existující klíč `read` nebo `automation` dostane na každém čtecím endpointu `403 {"error": "secure mode"}`. Nahrávání a dotazování na vlastní úlohy fungují dál.
- **Čtení vyžaduje nedávné přihlášení do webu.** Klíč `read` nebo `automation` funguje, jen pokud jste se do webové aplikace přihlásili v posledních 30 dnech (lhůtu nastavuje administrátor). Jinak čtecí endpointy vracejí `403 {"error": "sign in again"}`; stačí se přihlásit do webu a čtení zase funguje. Kdo přijde o přístup přes SSO, přijde tak i o čtení přes API. Nahrávání a úlohy se to netýká.

## API klíče

API klíč je dlouhý tajný řetězec začínající `ink_`, který zastupuje váš uživatelský účet při komunikaci přes API. Vše, co nahrání s klíčem vytvoří, se objeví ve vašem účtu jako běžná nahrávka a přepis.

### Vytvoření klíče

1. Otevřete **Nastavení → API klíče** (kolečko s iniciálami v horní liště → **Nastavení**, v bočním menu skupina *Pro vývojáře*).
2. Zadejte název klíče (např. „AI Noter" nebo „Claude"), zaškrtněte oprávnění a klikněte na **Vytvořit klíč**. Oprávnění **Číst přepisy oznámené webhookem** se nabízí, jen když administrátor uživatelům vytváření takových klíčů povolí (a ne v zabezpečeném režimu pro souhrny); jinak vám klíč vytvoří administrátor.
3. Celý klíč se zobrazí se žlutým upozorněním — **ihned si ho zkopírujte**. Z bezpečnostních důvodů se zobrazí jen jednou; aplikace si uchovává pouze jeho hash a prvních 12 znaků pro identifikaci.

!!! warning "Klíč se zobrazí jen jednou"
    Pokud klíč ztratíte, nelze ho znovu zobrazit. Stačí ho zrušit a vytvořit nový.

### Správa klíčů

Tabulka v Nastavení ukazuje u každého klíče název, prefix, oprávnění, datum vytvoření a **kdy byl naposledy použit**.

- **Zrušit** — okamžitě a nevratně zneplatní klíč. Aplikace, které ho používají, ztratí přístup.
- Tabulka ukazuje i klíče, které na vaše jméno vytvořil administrátor, a můžete je zrušit stejně.
- Počet klíčů není omezen — doporučujeme mít pro každé zařízení nebo aplikaci vlastní klíč, aby je šlo rušit nezávisle.

## Konvence

Každý požadavek potřebuje hlavičku `Authorization: Bearer <váš klíč>`. Cesty se píší **bez koncového lomítka**. Odpovědi jsou vždy JSON v angličtině, i chyby, ve tvaru `{"error": "<kód>"}` s případnými dalšími poli.

Příklady předpokládají `KEY=ink_...` a `BASE=https://vas-server`.

| status | `error` | význam |
|---|---|---|
| 400 | `bad request` (+ `detail`) | neplatný parametr |
| 400 | `unsupported format` / `format disabled` (+ `supported`) | neznámý formát nebo vypnutý administrátorem |
| 401 | `missing or invalid authorization header`, `invalid api key` | chybějící nebo špatný klíč |
| 403 | `api disabled` | administrátor má API vypnuté |
| 403 | `insufficient scope` (+ `required`) | klíč nemá potřebné oprávnění |
| 403 | `automation disabled` | klíč `automation`, zatímco má administrátor automatizace nebo webhooky vypnuté |
| 403 | `secure mode` | čtení odmítnuto kvůli zabezpečenému režimu |
| 403 | `sign in again` | čtení odmítnuto, poslední přihlášení do webu je starší než lhůta administrátora (výchozí 30 dní) |
| 404 | `not found` | neznámé, chybně zadané nebo nepřístupné id (všechny vypadají stejně); u čtecích endpointů i dočasná poznámka (`/jobs` vaše vlastní poznámky vrací) |
| 400 | `transcription method not allowed` (+ `detail`) / `no transcription method available` | viz [metoda přepisu](#metoda-prepisu) |
| 405 | `method not allowed` | špatná HTTP metoda; hlavička `Allow` uvádí správnou |
| 409 | `not ready` (+ `status`) / `revision changed` (+ `revision`) | viz [obsah](#obsah-prepisu) |
| 409 | `duplicate` (+ `job_id`) | viz [nahrání](#nahrani-nahravky) |
| 413 | `file too large` | přes limit nahrání |
| 429 | `rate limited` | překročen limit; hlavička `Retry-After` říká, kolik sekund počkat |
| 503 | `queue unavailable` | nahrávku se nepodařilo zařadit do fronty a nic se neuložilo; zopakujte ji se stejným `device_id` + `recording_id` po `Retry-After` sekundách |

Má-li administrátor zapnuté označení AI (AI Act čl. 50), nese detail, každý formát obsahu, výsledky hledání i odpověď o úloze objekt `ai_disclosure`, např. `{"transcript": "Přepis vytvořila AI", "summary": "Shrnutí vytvořila AI"}`. Při vypnutém označení pole chybí. Při ukládání výstupu ho zachovejte.

## Kdo jsem

```bash
curl -H "Authorization: Bearer $KEY" $BASE/api/v1/me
```

Libovolné oprávnění. Vrací uživatele (`username`, `name`; bez e-mailu), klíč (`name`, `prefix`, `scopes`), `sharing_enabled`, `read_blocked_by_secure_mode` a `read_blocked_by_sign_in_age` (`true` = čtení čeká na přihlášení do webu; obojí platí pro klíče `read` i `automation`). Nahrazuje dřívější kontrolu spojení.

## Co čtecí API vidí { #co-cteci-api-vidi }

- Vaše vlastní přepisy a přepisy **sdílené s vámi, pokud sdílení povoluje export**. Sdílení bez exportu není vidět.
- Shrnutí sdíleného přepisu se objeví jen tehdy, když sdílení shrnutí zahrnuje; název šablony je u sdílených skrytý. Štítky jsou vaše vlastní, sdílené položky je nemají.
- Dočasné poznámky (viz níže) a smazané přepisy nejsou vidět nikdy.

## Klíč pro automatizace (`automation`) { #automation-key }

Scénář v Make, Power Automate nebo podobné službě, který přijímá [signál webhooku](automations.md#picking-up-the-data), potřebuje klíč, aby si oznámený přepis vyzvedl. Klíč `automation` je pro to určený a je mnohem užší než klíč `read`:

- Čte jen `GET /api/v1/transcriptions/<id>` (detail) a `GET /api/v1/transcriptions/<id>/content`, a jen **vaše vlastní** přepisy, které oznámil signál webhooku některé vaší automatizace, po dobu **7 dní** od signálu (`readable_until` v signálu). Nový signál pro stejný přepis otevře nové okno.
- `404 not found`: přepis vám nebyl oznámen, jeho okno skončilo, patří někomu jinému (i sdílený), je to dočasná poznámka nebo byl smazán. Všechny tyto případy vypadají stejně jako id, které neexistuje.
- `403 insufficient scope`: výpis a hledání (`required: read`), nahrávání a úlohy (`required: upload`). Klíč nemá žádné jiné oprávnění; klíč, který by `automation` kombinoval s jiným oprávněním, nelze vytvořit.
- `403 automation disabled`: administrátor má vypnuté automatizace, nezaškrtnutý kanál webhooků nebo prázdný seznam povolených hostitelů. Vrací se na detailu a obsahu; `GET /api/v1/me` a `GET /api/v1/openapi.json` dál odpovídají `200` (`me` pro tento stav nemá žádné pole). `403 secure mode`, `403 sign in again` a `403 api disabled` platí jako u klíče `read`.
- Detail i obsah ukazují přepis tak, jak je v okamžiku dotazu (aktuální název, štítky, mluvčí, poslední souhrn, aktuální revize), ne kopii z doby signálu.
- Cesty v signálu jsou relativní (`/api/v1/transcriptions/<id>`). Připojte je k adrese svého serveru, kterou jste do scénáře zadali sami; signál adresu serveru nikdy nenese.
- Přes [MCP](mcp.md) klíč umí zavolat jen `whoami`, stejně jako klíč bez oprávnění `read`.
- **Kdo ho vytváří:** administrátor na vaše jméno (klíč se pak objeví ve vašem seznamu a můžete ho zrušit), nebo vy sami v **Nastavení → API klíče**, když to administrátor povolí. Pozdější vypnutí tohoto povolení existující klíče nezruší.

## Výpis přepisů

```bash
curl -H "Authorization: Bearer $KEY" \
  "$BASE/api/v1/transcriptions?scope=own&status=done&tag=meeting&from=2026-12-01&page_size=20"
```

Oprávnění `read`. Parametry dotazu:

| parametr | výchozí | význam |
|---|---|---|
| `scope` | `all` | `all`, `own` nebo `shared` |
| `tag` | — | přesný název jednoho z vašich štítků (jen vlastní přepisy) |
| `status` | — | `queued`, `processing`, `done` nebo `error` |
| `from`, `to` | — | rozmezí data vytvoření, `RRRR-MM-DD`, obě meze včetně |
| `page` | 1 | 1 až 10000 |
| `page_size` | 20 | 1 až 100 |
| `sort` | `-created_at` | `-created_at` nebo `created_at` |

```json
{
  "items": [{
    "id": "0b6f…", "title": "Board meeting", "status": "done",
    "created_at": "2026-12-10T09:12:00+01:00", "completed_at": "2026-12-10T09:14:31+01:00",
    "duration_s": 2903.0, "language": "cs", "access": "owner", "owner": null,
    "tags": ["meeting"], "speakers": ["SPEAKER_00", "SPEAKER_01"],
    "has_summary": true, "segments": 412, "characters": 38120, "revision": 3
  }],
  "page": 1, "page_size": 20, "total": 57, "next_page": 2
}
```

Na poslední stránce je `next_page` `null`. `access` je `owner` nebo `shared` (pak `owner` obsahuje jméno vlastníka). `revision` roste s každou úpravou.

## Detail přepisu

```bash
curl -H "Authorization: Bearer $KEY" $BASE/api/v1/transcriptions/<id>
```

Oprávnění `read`, nebo `automation` u oznámeného přepisu. Stejná pole jako ve výpisu plus `summary` (`{"text", "created_at", "template"}` nebo `null`), `ai_disclosure` a u neúspěšné úlohy `error` (`failed` nebo `cancelled`).

## Obsah přepisu { #obsah-prepisu }

```bash
curl -H "Authorization: Bearer $KEY" "$BASE/api/v1/transcriptions/<id>/content?format=segments&offset=0&limit=200"
```

Oprávnění `read`, nebo `automation` u oznámeného přepisu. Funguje jen pro dokončený přepis (jinak `409 {"error": "not ready", "status": "processing"}`).

| `format` | co dostanete | stránkování |
|---|---|---|
| `segments` (výchozí) | `segments` (`index`, `start`, `end`, `speaker`, `text`), `offset`, `limit`, `total`, `next_offset`, `revision` | `offset` = index segmentu; `limit` 1 až 1000, výchozí 200; stránka končí také zhruba po 60 000 znacích |
| `text` | `text`, `offset`, `limit`, `total`, `next_offset`, `revision` | `offset` = pozice ve znacích; `limit` nejvýše a ve výchozím stavu 60 000 znaků |
| `txt`, `srt`, `vtt` | `transcript` (jeden řetězec), `format`, `revision` | celý dokument, bez stránkování |

Následujte `next_offset`, dokud není `null`. Předáte-li dříve získanou `revision` jako `?revision=N` a přepis mezitím někdo upravil, volání vrátí `409 {"error": "revision changed", "revision": M}` a začněte znovu — nikdy tak nespojíte stránky dvou různých verzí.

`txt` je bajt po bajtu stejné jako export TXT ve webovém rozhraní (včetně hlavičky a patičky). Nabízené formáty závisí na sdílení a na přepínačích exportu u administrátora; odmítnutý formát vrací `400` s polem `supported`. `end` a `speaker` segmentu mohou být `null` a nikdy se nedopočítávají ze sousedních segmentů.

## Hledání

```bash
curl -X POST -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"q": "představenstvo", "scope": "own", "limit": 10}' $BASE/api/v1/search
```

Oprávnění `read`, **POST s tělem JSON**: `q` (2 až 200 znaků, povinné), `limit` (1 až 50, výchozí 10), `page` a filtry `scope`, `tag`, `from`, `to` jako ve výpisu. `status` se ignoruje. Výsledky jsou seřazeny podle počtu nálezů, pak od nejnovějších.

```json
{
  "items": [{
    "id": "0b6f…", "title": "Board meeting", "…": "jako ve výpisu",
    "match_count": 5,
    "matches": [
      {"field": "segment", "segment_index": 41, "start": 812.4, "end": 820.0,
       "speaker": "SPEAKER_01", "snippet": "…the board decided on…"}
    ]
  }],
  "page": 1, "limit": 10, "total": 3, "next_page": null, "truncated": false
}
```

- `matches` obsahuje nejvýše 3 nálezy, `match_count` jejich celkový počet. `field` je `segment`, `speaker`, `title` (i název souboru), `summary` nebo `text` (jen když nic jiného nenašlo, ale celý text ano, například fráze přes hranici dvou segmentů).
- Hledá se **bez rozlišení velkých a malých písmen, ale s rozlišením diakritiky**: `predstavenstvo` nenajde `představenstvo`. Klient by měl zkusit obě podoby.
- Jedno hledání projde nejvýše **500 nejnovějších** kandidátních přepisů. Když jich odpovídá víc, je `truncated` rovno `true` a `total` i stránky pokrývají jen těchto 500; zužte dotaz nebo přidejte `from`, `to`, `tag` či `scope`.
- Samotný dotaz se do auditního logu nikdy nezapisuje (jen jeho délka).

## Nahrání nahrávky { #nahrani-nahravky }

Z aplikace Claude Desktop nahrajete soubor bez programování přes [rozšíření pro Claude Desktop](mcp.md#claude-desktop), které tento endpoint používá.

```bash
curl -X POST -H "Authorization: Bearer $KEY" \
  -F 'meta={"device_id":"noter-01","recording_id":"rec_0042","language":"cs","tags":["meeting"]};type=application/json' \
  -F "audio=@recording.wav;type=audio/wav" $BASE/api/v1/recordings
```

Oprávnění `upload`, `multipart/form-data` s částmi `meta` (JSON, všechna pole nepovinná) a `audio`.

- `device_id` + `recording_id` — jsou-li vyplněna obě, platí **ochrana proti duplicitě**: opětovné odeslání téže nahrávky (např. po výpadku spojení) nevytvoří druhý přepis, ale vrátí původní úlohu (`200` místo `201`) se stejným obsahem jako [dotaz na úlohu](#dotaz-na-ulohu). Pokud úlohu vytvořil jiný klíč, webové rozhraní nebo vznikla před přechodem na API v1, odpověď je `409 {"error": "duplicate", "job_id": "<id>"}` bez jakéhokoli obsahu.
- `title`, `language` (povolený jazyk přepisu; při chybějící nebo neplatné hodnotě výchozí jazyk), `tags` (pole nebo text oddělený čárkami, max 10), `notify_on_completion`, `delete_after_transcription`. Neplatná metadata nahrání neshodí, s výjimkou polí `model` a `strategy` (viz [Metoda přepisu](#metoda-prepisu)).
- **Automatický štítek:** každá nahrávka dostane i štítek podle **názvu klíče** (klíč „AI Noter" → štítek `ai noter`).
- **`"ephemeral": true`** (JSON boolean) udělá z nahrání krátkodobou poznámku: v aplikaci ani ve čtecím API není vidět, nedostane štítky, zvuk se smaže hned po dokončení přepisu a celý záznam se odstraní po `note_retention_hours` (výchozí 24 h). Text je po tu dobu dostupný přes endpoint úlohy. Ochrana proti duplicitě poznámek je oddělená od nahrávek.

Odpověď: `201 {"job_id": "<id>", "status": "queued", "model": "turbo", "strategy": "local"}`; `model` a `strategy` (`local` nebo `cloud`) říkají, jakou metodou se úloha přepíše. Limit souboru je výchozně 200 MB (zhruba 1,5 h WAV 16 kHz mono).

### Metoda přepisu { #metoda-prepisu }

Metodu volí dvě další nepovinná pole v `meta`:

- `model` — klíč modelu přepisu: lokální `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo`, `whisperx-large-v3`, `qwen3-asr-1.7b`, `nvidia-parakeet`, `nvidia-canary-1b-v2`, `parakeet-ultra`, `phonon-2.5`; cloudové `openai-whisper`, `google-stt`, `elevenlabs-stt`, `deepgram-nova3` (popis na stránce [Modely](models.md)). Které z nich smíte použít, určuje administrátor.
- `strategy` — jen `local` nebo `cloud`; jiná hodnota (i `local_secure` nebo `cloud_fast` z webového formuláře) se odmítne s `detail` `unknown_strategy`. Se samotnou strategií se použije váš výchozí model jen tehdy, když do ní patří, organizace ho povoluje, je nainstalovaný a daný jazyk umí; jinak jiný povolený model té strategie, který daný jazyk umí.

**Nastavení organizace má vždy přednost.** Zvolený model ani strategie se nikdy potichu nezamění: když je administrátor nepovoluje, když jde o cloudový model a máte zapnutý zabezpečený režim, když model není nainstalovaný nebo jazyk neumí, nahrání se odmítne s `400 {"error": "transcription method not allowed", "detail": "<důvod>"}` a nic se neuloží. `detail` je jedno z `unknown_strategy`, `unknown_model`, `secure_mode`, `model_not_allowed`, `model_missing`, `language_unsupported`, `none_available`. Hodnota, která není text (číslo, pole, `null`…), se ignoruje, jako by chyběla.

Bez obou polí se použije výchozí model a strategie z vašich předvoleb (zabezpečený režim se respektuje). Pokud výchozí metodu nelze použít (organizace ji nepovoluje, jde o cloud a máte zapnutý zabezpečený režim, nebo model není nainstalovaný), nahradí ji povolený lokální model, který daný jazyk umí. Když takový model není, odpověď je `400 {"error": "no transcription method available"}`. Když výchozí metodu použít lze, ale její model daný jazyk neumí, odpověď je `400 {"error": "The default model does not support the language \"<kód>\""}`.

Opakované odeslání se stejným `device_id` + `recording_id` vrátí existující úlohu a pole `model` a `strategy` ignoruje, i kdyby metoda úlohy dnes byla odmítnuta.

!!! note "Firmware zařízení"
    Není třeba nic měnit: požadavek bez nových polí funguje jako dřív, ledaže vaši výchozí metodu přepisu už nelze použít. Odpověď `201` má jen dva klíče navíc.

## Dotaz na úlohu { #dotaz-na-ulohu }

```bash
curl -H "Authorization: Bearer $KEY" "$BASE/api/v1/jobs/<job_id>?format=segments"
```

Oprávnění `upload`. Vidět jsou **jen úlohy vytvořené stejným klíčem**; jakékoli jiné id vrací `404`. `status` je `queued`, `processing`, `done` (s `transcript` a případně `summary`) nebo `error` (s `error`). `?fields=status` vrací jen `{"job_id", "status"[, "error"]}`.

`format` (pro úlohy `done`): `text` (výchozí), `segments` (přidá `language`, `duration_s`, `diarization` a pole `segments`), `txt`, `srt`, `vtt`. Neznámá hodnota vrací `400 unsupported format`; při přepínači administrátora *jen formáty s metadaty* vrací `txt` a `srt` `400 format disabled`. Chcete-li obecně číst hotové přepisy účtu, použijte klíč `read` a výše popsané endpointy.

## Limity

| co | limit (na uživatele) |
|---|---|
| Nahrání | 20 za hodinu |
| Dotaz na úlohu, výpis, detail, obsah | 120 za minutu každý |
| Hledání | 30 za minutu |
| `me`, `openapi.json` | 30 za minutu |
| Požadavky s neplatným klíčem | 30 za minutu na IP adresu |

Překročený limit vrací `429` s `Retry-After`.

## Přechod z Device API { #prechod-z-device-api }

Staré cesty `/api/device/*` byly odstraněny. Server a firmware zařízení aktualizujte současně. Úlohy nahrané před aktualizací nejsou přes `/api/v1/jobs` dostupné (přečtěte je ve webovém rozhraní); jejich opětovné odeslání vrátí `409 duplicate`.

| dříve | nyní |
|---|---|
| `GET /api/device/ping` | `GET /api/v1/me` (jiné tělo odpovědi) |
| `POST /api/device/recordings` | `POST /api/v1/recordings` |
| `GET /api/device/recordings/<id>` a `/api/device/notes/<id>` | `GET /api/v1/jobs/<id>` |
| `POST /api/device/notes` | `POST /api/v1/recordings` s `meta.ephemeral: true` (`meta.save` zmizelo) |

Stávající klíče dál fungují s oprávněním `upload` a API se samo zapne, pokud existuje aktivní klíč. Nově: úlohy vidí jen klíč, který je vytvořil, chyby `api disabled` a `insufficient scope` a `Retry-After` u `429`.

## Zabezpečení

- Klíče jsou v databázi uloženy pouze jako hash (SHA-256) — únik databáze neznamená únik klíčů.
- Nahrávky přes API podléhají stejným pravidlům jako běžné nahrávky: zabezpečený režim, retence, audit.
- Vytvoření a zrušení klíče, každé nahrání, každé čtení přepisu i každé hledání se zapisují do auditního logu, vždy jen s identifikátory — nikdy s textem ani s hledaným výrazem.

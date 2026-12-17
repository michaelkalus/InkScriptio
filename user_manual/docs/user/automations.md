# Automatizace

Automatizace udělá po dokončení přepisu práci za vás: vytvoří souhrn podle zvolené šablony a může vám ho poslat e-mailem. Hodí se pro nahrávky, které zpracováváte pořád stejně — například každá porada má dostat stručný souhrn do pošty. Nedávné přihlášení do webu vyžaduje ze souhrnů jen režim Cloud (stejně jako e-mail se souhrnem).

Každá automatizace má tři části:

1. **Co ji spouští** — dokončený přepis, nebo dokončení jiné vaší automatizace.
2. **Za jakých podmínek** — jen přepisy s určitými štítky nebo z určitého zdroje; bez podmínek běží pro každý přepis.
3. **Akce** — jeden až pět kroků, které se provedou v daném pořadí.

Automatizace jsou vaše vlastní: pracují jen s vašimi přepisy a ostatní uživatelé je nevidí.

!!! info "Dostupnost funkce"
    Automatizace musí zapnout administrátor. Dokud jsou vypnuté, stránka to oznamuje žlutým pruhem: automatizace neběží a nelze je vytvářet, upravovat ani zapínat (smazat je můžete). Odesílání e-mailem a volání webhooků povoluje administrátor zvlášť.

## Kde automatizace najdete

Přejděte do **Nastavení → Automatizace** (v bočním menu skupina *Nástroje*).

![Seznam automatizací](../assets/screenshots/automations.png)

U každé automatizace seznam ukazuje:

- název a stav **Zapnuto** / **Vypnuto**,
- stručný popis — co ji spouští, podmínky a kroky oddělené šipkami,
- **Poslední běh** — jak dopadl a kdy,
- tlačítka **Vypnout** / **Zapnout**, **Upravit** a **Smazat**.

Dokud žádnou automatizaci nemáte, je seznam prázdný:

![Prázdný seznam automatizací](../assets/screenshots/automations-empty.png)

## Vytvoření automatizace

1. Klikněte na **Nová automatizace**.
2. Zadejte **Název**, podle kterého ji poznáte v seznamu i v e-mailu. Zaškrtnutí **Zapnuto** nechte, pokud má začít hned pracovat.
3. V kartě **Co automatizaci spouští** nechte **Přepis dokončen**.
4. V kartě **Za jakých podmínek** vyplňte **Štítky** nebo zaškrtněte **Zdroj**, pokud nemá běžet pro každý přepis.
5. V kartě **Akce** vyberte **Typ akce**. Další akci přidáte tlačítkem **Přidat krok**, nepotřebnou odstraníte odkazem **Odebrat**.
6. Klikněte na **Uložit automatizaci**.

![Úprava automatizace](../assets/screenshots/automation-edit.png)

Automatizace na obrázku se spustí po dokončení každého přepisu se štítkem `porada`, vytvoří souhrn podle šablony a pošle ho e-mailem.

## Co automatizaci spouští

- **Přepis dokončen** — automatizace se spustí, jakmile se přepis dokončí. Platí to pro nahraný soubor, stažení z URL, živý záznam i nahrávku poslanou přes API.
- **Jiná automatizace dokončena** — automatizace naváže na jinou vaši automatizaci a spustí se nad stejným přepisem poté, co ta první úspěšně skončí. Vyberete ji ze seznamu; volba je dostupná, až když máte aspoň jednu další automatizaci. Řetězit lze nejvýše do tří úrovní a automatizace se nemohou spouštět v kruhu.

## Podmínky

**Štítky** — zadejte jeden nebo více štítků oddělených čárkou (nejvýše 20). Volba **Shoda** určuje, zda stačí **Kterýkoli ze štítků**, nebo musí mít přepis **Všechny štítky**. Prázdné pole znamená, že na štítcích nezáleží.

Podmínky se vyhodnocují ve chvíli, kdy se přepis dokončí. Štítek proto přidejte už při nahrávání souboru, při živém nahrávání nebo při vytváření přepisu ze stránky Soubory. Štítek doplněný k hotovému přepisu automatizaci nespustí.

**Zdroj** — zaškrtněte, odkud nahrávka pochází: **Nahrání souboru**, **Stažení z URL**, **Živý záznam**, **Zařízení / API**. Nic nezaškrtnuto znamená jakýkoli zdroj.

Zadáte-li štítky i zdroj, musí přepis splnit obojí.

## Akce

Automatizace může mít nejvýše pět akcí. Provádějí se shora dolů a další začne až po dokončení předchozí.

### Vytvořit souhrn

Vytvoří souhrn přepisu, stejný, jaký byste vygenerovali ručně v detailu přepisu.

- **Šablona** — určuje, co má souhrn obsahovat. Na výběr jsou globální šablony i vaše vlastní; viz [AI Shrnutí](summaries.md#sablony-shrnuti).
- **Zpracování** — kde souhrn vznikne:
    - **Automaticky** — aplikace zvolí sama podle toho, co je na serveru dostupné a povolené.
    - **Lokálně (Ollama)** — souhrn vytvoří model na vašem serveru, text přepisu server neopustí.
    - **Cloud** — text přepisu se pošle poskytovateli (Claude). Volba je dostupná, jen pokud administrátor cloudovou sumarizaci povolil; jinak je u ní uveden důvod.

Hotový souhrn najdete v detailu přepisu v záložce **Souhrn** s poznámkou **Vytvořeno automatizací** a názvem automatizace.

### Odeslat upozornění e-mailem

Pošle na e-mailovou adresu z vašeho profilu krátké upozornění, že automatizace doběhla, s odkazem na přepis a na automatizace. E-mail **neobsahuje** žádný text, název souboru, název automatizace ani šablony. Hodí se, když chcete vědět, že je výsledek hotový, ale obsah nechcete posílat poštou. Souhrn k tomu nepotřebujete.

Tip: dejte tuto akci na **první místo**. Odešle se i tehdy, když pozdější krok selže, a nemusí čekat na souhrn. Odešle se pak dřív, než se provedou další kroky, takže nepotvrzuje, že se jim podařilo.

### Odeslat souhrn e-mailem

Pošle nejbližší předchozí souhrn na e-mailovou adresu z vašeho profilu. Adresu příjemce nelze změnit — automatizace neposílá nic nikomu jinému.

Před tuto akci proto patří akce **Vytvořit souhrn** (v téže automatizaci, nebo v automatizaci, na kterou tato navazuje). Bez ní aplikace automatizaci neuloží.

Akce je dostupná, jen pokud administrátor povolil odesílání výsledků automatizací e-mailem (kanál **E-mail se souhrnem**; upozornění bez obsahu má kanál **E-mailové upozornění (bez obsahu)** a povoluje se zvlášť), na serveru funguje pošta a váš účet má vyplněnou e-mailovou adresu. Jinak je u ní uvedeno, proč ji nelze vybrat.

### Zavolat webhook

Pošle krátký signál na jeden z vašich [webhookových cílů](#webhook-endpoints), například do scénáře v Make, Zapier nebo Power Automate. Signál **neobsahuje** text, název souboru, název automatizace ani souhrn: jen identifikátory a cesty API, kde si váš scénář přepis přečte vaším API klíčem (viz [Vyzvednutí dat](#picking-up-the-data)). Nepotřebuje souhrn; když před ním je akce **Vytvořit souhrn**, signál uvede identifikátor souhrnu.

- **Cíl** — vyberte jeden ze svých cílů. Seznam ukazuje jen název a hostitele.
- Akce je dostupná, jen pokud administrátor povolil webhooky (kanál **Webhook (jen signál)** a seznam povolených hostitelů) a máte aspoň jeden cíl. Jinak je u ní uvedeno, proč ji nelze vybrat.
- Při zapnutém zabezpečeném režimu pro souhrny se signál odešle, ale čtení přepisu API klíčem bude odmítnuto; editor na to upozorní.

### Kdy se odchozí kroky přeskočí

E-mail se souhrnem, signál webhooku i souhrn z cloudu, který spustila automatizace, vyžadují, abyste se během limitu nastaveného administrátorem (výchozí 30 dní) přihlásili do webové aplikace. Pokud ne:

- **E-mail se souhrnem** se neodešle a krok skončí zprávou, že je potřeba se znovu přihlásit. Přeskočený krok se **nedoručuje později**, ani po novém přihlášení; platí jen pro další běhy. Počítá se do jednoho upozornění níže.
- **Signál webhooku** se také neodešle, ani později, a počítá se do stejného upozornění.
- **Souhrn v režimu Cloud**: krok selže a souhrn se později nevytvoří. Kontrola se opakuje těsně před odesláním textu poskytovateli. Počítá se do jednoho upozornění níže.
- **Souhrn v režimu Automaticky** vznikne v lokálním modelu. Nic se nepřeskočí a žádné upozornění nepřijde. Lokální model se volí při spuštění kroku; cloudový souhrn, který už byl ve frontě, když limit uplynul, selže při odeslání a počítá se do upozornění.
- Dostanete **jedno** upozornění e-mailem (bez obsahu) na každé období bez přihlášení; po přihlášení se automatizace znovu zapnou a další upozornění přijde, až když se opět překročí limit. Upozornění se posílá nejvýše jednou za období bez přihlášení; pokud se tento jediný e-mail nepodaří doručit, znovu se neodesílá. Upozornění bez obsahu se neposílá, když jsou e-mailová oznámení na serveru vypnuta.

## Webhookové cíle { #webhook-endpoints }

Webhookový cíl je adresa, kterou vám pro scénář dá služba jako Make, Zapier nebo Power Automate („Custom webhook“, „When an HTTP request is received“). Cíle najdete v **Nastavení → Webhookové cíle** (v bočním menu pod **Automatizace**; položka se objeví, jakmile administrátor webhooky povolí).

1. Zadejte **Název**, podle kterého cíl poznáte, vložte **Adresu webhooku (URL)** a klikněte na **Přidat cíl**.
2. Stránka ukáže **podpisový klíč**. Zkopírujte si ho hned: zobrazí se **jen jednou**; aplikace ho uchovává zašifrovaný pro podepisování signálů a už ho nikdy nezobrazí. Potřebujete ho jen tehdy, když scénář ověřuje podpis (volitelné, viz níže). Když ho ztratíte, cíl smažte a přidejte znovu.
3. Klikněte na **Poslat test**. Aplikace pošle testovací signál (`"event": "ping"`) se stejnými kontrolami jako skutečný krok a oznámí výsledek: doručeno, stav HTTP, kterým příjemce odpověděl, nebo pevný důvod (vypršel čas, spojení odmítnuto, hostitel vede na interní adresu…). Test se nikdy nepočítá jako doručení. Poslat lze nejvýše 5 testů za minutu.

Co je dobré vědět:

- **Adresa je vidět jen při zadání.** Často obsahuje tajemství služby (Power Automate dává do parametrů podpis), proto ji aplikace ukládá zašifrovaně a dál ukazuje jen název hostitele: v seznamu, v editoru i v auditu. Chcete-li adresu změnit, cíl smažte a přidejte znovu.
- **Použít lze jen hostitele povolené administrátorem** (seznam je pod formulářem). Adresa musí začínat `https://` a nesmí obsahovat uživatelské jméno, heslo, jiný port než 443 ani část za `#`. Odmítnutá adresa se na stránce znovu nezobrazí.
- Cílů můžete mít nejvýše **10**.
- Seznam u každého cíle ukazuje, kdy odešel poslední skutečný signál a jak dopadl (**Doručeno**, **Selhalo** se stavem HTTP, **Neznámý**, když výsledek nešlo potvrdit), a kolik automatizací ho používá.
- **Smazání** cíle vypne automatizace, které ho používají; ukazují **Nemůže běžet**, dokud nevyberete jiný cíl a znovu je nezapnete.
- Když administrátor později hostitele ze seznamu odebere nebo webhooky vypne, nic se nesmaže, ale krok selže s pevným důvodem, dokud nebude znovu povolen.

## Vyzvednutí dat { #picking-up-the-data }

### Co signál obsahuje { #what-the-signal-contains }

Krok pošle `POST` s tělem JSON jako toto:

```json
{
  "event": "transcription.ready",
  "delivery_id": "0b6f9c1e-...",
  "sent_at": "2026-12-15T19:20:11Z",
  "automation_id": "7c1e...",
  "run_id": "a94d...",
  "transcription": {
    "id": "5f0c...",
    "path": "/api/v1/transcriptions/5f0c...",
    "content_path": "/api/v1/transcriptions/5f0c.../content"
  },
  "summary": {"id": "e2aa..."},
  "transcript_incomplete": false,
  "readable_until": "2026-12-22T19:20:11Z"
}
```

- `summary` je `null`, když před krokem není žádný souhrn.
- `transcript_incomplete` je `true`, když se část dlouhé nahrávky nepodařilo přepsat.
- Cesty jsou **relativní**: scénář je připojí k adrese vašeho serveru Inkscriptio, kterou do scénáře zadáte sami (například `https://inkscriptio.example.com`). Signál adresu serveru nikdy nenese, takže API klíč odchází jen tam, kam jste rozhodli.
- `readable_until` je 7 dní po signálu. Do té doby scénář přepis přečte klíčem `automation` (viz níže); potom klíč na tento přepis dostane `404`. Nový signál pro stejný přepis otevře nové sedmidenní okno.

Hlavičky: `Content-Type: application/json`, `User-Agent: Inkscriptio-Webhook`, `X-Inkscriptio-Event` (`transcription.ready`, u testu `ping`), `X-Inkscriptio-Delivery` (totéž `delivery_id`) a `X-Inkscriptio-Signature`.

### Doručení a opakování

- Jeden krok to zkusí nejvýše **3krát** (mezi pokusy počká několik sekund), když selže spojení, příjemce neodpoví do 10 sekund nebo odpoví `429` či `5xx`. Jakákoli odpověď `2xx` znamená doručeno; jakýkoli jiný stav (včetně přesměrování, které se nikdy nenásleduje) ukončí krok jako neúspěšný.
- Samotný krok proběhne nejvýše jednou. Příjemce přesto může dostat stejný signál dvakrát (například když se ztratila jeho odpověď), proto **si `delivery_id` uložte a signál, který už jste zpracovali, ignorujte**.
- Odpovězte rychle stavem `200`; práci udělejte až po odpovědi.

### Čtení přepisu

Scénář čte data přes [API](api.md) vaším API klíčem s oprávněním **Číst přepisy oznámené webhookem** (klíč `automation`, viz [Přístup přes API](api.md#automation-key)). Takový klíč čte jen detail a obsah vašich vlastních přepisů, které signál oznámil, a jen do `readable_until`; nevypíše ani neprohledá vaše přepisy a nic dalšího neumí. Když unikne, prozradí mnohem méně než klíč s oprávněním **Číst přepisy**.

- **Kde ho vzít:** obvykle od administrátora, který klíč vytvoří na vaše jméno a předá vám ho. Když administrátor uživatelům vytváření takových klíčů povolí, vytvoříte si ho sami v **Nastavení → API klíče**. Uživatelům v zabezpečeném režimu pro souhrny se nenabízí. V obou případech klíč vidíte v **Nastavení → API klíče** a můžete ho tam zrušit. Když některá vaše automatizace volá webhook a takový klíč nemáte (a nejste v zabezpečeném režimu pro souhrny), stránka API klíčů vám poradí požádat administrátora.
- API musí zapnout administrátor.

```bash
curl -H "Authorization: Bearer $KEY" "https://inkscriptio.example.com/api/v1/transcriptions/5f0c..."
curl -H "Authorization: Bearer $KEY" "https://inkscriptio.example.com/api/v1/transcriptions/5f0c.../content?format=text"
```

První požadavek vrátí detail včetně posledního souhrnu, druhý text (formáty a stránkování viz [Obsah přepisu](api.md#obsah-prepisu)). Oba ukazují přepis tak, jak je v okamžiku dotazu, ne kopii z doby signálu. Platí obvyklá pravidla čtecího API: zabezpečený režim pro souhrny čtení odmítne a čtení vyžaduje nedávné přihlášení do webu. Oba požadavky jsou také odmítnuty (`403 automation disabled`), dokud má administrátor automatizace nebo webhooky vypnuté; `/api/v1/me` odpovídá dál. `404` znamená, že vám přepis nebyl oznámen, jeho 7 dní uplynulo, nebo byl smazán. Klíč uložte v zabezpečeném úložišti scénáře (připojení nebo tajná proměnná), ne jako prostý text.

### Příklad: Make

1. V Make vytvořte scénář začínající modulem **Webhooks → Custom webhook**, přidejte webhook a zkopírujte jeho adresu.
2. V Inkscriptio ji přidejte jako cíl a klikněte na **Poslat test**, abyste ověřili spojení (a podpis, pokud ho ověřujete). Testovací signál nese jen `event`, `delivery_id` a `sent_at`, takže se z něj Make strukturu skutečného signálu nenaučí. Datovou strukturu webhooku nastavte podle vzoru `transcription.ready` v části [Co signál obsahuje](#what-the-signal-contains) (vložte ho jako vzorový JSON při přidání datové struktury), nebo ji nechte Make naučit ze skutečného běhu (**Redetermine data structure** a pak nechte automatizaci jednou proběhnout).
3. Přidejte filtr `event` = `transcription.ready` (testovací signál má `ping`).
4. Volitelně si `delivery_id` ukládejte do **Data store** a skončete, když už tam je.
5. Přidejte **HTTP → Make a request**: metoda `GET`, URL = adresa vašeho serveru, za ní `transcription.content_path` a `?format=text`, hlavička `Authorization` = `Bearer <váš klíč>`.
6. S textem pokračujte podle potřeby (dokument, zpráva, úkol…).

### Příklad: Power Automate

1. Vytvořte tok se spouštěčem **When an HTTP request is received** (kdo může spustit: kdokoli). Po uložení zkopírujte vygenerovanou adresu a přidejte ji v Inkscriptio jako cíl. Administrátor musí povolit jejího hostitele (například `*.logic.azure.com`).
2. Klikněte na **Poslat test**, abyste ověřili spojení (a podpis, pokud ho ověřujete). Testovací signál nese jen `event`, `delivery_id` a `sent_at`, schéma z něj proto negenerujte: ve spouštěči zvolte **Use sample payload to generate schema** a vložte vzor `transcription.ready` z části [Co signál obsahuje](#what-the-signal-contains), nebo použijte tělo skutečného běhu (historie běhů toku).
3. Přidejte **Podmínku** `event` je rovno `transcription.ready`.
4. Přidejte akci **HTTP**: metoda `GET`, URI = adresa vašeho serveru, za ní `content_path` a `?format=text`, hlavička `Authorization: Bearer <váš klíč>`.

### Ověření podpisu (volitelné)

Adresa cíle je sama tajemstvím, takže jednoduchý scénář funguje i bez ověření. Když váš příjemce umí spočítat HMAC (uzel Code v n8n, Azure Function, vlastní služba), ověřte, že signál opravdu přichází z vašeho Inkscriptio:

`X-Inkscriptio-Signature: t=<unixové sekundy>,v1=<hex>`, kde `<hex>` je HMAC-SHA256 s podpisovým klíčem jako klíčem nad textem `<t>.<surové tělo>` (časová značka, tečka a bajty těla přesně tak, jak přišly).

```python
import hashlib, hmac, time

def verify(secret: str, header: str, body: bytes, tolerance=300) -> bool:
    parts = dict(item.split("=", 1) for item in header.split(","))
    t = int(parts["t"])
    if abs(time.time() - t) > tolerance:          # older than 5 minutes: reject
        return False
    expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"])
```

Porovnávejte v konstantním čase, odmítněte časovou značku vzdálenou víc než 5 minut a událost i identifikátory berte z ověřeného těla, ne z hlaviček.

## Poslední běhy

Pod formulářem pro úpravu automatizace je přehled **Poslední běhy**. U každého běhu vidíte, jak dopadl, kdy začal a ke kterému přepisu patří (odkaz otevře detail přepisu). U běhu, který selhal, je uveden krok a důvod.

- Pro jeden přepis proběhne každá automatizace nejvýše jednou.
- Když některý krok selže, automatizace skončí a další kroky se neprovedou. Na přepis samotný to nemá vliv — zůstává dokončený a souhrn si můžete vygenerovat ručně.
- Pokud se část dlouhé nahrávky nepodařilo přepsat, automatizace přesto proběhne. V přehledu je u takového běhu poznámka, že proběhl nad neúplným přepisem, a e-mail se souhrnem na to upozorní.

Nejčastější důvody selhání:

| Důvod | Co s tím |
|---|---|
| Byl dosažen hodinový limit automatických sumarizací | Administrátor omezuje, kolik souhrnů mohou vaše automatizace vytvořit za hodinu. Souhrn vygenerujte ručně, nebo počkejte. |
| Šablona shrnutí byla smazána | Otevřete automatizaci a vyberte jinou šablonu. |
| Přepis neobsahuje žádný text | Nahrávka neobsahovala rozpoznatelnou řeč; není co shrnout. |
| Cloudová sumarizace není povolena | Změňte **Zpracování** na **Automaticky** nebo **Lokálně (Ollama)**. |
| E-mail se nepodařilo doručit | Zkontrolujte adresu ve svém profilu; pokud je správná, obraťte se na administrátora. |
| Webhook se nepodařilo doručit | Pošlete test v **Nastavení → Webhookové cíle**; zkontrolujte, že je scénář zapnutý a odpovídá `2xx`. |
| Adresa webhooku není povolena | Administrátor hostitele odebral ze seznamu povolených; obraťte se na něj nebo použijte jiný cíl. |
| Cíl je potřeba vytvořit znovu | Změnil se tajný klíč serveru; cíl smažte, přidejte znovu a ve scénáři použijte nový podpisový klíč. |
| Scénář dostává při čtení `404` | Přepis nebyl signálem oznámen vlastníkovi klíče, `readable_until` uplynulo, nebo byl přepis smazán. Klíč jiného uživatele vaše přepisy nikdy nepřečte. |
| Scénář dostává `403` | `automation disabled`: administrátor vypnul automatizace nebo webhooky. `insufficient scope`: klíč není klíč `automation` (ani `read`), nebo scénář volá výpis či hledání, které klíč `automation` použít nemůže. `secure mode` / `sign in again`: viz [Přístup přes API](api.md). |

## Úprava, vypnutí a smazání

- **Upravit** — změny se projeví jen u budoucích běhů. Běh, který už začal, se dokončí podle původního nastavení.
- **Vypnout** / **Zapnout** — vypnutá automatizace zůstane uložená i s historií, jen se nespouští.
- **Smazat** — odstraní automatizaci včetně historie jejích běhů. Souhrny, které vytvořila, u přepisů zůstanou.

Automatizace se vypne sama, když smažete šablonu nebo webhookový cíl, který používá. V seznamu je u ní pak uvedeno **Nemůže běžet** s důvodem; otevřete ji, opravte nastavení a znovu ji zapněte.

Štítek, na který se odkazuje podmínka některé automatizace, se nesmaže ani tehdy, když ho odeberete z posledního přepisu (viz [Štítky](tags.md#automaticke-mazani-stitku)).

## Limity

| Limit | Hodnota |
|---|---|
| Automatizací na uživatele | 10 |
| Webhookových cílů na uživatele | 10 |
| Pokusů jednoho kroku webhooku | 3 |
| Testovacích signálů za minutu | 5 |
| Akcí v jedné automatizaci | 5 |
| Štítků v podmínce | 20 |
| Úrovní řetězení | 3 |
| Souhrnů vytvořených automatizacemi za hodinu | nastavuje administrátor (výchozí 20) |

## Soukromí

Automatizace nedělá nic, co byste nemohli udělat ručně. Platí pro ni stejná pravidla jako pro ruční souhrn: je-li zapnutý secure mode nebo není-li cloudová sumarizace povolena, souhrn vzniká vždy lokálně. E-mail se souhrnem odchází jen na vaši vlastní adresu, jen tehdy, když to administrátor povolil, a jen když jste se v nastaveném limitu přihlásili do webu. Webhook sdělí povolenému hostiteli jen to, že je některý váš přepis hotový a kdy; obsah zůstává na serveru, dokud si ho váš scénář nepřečte vaším API klíčem. Podrobnosti viz [Bezpečnost a soukromí](privacy.md).

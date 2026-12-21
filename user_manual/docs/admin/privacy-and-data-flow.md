# Soukromí a tok dat

Tato stránka popisuje, co InkScriptio ukládá, co opouští server a jaké
možnosti řízení má administrátor. Popisuje software. Zda konkrétní nasazení
splňuje GDPR nebo jiný předpis, závisí na tom, jak ho provozujete (právní
základ, řízení přístupu, zálohy, smlouvy s cloudovými poskytovateli, které
povolíte); samotný provoz na vlastním serveru to neřeší.

## Co se ukládá

| Data | Kde |
|---|---|
| Nahraný a zaznamenaný zvuk a video | `DATA_DIR/media/` na disku serveru |
| Přepisy, segmenty, shrnutí, štítky, uživatelské účty, auditní log | PostgreSQL v `DATA_DIR/postgres/` |
| Aplikační a bezpečnostní logy | `DATA_DIR/logs/` |

Soubory ani obsah databáze **aplikace nešifruje**. Používejte šifrované disky
nebo svazky a šifrované zálohy. Kdokoli s administrátorským přístupem
k serveru si data může přečíst.

Každý soubor a přepis patří jednomu uživateli. Ostatní uživatelé ho nevidí ani
nemohou změnit; server to vynucuje u každé stránky, stažení, exportu, volání
API i WebSocketu a pokrývají to automatické testy. Sdílení mezi uživateli
zatím neexistuje.

**Administrátoři jsou výjimka:** účty s přístupem do administračního rozhraní
(staff) mohou vypsat a otevřít přepisy a shrnutí všech uživatelů.
Administrátorský přístup dávejte jen lidem, kteří tento obsah smějí vidět.

## Lokální cesta

S lokálním modelem se nahrávka zpracuje celá na vašem serveru:

1. Soubor se uloží do adresáře médií.
2. Worker `celery-local` ho přepíše zvoleným lokálním modelem.
3. Diarizace mluvčích (pyannote) běží lokálně.
4. Shrnutí generuje server Ollama, který jste nastavili. Pokud
   `OLLAMA_BASE_URL` nasměrujete na stroj, který nemáte pod kontrolou, text
   přepisu odejde tam.

Na této cestě se třetí straně neposílá žádný zvuk ani text.

## Cloudová cesta (volitelná)

Ke cloudovému zpracování dojde jen tehdy, když platí **všechny** tyto
podmínky:

- administrátor vložil API klíč poskytovatele do `.env`,
- model se uživatelům nabízí (není skrytý v **Enabled Models**),
- uživatel není v secure mode,
- uživatel pro nahrávku zvolil cloudovou strategii a tento model (nebo,
  v případě shrnutí, administrátor zapnul **Cloud summarization** a uživatel
  zvolil Claude).

Potom se zvuk (při přepisu) nebo text přepisu (při shrnutí přes Claude) odešle
tomuto poskytovateli a nakládá se s ním podle jeho podmínek. Žádný automatický
přechod z lokálního modelu na cloudového poskytovatele neexistuje: pokud
lokální zpracování selže, úloha selže.

**Secure mode** cloudovou cestu vypíná na serveru. Lze ho zapnout pro všechny
v **Site Settings** (zvlášť pro přepis a zvlášť pro sumarizaci), administrátor
ho může vynutit jednotlivým uživatelům a uživatelé si ho mohou zvolit sami.
Na účty superuživatelů se celoplošný přepínač nevztahuje. Secure mode
kontroluje server u nahrání souborů, nahrávek, živého WebSocketu i shrnutí;
není to jen skrytá položka nabídky.

Chcete-li instalaci udržet striktně lokální: nenastavujte žádný API klíč
poskytovatele a zapněte secure mode v Site Settings.

Uživatelský manuál obsahuje přehled nakládání s daty u jednotlivých
poskytovatelů ([Bezpečnost a soukromí](../user/privacy.md)). Podmínky poskytovatelů se mění; před odesláním citlivých
nahrávek si je ověřte.

## Sdílení mezi uživateli

Volitelná funkce, ve výchozím stavu vypnutá ([Site Settings → Sdílení](site-settings.md#sharing)).

- Sdílet lze jen s přihlášeným, aktivním účtem ze stejné organizace. Odkazy bez
  přihlášení neexistují a sdílením nic neopouští server: žádná externí služba,
  žádná kopie dat. Příjemce čte tentýž záznam.
- Odkaz pro organizaci (volitelný, výchozí vypnuto) není veřejný odkaz: otevře
  ho jen přihlášený účet téže organizace. Token z adresy se neukládá, v databázi
  je jen jeho otisk.
- Sdílení se skupinou (volitelné, výchozí vypnuto) používá jen identifikátory
  skupin, které poskytovatel identity poslal při přihlášení. Aplikace se na
  členství nikam nedotazuje a žádná data o přepisech poskytovateli neposílá.
- E-mail o novém sdílení (volitelný, výchozí vypnuto) odchází přes váš SMTP
  server a obsahuje jen jméno sdílejícího a odkaz do aplikace – žádný název
  souboru ani text.
- Rozhoduje jediné místo v kódu (`core/access.py`). Bez sdílení odpovídá
  server na cizí přepis 404, s nedostatečnou rolí 403.
- Příjemce nahrávku jen přehrává, a to přes adresu vázanou na daný přepis.
  Adresy souborů (stažení, extrakce zvuku, další přepisy téhož souboru)
  zůstávají jen vlastníkovi. Přehrávání přenáší data nahrávky do prohlížeče
  příjemce; technicky zdatný příjemce si je může uložit. „Jen přehrání" tedy
  znamená, že aplikace stažení nenabízí, ne že mu dokáže zabránit.
- Shrnování, štítky a mazání zůstávají vlastníkovi. Text příjemcem
  sdíleného přepisu se tedy nedostane k jazykovému modelu ani do cloudu jinak,
  než jak rozhodl vlastník.
- Export je příjemci dostupný jen tehdy, když ho vlastník u sdílení povolil
  (výchozí: nepovoleno). Exportovaný soubor je kopie mimo kontrolu aplikace;
  nese stejné označení AI jako export vlastníka a každý export příjemce je
  v auditním logu.
- Retence se řídí vlastníkem. Smazání přepisu smaže i jeho sdílení; příjemci
  nezůstává žádná kopie.
- Záznam o sdílení obsahuje jen kdo, komu, jakou roli a kdy. Auditní log
  zaznamenává vytvoření, změnu a ukončení sdílení, otevření odkazu a otevření,
  přehrání a úpravu příjemcem (nejvýše jednou za 30 minut na uživatele
  a přepis) a každý export příjemcem, bez textu.
- Správci a uživatelé s přístupem do administrace nebo k databázi mohou obsah
  vidět nezávisle na sdílení, stejně jako dosud.

## API { #api }

Čtecí API (`/api/v1/`, oprávnění `read`) umožňuje aplikaci, která drží API klíč
uživatele, číst jeho přepisy a shrnutí a přepisy sdílené s uživatelem, pokud
sdílení povoluje export. Je to samostatný tok dat: obsah odchází tam, kde ta
aplikace běží, například k AI asistentovi, kterého uživatel připojil přes MCP.
Proto:

- API je **ve výchozím stavu vypnuté** (Nastavení webu → API) a každý klíč má
  výslovná oprávnění (`read`, `upload`, `automation`, viz
  [níže](#automation-key));
- **zabezpečený režim pro shrnutí čtení blokuje**: takový účet nemůže vytvořit
  klíč `read` ani `automation` a existující klíče `read` a `automation`
  dostanou `403 secure mode`;
- čtení vyžaduje **nedávné přihlášení do webu** (výchozí 30 dní,
  `api_read_sign_in_max_age_days`), takže klíč nepřežije odebrání člověka ze
  SSO o víc než tuto lhůtu;
- ze stejného důvodu se po této lhůtě nepřihlášenému vlastníkovi přeskočí
  odchozí kroky automatizací: e-mail se souhrnem se neodešle a souhrn v režimu
  Cloud selže, nic z toho se později nedoručí; souhrn v režimu Automaticky
  vzniká v lokálním modelu bez upozornění. Obě odmítnutí (i odmítnutý signál webhooku) se počítají do jednoho
  upozornění bez obsahu na každé období bez přihlášení; pokud se tento jediný e-mail nepodaří doručit, znovu se neodesílá. Upozornění o dokončení bez obsahu
  (`email_notification`) obsahuje jen odkazy;
- každé čtení i hledání se zapisuje do auditu (`API Read`, `API Search`)
  s identifikátory, prefixem klíče a u sdílených přepisů s id sdílení. Text,
  shrnutí ani hledaný výraz se do auditního logu nikdy nezapisují; u hledání se
  uchovává jen délka výrazu;
- které exportní formáty existují, určuje administrátor a označení AI
  (`ai_disclosure`) putuje s obsahem.

## Webhooky { #webhooks }

Krok automatizace **Zavolat webhook** (vypnutý, dokud administrátor nezaškrtne
kanál `webhook` a nevyplní povolené hostitele) pošle signál na hostitele z tohoto
seznamu, typicky Make, Zapier nebo Power Automate. Co odchází:

- **že přepis uživatele existuje a kdy byl dokončen**: signál nese
  identifikátory (přepis, souhrn, automatizace, běh, doručení), relativní cesty
  API, časy a příznak neúplného přepisu. Žádný text, souhrn, název souboru,
  název automatizace ani šablony, ani adresu serveru;
- nic dalšího samo neodchází: obsah zůstává na serveru, dokud si ho scénář
  uživatele nepřečte přes API vlastním klíčem uživatele, a pak platí pravidla
  [API](#api) (zabezpečený režim, stáří přihlášení, audit);
- signál jde jen na povoleného hostitele, přes HTTPS s kontrolou certifikátu,
  jen na veřejné adresy, pokud není zapnuté `automation_webhook_allow_private`;
  odchozí krok se zastaví u vlastníka, který se nepřihlásil během
  `api_read_sign_in_max_age_days`, stejně jako e-mail se souhrnem.

Adresa cíle často obsahuje přístupový údaj cizí služby (cesta a parametry)
a podpisový klíč dokládá původ signálu, proto se obojí ukládá zašifrované klíčem
odvozeným ze `SECRET_KEY` a nikdy se nezapisuje do auditního logu,
`steps_snapshot` ani do logů; uživatel adresu vidí jen při zadání a klíč jednou.
Změna `SECRET_KEY` znepřístupní všechny cíle (je nutné je vytvořit znovu).
Záznamy o doručení obsahují jen stav a mažou se 30 dní po skončení 7denní lhůty
k vyzvednutí.

### Kam se dostane uniklý klíč `automation` { #automation-key }

Scénář, který signál přijme, čte data klíčem `automation` (oprávnění **Číst
přepisy oznámené webhookem**). Ve výchozím stavu takové klíče vytváří jen
administrátor a předává je; uživatelé si je vytvářejí sami, jen když je zapnuté
`automation_keys_self_service`, a nikdy v zabezpečeném režimu pro shrnutí
([Uživatelé → API klíče](users.md#api-klice)). Klíč je uložen v cizí službě,
počítejte proto s tím, že může uniknout. Kdo ho drží, dostane se:

- **nejvýše na 7 dní po každém signálu** k detailu a obsahu vlastních přepisů
  vlastníka, které signál oznámil, bez ohledu na to, kterému cíli byly oznámeny;
- **jen se znalostí id přepisu**: klíč neumí vypisovat ani hledat, nahrávat ani
  číst úlohy; sdílené přepisy, dočasné poznámky a přepisy jiných uživatelů
  vracejí `404`, stejně jako id, které neexistuje. Přes MCP nečte nic;
- k **aktuálnímu** záznamu, ne ke zmrazené kopii: detail ukazuje název, štítky,
  mluvčí a poslední shrnutí tak, jak jsou v okamžiku dotazu, obsah aktuální
  revizi.

Zabezpečený režim pro shrnutí a `api_read_sign_in_max_age_days` klíč zastaví
stejně jako klíč `read`; stejně tak deaktivace účtu vlastníka. Smazání cíle nebo
automatizace už otevřená okna neukončí.

- **Jeden klíč:** uživatel ho zruší v **Nastavení → API klíče**, nebo
  v administraci (API Keys) zrušíte zaškrtnutí **Is active**.
- **Všechny klíče `automation` najednou:** odškrtněte kanál `webhook`
  v [Nastavení webu → Automatizace](site-settings.md#automations) (stejně
  funguje vyprázdnění seznamu povolených hostitelů nebo vypnutí
  `automations_enabled`). Od dalšího požadavku každý takový klíč dostane na
  detailu a obsahu přepisu `403 automation disabled` a zastaví se i kroky
  s webhookem. `/api/v1/me` a `/api/v1/openapi.json` odpovídají dál; žádný
  obsah přepisů nenesou. Odebrání jednoho
  hostitele, když jiní na seznamu zůstanou, klíče nezastaví. Vypnutí API zastaví
  všechny klíče.

**Zbývající výjimka (úlohy zařízení).** Klíč `upload` čte na
`/api/v1/jobs/<id>` výsledek (přepis a případné shrnutí) nahrávek nahraných
právě tímto klíčem. Zabezpečený režim pro shrnutí, stáří přihlášení ani vypínač
výše se na něj nevztahují; nedostane se k ničemu, co klíč sám nenahrál. Zastaví
se zrušením klíče, deaktivací účtu nebo vypnutím API.

## Retence a mazání

- Administrátoři nastavují výchozí a maximální dobu uchování souborů a přepisů
  a dobu uchování shrnutí. Výchozí hodnota není strop: uživatel si může
  nastavit delší dobu, než je výchozí, pokud není nastaveno maximum pro celý
  web nebo pro daného uživatele. Viz
  [Jak se retence určuje](site-settings.md#jak-se-retence-urcuje).
- Denní úloha maže soubory, přepisy a shrnutí, kterým doba uchování vypršela,
  a do auditního logu zapisuje, co smazala.
- Uživatel může smazat nahrávku a ponechat přepis, nechat zvuk smazat
  automaticky po přepisu, nebo smazat vše.
- Smazání odstraní soubor z disku a řádky z databáze. Nezasahuje do vašich
  záloh a neprovádí bezpečné přepsání bloků na disku.
- Záznamy auditního logu se mažou po nastavitelné době (výchozí 730 dní). Text
  přepisů a shrnutí se do auditního logu nikdy nekopíruje.
- Historie úprav přepisu obsahuje dřívější i nové znění každé úpravy. Ukládá
  se s přepisem, maže se s ním (i retencí) a není součástí auditního logu;
  administrace vypisuje, kdo co a kdy upravil, bez textu.

## Síťové požadavky

Odchozí spojení, která navazuje **server**:

| Cíl | Kdy | Jak se mu vyhnout |
|---|---|---|
| Hugging Face (`huggingface.co`) | Stahování modelů Whisper, pyannote, Parakeet, Canary a Qwen3; zavaděč Whisperu může navíc při použití modelu kontrolovat aktualizace | Stáhněte modely jednou a potom nastavte `WHISPER_LOCAL_FILES_ONLY=True`. Až budou všechny modely na místě, můžete v `.env` nastavit také `HF_HUB_OFFLINE=1` |
| GitHub (`github.com`) | První použití lokálního živého přepisu stáhne přes `torch.hub` kód modelu Silero VAD | Stažený kód se uloží do `DATA_DIR/torch_cache`; potom už spojení není potřeba |
| Váš server Ollama | Shrnutí | Pro shrnutí nezbytné |
| Váš SMTP server | E-maily | Nenastavujte SMTP |
| Poskytovatel identity (`OIDC_ISSUER`, u Entra ID `login.microsoftonline.com`) | Přihlášení přes SSO: konfigurační dokument, podpisové klíče, výměna kódu za token | Nenastavujte SSO |
| Microsoft (`login.microsoftonline.com`, `graph.microsoft.com`) | Odkazy SharePointu omezené na organizaci | Nenastavujte SharePoint |
| URL zadané uživateli | „Nahrávání z URL“ | Soukromé a interní adresy se ve výchozím nastavení odmítají |
| Cloudoví poskytovatelé | Pouze na cloudové cestě popsané výše | Nenastavujte klíče poskytovatelů |

**Prohlížeč** každého uživatele načítá čtyři front-endové knihovny a písma
z veřejných CDN: Tailwind CSS (`cdn.tailwindcss.com`), HTMX, Alpine.js
a wavesurfer.js (`unpkg.com`) a Google Fonts. Žádný obsah nahrávek ani přepisů
se tam neposílá, tyto služby ale vidí IP adresu uživatele a rozhraní bez
přístupu k nim nefunguje. Přibalení těchto souborů k aplikaci je v plánu (viz
[roadmapa](https://github.com/michaelkalus/InkScriptio/blob/main/ROADMAP.md)).

Samotné InkScriptio nemá žádnou telemetrii a nehlásí projektu údaje
o používání. Některé knihovny třetích stran mají vlastní volitelnou telemetrii
(například klient Hugging Face); tu vypnete nastavením
`HF_HUB_DISABLE_TELEMETRY=1` v `.env`.

## Bezpečnostní opatření v aplikaci

- Kontrola vlastnictví každého objektu pro každého uživatele, pokrytá
  negativními testy
- Omezení počtu požadavků u přihlášení, nahrávání souborů a ověřování API
- Content Security Policy s nonce, zabezpečené cookies, HSTS a ochrana proti
  clickjackingu při `DEBUG=False`
- Nahrané soubory se kontrolují podle obsahu, nikoli podle přípony, a webový
  server je nikdy neservíruje přímo
- API klíče se ukládají pouze jako hashe
- Auditní log přihlášení, nahrání, mazání, shrnutí a administrátorských akcí
- Aplikace se odmítne spustit se zástupným tajným klíčem

Známá omezení a způsob hlášení zranitelností popisuje
[SECURITY.md](https://github.com/michaelkalus/InkScriptio/blob/main/SECURITY.md).

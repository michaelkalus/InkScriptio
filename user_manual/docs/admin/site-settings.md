# Site Settings

**Site Settings** je jediná stránka v administraci Django (`/admin/` → **Site

![Stránka Site Settings v administraci](../assets/screenshots/admin-site-settings.png)
Settings**), kde se mění nastavení za běhu aplikace. Záznam existuje právě
jeden; nelze ho přidat ani smazat. Změny platí hned po uložení, bez restartu.

Nastavení, které se čte jen při startu kontejnerů (tajné klíče, databáze, cesty
k modelům, API klíče poskytovatelů, SMTP, přístupové údaje SSO), je v souboru
`.env`; viz [Konfigurace](configuration.md).

Oddíly níže odpovídají skupinám na stránce a používají popisky tak, jak je
administrace zobrazuje. Administrace je česky i anglicky; jazyk přepnete
v nabídce účtu vlevo dole a volba se uloží do profilu stejně jako v aplikaci.
Nadpisy oddílů uvádějí český popisek a v závorce anglický; pole jsou v tabulkách
označena interním názvem, který je v obou jazycích stejný.

## Výchozí hodnoty pro nové uživatele (Default Values for New Users) { #default-values-for-new-users }

Použije se vždy, když si uživatel nezvolil vlastní hodnotu v **Nastavení**.

| Pole | Výchozí | Význam |
|---|---|---|
| `default_model` | `base` | Model předvybraný ve formuláři pro nahrání. Zvolte model, který je nainstalovaný a povolený. |
| `default_strategy` | Local Secure | Strategie zpracování předvybraná ve formuláři. Uživatel v secure mode dostane vždy lokální strategii. |
| `default_retention_files_days` | prázdné | Počet dní, po které se uchovává nahrávka, když si uživatel nic nenastavil. Prázdné znamená nikdy nemazat. |
| `default_retention_transcriptions_days` | prázdné | Totéž pro přepisy. |

Výchozí retence **není** limit. Viz
[Organization-wide Limits](#organization-wide-limits).

## Povolené modely (Enabled Models) { #enabled-models }

Pole `enabled_local_models` a `enabled_cloud_models` určují, které modely se
nabízejí ve formuláři pro nahrání. Vestavěné modely jsou zobrazené jako
zaškrtávací políčka; do textového pole pod nimi lze zapsat další klíče modelů
oddělené čárkou.

- **Nic nezaškrtnuto znamená, že se nabízejí všechny modely**, ne žádný.
- Zaškrtnutý model stále potřebuje své soubory nebo API klíč. Lokální model,
  jehož soubory chybí, se nabídne a přepis pak selže; zkontrolujte test
  **Whisper Models** v panelu [System Diagnostics](#system-diagnostics).
- Uživatelům v secure mode se cloudové modely nezobrazí bez ohledu na to, co je
  tu zaškrtnuto.

## Jazyky přepisu (Transcription Languages) { #transcription-languages }

Pole `enabled_transcription_languages` určuje, které jazyky si uživatel může
zvolit při spuštění přepisu: ve formuláři pro nahrání, na stránce Soubory,
u živého nahrávání i přes API. Ve výchozím stavu je zaškrtnutá čeština
a angličtina.

- **Nic nezaškrtnuto znamená, že se nabízejí všechny jazyky**, ne žádný.
- Ne každý model umí každý jazyk. Kombinaci, kterou model nepodporuje, aplikace
  odmítne se zprávou. Tabulka je na stránce [Jazyky přepisu](languages.md).

## Limity pro celou organizaci (Organization-wide Limits) { #organization-wide-limits }

| Pole | Výchozí | Význam |
|---|---|---|
| `max_retention_files_days` | prázdné | Nejdelší retence souborů, jakou může kterýkoli uživatel mít. Prázdné znamená bez limitu. |
| `max_retention_transcriptions_days` | prázdné | Totéž pro přepisy. |
| Summary retention days (`default_retention_summaries_days`) | prázdné | AI shrnutí starší než tento počet dní se mažou, a to všem uživatelům. Prázdné znamená, že shrnutí žije stejně dlouho jako přepis. Shrnutí se vždy smaže spolu se svým přepisem. |
| `audit_retention_days` | 730 | Starší auditní záznamy se mažou a ze stejně starých statistik využití se odstraní názvy souborů. Prázdné znamená uchovávat navždy. |

### Jak se retence určuje

Existují tři úrovně a výchozí hodnota není strop:

1. **Výchozí hodnota organizace** (`default_retention_*_days`): použije se,
   když uživatel nechal pole prázdné.
2. **Maximum organizace** (`max_retention_*_days`): nejdelší doba, jakou může
   kdokoli mít.
3. **Maximum pro uživatele** (`max_retention_*_days` ve skupině **Admin
   Controls** na stránce uživatele): přísnější limit pro jeden účet. Viz
   [Uživatelé](users.md#admin-controls).

Pro uživatele platí jeho vlastní hodnota, nebo výchozí hodnota organizace,
pokud si žádnou nenastavil, zkrácená na nižší z obou maxim.

!!! warning "Výchozí hodnota bez maxima nikoho neomezuje"
    S výchozí hodnotou 60 dní a bez maxima si uživatel může v nastavení zadat
    3650 dní a platí to. Má-li být doba závazná, nastavte **maximum**. Stačí
    nastavit jen maximum: je-li výchozí hodnota prázdná nebo vyšší než maximum,
    použije se maximum.

Mazání běží jednou denně; viz
[Plánované úlohy](operations.md#planovane-ulohy).

## Dělení na části (Chunking Configuration) { #chunking-configuration }

| Pole | Výchozí | Význam |
|---|---|---|
| `chunk_duration_minutes` | 10 | Dlouhé nahrávky se pro lokální přepis dělí na části této délky. Kratší části potřebují méně paměti GPU. |
| `chunk_overlap_seconds` | 5 | Překryv sousedních částí, aby se slova na hranici neuřízla. |
| `note_retention_hours` | 24 | Jak dlouho se uchovává dočasná poznámka nahraná přes API (`POST /api/v1/recordings` s `meta.ephemeral: true`), než se odstraní. Kontrola běží každou hodinu. |

## AI sumarizace (Ollama) { #ai-summarization-ollama }

| Pole | Výchozí | Význam |
|---|---|---|
| `ollama_base_url` | `http://localhost:11434` | Adresa serveru Ollama. |
| `ollama_model` | `qwen3-8b-120k` | Model používaný pro shrnutí. |
| `ollama_model_large` | prázdné | Model s větším kontextovým oknem, který se použije automaticky pro dlouhé přepisy. Prázdné znamená vždy použít `ollama_model`. |
| `enabled_summary_providers` | prázdné | Současná verze toto pole nečte. Cloudová shrnutí řídí přepínač **Cloud Summarization Enabled** níže. |

!!! note "`.env` tyto hodnoty jen předvyplní"
    Hodnoty `OLLAMA_BASE_URL`, `OLLAMA_MODEL` a `OLLAMA_MODEL_LARGE` z `.env`
    se sem zkopírují jednou, při prvním vytvoření záznamu Site Settings. Potom
    aplikace čte hodnoty z této stránky. Když později přesunete Ollamu na jinou
    adresu, změňte ji zde.

Velký model se zvolí, když je přepis delší než zhruba 45 000 odhadovaných
tokenů (délka textu dělená 2,5). Viz
[Shrnutí přes Ollamu](configuration.md#shrnuti-pres-ollamu).

## Cloudová sumarizace (Anthropic) { #cloud-summarization-anthropic }

| Pole | Výchozí | Význam |
|---|---|---|
| Cloud Summarization Enabled | vypnuto | Umožní uživatelům zvolit pro shrnutí Claude. Potřebuje také `ANTHROPIC_API_KEY` v `.env`. |
| Anthropic Model | `claude-haiku-4-5-20251001` | Název modelu posílaný do API Anthropic. |

Samotný API klíč se zde neukládá; čte se jen z `.env`. Uživatelé v secure mode
pro sumarizaci cloudovou volbu nikdy neuvidí.

## Zabezpečení (Security) { #security }

Secure mode vypíná cloudové zpracování. Má dva nezávislé přepínače:

| Pole | Účinek po zapnutí |
|---|---|
| `secure_mode_transcription` | Cloudové modely pro přepis jsou skryté a odmítnuté pro všechny. |
| `secure_mode_summarization` | Cloudová shrnutí jsou skrytá a odmítnutá pro všechny. |
| Secure Mode (přepis + sumarizace) | Zkratka, která nastaví oba přepínače výše najednou. Ukládají se jen ty dva přepínače. |

- **Na superuživatele se secure mode nevztahuje**, ani celoplošný, ani
  nastavený pro účet. Pokud na secure mode spoléháte, nepoužívejte
  superuživatelský účet pro běžnou práci.
- Secure mode pro jeden účet se nastavuje na stránce uživatele; viz
  [Uživatelé](users.md#admin-controls). Uživatel si ho může zapnout i sám
  a nikdy nemůže vypnout to, co vynutil administrátor.

## Živý přepis (Live Transcription) { #live-transcription }

| Pole | Výchozí | Význam |
|---|---|---|
| `live_streaming_enabled` | zapnuto | Zapíná nebo vypíná živý přepis pro všechny. |
| `max_concurrent_live_sessions` | 3 | Nejvyšší počet živých relací, které mohou běžet současně napříč všemi uživateli. Další relace je odmítnuta. |
| `enabled_live_local_models` | prázdné | Lokální modely nabízené pro živý přepis. Streamovat umí jen `large-v3`, `turbo` a `whisperx-large-v3`. Prázdné znamená všechny povolené lokální modely, které to umí. Model musí být povolený i v `enabled_local_models`, jinak se nenabídne a administrace to u něj napíše. `large-v3` a `whisperx-large-v3` používají živě stejný model, uživatel proto vidí jednu položku. |
| `enabled_live_cloud_models` | prázdné | Cloudové modely nabízené pro živý přepis. Streamovat umí jen `deepgram-nova3`, který musí být povolený i v `enabled_cloud_models`. |

Každý uživatel může mít v jednu chvíli jednu živou relaci, nezávisle na limitu
organizace. Lokální živý přepis běží v kontejneru `web`, proto GPU potřebuje
i tento kontejner.

## E-mailová oznámení (Email Notifications) { #email-notifications }

| Pole | Výchozí | Význam |
|---|---|---|
| `email_notifications_enabled` | vypnuto | Globální vypínač veškeré pošty: uvítací zprávy, odkazy na nastavení hesla i zprávy o dokončeném přepisu. Vypnuto znamená, že se neposílá nic. |
| `sso_admin_notification_enabled` | zapnuto | Pošle všem superuživatelům e-mail, když přes SSO vznikne nový účet. |

Pošta potřebuje také `EMAIL_HOST` a další hodnoty SMTP v `.env`; viz
[E-mail](configuration.md#e-mail). Doručování vyzkoušejte testem **SMTP Email**
v panelu [System Diagnostics](#system-diagnostics).

## Automations

Uživatelské automatizace (**Nastavení → Automatizace**): po dokončení přepisu
vytvoří souhrn a mohou ho poslat e-mailem vlastníkovi. Popis pro uživatele je na
stránce [Automatizace](../user/automations.md).

| Pole | Výchozí | Význam |
|---|---|---|
| `automations_enabled` | vypnuto | Hlavní vypínač. Vypnuto znamená, že automatizace neběží a uživatelé je nemohou vytvářet, upravovat ani zapínat; smazat je mohou. |
| `automation_external_channels` | prázdné | Kanály, kterými smí automatizace posílat obsah ven. K dispozici jsou `email` (**E-mail se souhrnem**) a `email_notification` (**E-mailové upozornění (bez obsahu)**: krátká zpráva s odkazy, bez textu, názvů souboru, automatizace i šablony). Dosavadní kanál `email` funguje dál. Prázdný seznam znamená, že automatizace nesmí odeslat žádný obsah; souhrny vytvářet mohou. Výjimka: upozornění o přeskočených krocích (viz níže) je servisní zpráva na vlastní adresu vlastníka a tímto seznamem se neřídí. |
| `automation_summaries_per_hour` | 20 | Kolik souhrnů smí automatizace jednoho uživatele vytvořit za hodinu. E-maily se do limitu nepočítají. |
| `automation_webhook_allowed_hosts` | prázdné | Hostitelé, na které smí krok **Zavolat webhook** posílat, jeden na řádek: přesný hostitel (`hook.eu2.make.com`) nebo zástupný znak na začátku (`*.logic.azure.com`: libovolná subdoména, nikdy samotná doména). Jen ASCII (IDN zadejte jako punycode); bez schématu, cesty, portu, IP adresy a tečky na konci. Webhooky fungují, jen když je zaškrtnutý kanál `webhook` (**Webhook (jen signál)**) **a** tento seznam není prázdný. |
| `automation_webhook_allow_private` | vypnuto | Vypnuto: webhook jde jen na veřejné adresy; povolený hostitel, který vede na interní adresu, se odmítne. Zapnuto: povolení hostitelé smějí být interní (například vlastní n8n v lokální síti). |

Odeslání e-mailem navíc vyžaduje zapnuté `email_notifications_enabled` a funkční
SMTP (viz [Email Notifications](#email-notifications)). E-mail jde vždy jen na
adresu z profilu vlastníka automatizace.

Odchozí kroky (e-mail se souhrnem, signál webhooku) a cloudové souhrny spuštěné automatizací
navíc závisí na `api_read_sign_in_max_age_days` (sekce API): když se vlastník
nepřihlásil do webu v tomto limitu, e-mail se souhrnem se neodešle (a nikdy se
neodešle později), souhrn v režimu Cloud selže (a později se nevytvoří) a souhrn
v režimu Automaticky vznikne v lokálním modelu, nic se nepřeskočí a upozornění
nepřijde; kontrola se opakuje těsně před odesláním textu. Za e-mail se souhrnem a za
odmítnutý cloudový souhrn dostane vlastník dohromady jedno upozornění bez obsahu na každé období bez přihlášení (událost auditu
`AUTOMATION_SKIP_NOTICE`), pokud je zapnuté `email_notifications_enabled` a
funguje pošta. Upozornění se posílá nejvýše jednou za období bez přihlášení; pokud se tento jediný e-mail nepodaří doručit, znovu se neodesílá. V režimu Automaticky se lokální model volí při spuštění kroku; cloudový souhrn, který už byl zařazen do fronty, když limit uplynul, selže při odeslání a počítá se do upozornění. E-mailové upozornění (`email_notification`) se tím neblokuje.

**Webhooky.** Krok webhooku pošle signál bez obsahu (identifikátory, relativní
cesty API, časy) na cíl, který uživatel přidal v **Nastavení → Webhookové
cíle**; scénář uživatele si pak data přečte přes API vlastním klíčem uživatele
(API musí být zapnuté, viz [API](#api)). Před každým jednotlivým pokusem
aplikace znovu zkontroluje kanál, seznam povolených hostitelů, stáří přihlášení
vlastníka, cíl a pravidla adresy; hostitele přeloží jen jednou, interní adresy
odmítne, pokud není zapnuté `automation_webhook_allow_private`, nenásleduje
přesměrování a nečte tělo odpovědi. Nejvýše 3 pokusy po 10 sekundách. Odškrtnutí
kanálu nebo odebrání hostitele zastaví hned další pokus a nic nesmaže; kroky
uživatelů selhávají s pevným důvodem, dokud se znovu nepovolí. Odškrtnutí
kanálu, vyprázdnění seznamu hostitelů nebo vypnutí `automations_enabled` také
hned zastaví všechny API klíče `automation`: čtení přepisu (detail a obsah)
vrací `403 automation disabled`, `/api/v1/me` a `/api/v1/openapi.json` ale
odpovídají dál, aby scénář poznal, jaký klíč drží. Odebrání jednoho hostitele,
když jiní na seznamu zůstanou, klíče nezastaví. Adresa cíle (její
cesta a parametry jsou přístupovým údajem cizí služby) i podpisový klíč se
ukládají zašifrované klíčem odvozeným ze `SECRET_KEY`; adresa se po zadání už
nikdy nezobrazí, jen název hostitele. **Po změně `SECRET_KEY` nelze cíle
dešifrovat:** jejich kroky i testy selžou s hlášením *Cíl je potřeba vytvořit
znovu.* a uživatelé je musí smazat a přidat znovu (jejich scénáře potřebují nový
podpisový klíč). Každý uživatel může mít 10 cílů a poslat 5 testovacích signálů
za minutu. Záznamy o doručení (jen stav, žádný obsah) se mažou 30 dní po konci
lhůty k vyzvednutí. Události auditu: `AUTOMATION_EXTERNAL_SEND` s `channel:
webhook` a hostitelem jako `destination`, `WEBHOOK_ENDPOINT_CREATED`,
`_DELETED`, `_TESTED` (identifikátory, hostitel, stav; nikdy cesta, parametry ani
klíč).

Pro souhrny z automatizací platí stejná pravidla jako pro ruční: secure mode
i vypnutá cloudová sumarizace se uplatní i zde. Každé spuštění a každé odeslání
mimo systém se zapisuje do auditu (události `AUTOMATION_*`); záznam o odeslání
vzniká ještě před samotným odesláním. Výjimkou je upozornění o přeskočených
krocích: je to servisní zpráva na vlastní adresu vlastníka, seznam kanálů se na
ně nevztahuje a do auditu (`AUTOMATION_SKIP_NOTICE`) se zapisuje až po odeslání.
Druhou výjimkou je testovací signál webhooku (**Poslat test** na stránce cílů):
do auditu (`WEBHOOK_ENDPOINT_TESTED`) se zapisuje až po odeslání a nevzniká k němu
záznam o doručení ani lhůta k vyzvednutí. Audit obsahuje jen identifikátory a názvy,
nikdy text přepisu nebo souhrnu.

## Sdílení (Sharing) { #sharing }

Sdílení přepisů mezi uživateli stejné organizace. Ve výchozím stavu je vypnuté
a aplikace se chová jako dosud: každý vidí jen své přepisy.

| Pole | Význam |
|------|--------|
| `sharing_enabled` | Zapíná sdílení. Po vypnutí přestanou platit i existující sdílení (záznamy zůstávají a po zapnutí platí znovu) |
| `sharing_max_role` | Nejvyšší role, kterou lze udělit: *Čtenář*, *Editor* (výchozí) nebo *Správce* (smí přepis sdílet dál a spravovat sdílení ostatních). Snížení platí i pro už existující sdílení |
| `sharing_recipient_lookup` | *Jen přesná e-mailová adresa* (výchozí): uživatel musí znát celou adresu a aplikace neprozradí, kdo v ní má účet. *Napovídat při psaní*: nabídka aktivních účtů organizace podle jména nebo adresy |

| `sharing_org_links_enabled` | Vlastník smí vytvořit **odkaz pro organizaci**: přepis otevře každý přihlášený uživatel téže organizace, který odkaz má. Výchozí: vypnuto. Po vypnutí přestanou fungovat i existující odkazy |
| `sharing_org_link_max_role` | Nejvyšší role, kterou odkaz dává: *Čtenář* (výchozí) nebo *Editor*. Roli Správce odkaz nedává nikdy |
| `sharing_groups_enabled` | Vlastník smí sdílet se **skupinou** z adresáře (viz níže). Výchozí: vypnuto. Po vypnutí přestanou platit i existující sdílení se skupinami |
| `sharing_group_max_role` | Nejvyšší role sdílení se skupinou: *Čtenář* (výchozí) nebo *Editor* |
| `sharing_default_expiry_days` | Datum konce předvyplněné u nového sdílení (dny ode dneška). Prázdné = nic se nepředvyplňuje |
| `sharing_max_expiry_days` | Nejdelší doba sdílení. Uplatní se při vytvoření a změně sdílení; dříve vytvořená sdílení nezkracuje |
| `sharing_default_allow_export` | U nového sdílení je předem zaškrtnuto „Smí exportovat“. Výchozí: vypnuto |
| `sharing_email_notifications` | Příjemci nového sdílení se pošle e-mail (jméno sdílejícího a odkaz do aplikace, bez názvu a textu). Vyžaduje zapnutá e-mailová oznámení a posílá se jen uživatelům, kteří je mají zapnutá ve svém nastavení. Výchozí: vypnuto |

Odkaz pro organizaci: adresa obsahuje náhodný token (256 bitů), v databázi je
jen jeho otisk SHA-256 a vlastníkovi se adresa zobrazí jednou. Token je v části
adresy za znakem `#`, kterou prohlížeč serveru neposílá; neobjeví se proto
v logu přístupů, v hlavičce Referer ani v adrese přihlašovací stránky. Odkaz sám
nic nezpřístupní – je potřeba přihlášení účtem téže organizace a potvrzení
tlačítkem; každé první otevření se zapíše do auditního logu (`Share Link Opened`) a u sdílení
v administraci je vidět, kdo odkaz otevřel. Přepis má nejvýše jeden platný
odkaz. Odpověď na neplatný, vypršelý i cizí odkaz je stejná (404).

Export příjemcem (je-li u sdílení povolen) používá stejné generátory jako
export vlastníka, takže nese stejné označení AI a řídí se stejným seznamem
povolených formátů. Je-li označení přepisu zapnuté, příjemce nedostane formát
SRT, který ho nést nemůže. Každý takový export je v auditním logu (`Shared
Transcription Exported`).

### Přehled sdílení

Všechna sdílení na instalaci jsou v administraci pod **Sdílení**: přepis,
vlastník, s kým (kolega, skupina, odkaz), role, konec platnosti. Filtr **Stav**
zobrazí jen trvající, vypršelá nebo ukončená sdílení (trvající sdílení může
být přesto pozastavené, například po deaktivaci účtu vlastníka); sdílení zde lze ukončit,
ne vytvořit. Vlastník má vlastní přehled v seznamu svých přepisů (štítek
*sdíleno* a filtr *Sdílení*).

### Skupiny pro sdílení

![Skupiny pro sdílení v administraci](../assets/screenshots/admin-sharing-groups.png)

Skupiny, se kterými lze sdílet, zapisuje správce v administraci pod **Skupiny
pro sdílení**: organizace, název zobrazený uživatelům a identifikátor skupiny
u poskytovatele identity (u Entra ID *Object ID* skupiny). Uživatelům se
nabízejí jen skupiny jejich organizace.

- Členství aplikace nespravuje. Bere ho z claimu `groups`, který poskytovatel
  pošle při přihlášení přes SSO, a ukládá u SSO identity účtu. Změna členství
  se proto projeví až po dalším přihlášení uživatele; lokální účty ve
  skupinách nejsou.
- Entra ID claim `groups` neposílá, pokud je uživatel členem příliš mnoha
  skupin (přibližně nad 200). Takový uživatel pak pro aplikaci není v žádné
  skupině. V registraci aplikace proto nastavte vydávání jen skupin
  přiřazených aplikaci.
- Má-li účet víc SSO identit, platí skupiny té, kterou se přihlásil naposledy.
- Identifikátor skupiny a organizaci nelze po založení měnit – existující
  sdílení by se tím otevřela jiným lidem. Pro jinou skupinu založte nový
  záznam.
- Smazáním skupiny v administraci zanikají sdílení s ní.

### Převod vlastnictví

![Potvrzení převodu vlastnictví](../assets/screenshots/admin-transfer-ownership.png)

Když vlastník odchází, jeho sdílení jsou po deaktivaci účtu pozastavena.
Superuživatel může přepisy převést na jiný aktivní účet:

- **Uživatelé** → zaškrtnout jednoho uživatele → akce *Převést všechny přepisy
  vybraného uživatele na jiného vlastníka*, nebo
- **Přepisy** → zaškrtnout přepisy → akce *Převést vybrané přepisy na jiného
  vlastníka*.

V dalším kroku zvolíte nového vlastníka. Platí:

- Přepis se převádí spolu s nahrávkou a s ostatními přepisy téže nahrávky.
  Shrnutí a historie úprav zůstávají u přepisu, štítky dostane nový vlastník
  podle názvu.
- Od převodu platí **uchování dat nového vlastníka**. Má-li kratší dobu,
  mohou být starší přepisy při příštím úklidu smazány.
- Sdílení zůstávají, pokud jsou oba vlastníci ve stejné organizaci; jinak
  končí. Sdílení, které měl nový vlastník, končí (je teď vlastníkem).
- Na místě zůstávají přepisy, které se právě zpracovávají (včetně stahování
  z adresy a opakování části přepisu) nebo nad kterými běží automatizace
  (a s nimi celá jejich nahrávka), poznámky ze zařízení a soubory bez přepisu.
  Zůstává i nahrávka, ke které má přepis ještě někdo třetí, a s ní její
  přepisy. Statistiky využití zůstávají u původního účtu.
- Každý převedený přepis je v auditním logu (`Transcription Ownership
  Transferred`: kdo, od koho, komu).

Kdo se sdílení účastní:

- Jen účty, které mají v profilu **organizaci** (Uživatelé → profil). Účty SSO
  ji dostávají při přihlášení, lokálním ji nastavuje správce. Vlastník
  i příjemce musí být ve stejné organizaci.
- **Demo účet** (Demo Access) se sdílení neúčastní nikdy, ani jako příjemce.
- Deaktivace účtu příjemce jeho přijatá sdílení natrvalo ukončí. Sdílení
  deaktivovaného vlastníka jsou pozastavena, dokud není účet znovu aktivní
  nebo dokud přepisy nepřevedete na jiného vlastníka.

Přehled všech sdílení je v administraci pod **Sdílení** (jen pro čtení, akce
*Ukončit vybraná sdílení*). Události sdílení a přístupy příjemců jsou
v auditním logu (`Share Created`, `Share Revoked`, `Shared Transcription
Opened`…), vždy bez textu přepisu. Role a co která smí popisuje
[uživatelská příručka](../user/sharing.md).

## API { #api }

| Pole | Výchozí | Význam |
|---|---|---|
| `api_enabled` | vypnuto | Hlavní vypínač API (`/api/v1/`). Dokud je vypnutý, všechna volání vracejí `403 api disabled`, i s platným klíčem, a uživatelé v Nastavení vidí, že je API vypnuté. Migrace ho zapne, pokud při aktualizaci existuje aktivní klíč s aktivním vlastníkem (zařízení po upgradu nepřestanou fungovat). |
| `api_read_sign_in_max_age_days` | 30 | Klíč s oprávněním `read` nebo `automation` funguje, jen pokud se jeho vlastník během této doby přihlásil do webu; jinak čtení vrací `403 sign in again`. Člověk odebraný ze skupiny v SSO se už nepřihlásí, takže po této lhůtě přestane číst i přes API, i když jeho účet zůstal aktivní. Prázdné = bez omezení. Nahrávání (`upload`) se to netýká. |
| `mcp_enabled` | vypnuto | Zapne koncový bod MCP (`/mcp`), přes který AI asistenti s osobními API klíči vypisují, hledají a čtou přepisy (jen čtení). Vyžaduje zapnuté API; jinak server odpoví `403 mcp disabled`. Instalaci lze ověřit skriptem `scripts/mcp_conformance.py` (oficiální klient MCP pro Python, klíč se předává v proměnné prostředí `INK_API_KEY`). Prostý `http://` v místní síti posílá klíč nešifrovaně, preferujte HTTPS; soukromá certifikační autorita musí být důvěryhodná na straně klienta. Za vlastní reverzní proxy omezte tělo požadavku na `/mcp` na 64 kB (v nginx `client_max_body_size 64k;`, přiložený `docker/nginx.conf` to dělá) a nastavte, aby proxy hlavičku `X-Forwarded-Host` přepisovala, ne předávala od klienta (aplikace jí v produkci věří). Viz [AI asistenti (MCP)](../user/mcp.md). |
| `automation_keys_self_service` | vypnuto | **Uživatelé smějí vytvářet klíče pro automatizace.** Vypnuto: klíče s oprávněním `automation` (čtení jen přepisů, které oznámil webhook) vytváří jen administrátor v administraci a předá je (viz [Uživatelé → API klíče](users.md#api-klice)). Zapnuto: uživatelé si je vytvoří v **Nastavení → API klíče**, kromě uživatelů v zabezpečeném režimu pro souhrny. Server to kontroluje při odeslání formuláře, nejen při jeho zobrazení. Pozdější vypnutí ponechá existující klíče funkční; pokud chcete, deaktivujte je v administraci. |

Čtecí API (oprávnění `read`) posílá obsah přepisů a shrnutí ven k aplikaci, která
klíč drží, například k AI asistentovi. Proto ho blokuje zabezpečený režim pro
shrnutí. Viz [Soukromí a tok dat](privacy-and-data-flow.md#api).

Klíč `automation` čte jen detail a obsah vlastních přepisů svého vlastníka,
které oznámil signál webhooku, po dobu 7 dní od signálu; vypisovat ani hledat
neumí. Funguje jen tehdy, když je zapnuté `automations_enabled`, zaškrtnutý
kanál `webhook` a seznam povolených hostitelů není prázdný; jinak čtení přepisu
(detail a obsah) takovým klíčem vrátí `403 automation disabled`. `/api/v1/me`
a `/api/v1/openapi.json` odpovídají dál; žádný obsah přepisů nevracejí.
Zabezpečený režim pro shrnutí
a `api_read_sign_in_max_age_days` pro něj platí stejně jako pro klíč `read`.

## SSO (OpenID Connect) { #sso }

| Pole | Výchozí | Význam |
|---|---|---|
| `sso_enabled` | vypnuto | Zobrazí na přihlašovací stránce tlačítko SSO a povolí serveru přihlášení přes SSO přijímat. |
| `sso_provider_name` | Microsoft | Text na tlačítku: „Sign in with …“. |
| `sso_auto_create_users` | zapnuto | Při prvním přihlášení přes SSO vytvoří účet. Je-li vypnuto, přihlásí se jen ti, kdo už mají účet navázaný na svou identitu, nebo účet, u kterého správce navázání povolil (`sso_link_allowed`). |
| `sso_allowed_group_ids` (Povolené skupiny) | prázdné | Skupiny nebo role, které se smějí přihlásit, jako seznam JSON, přesně tak, jak je poskytovatel posílá (Entra ID: Object ID skupiny, Keycloak a AD FS: název skupiny), bez mezer na začátku a na konci. **Prázdný seznam povoluje každého, kdo se u poskytovatele přihlásí.** |
| `sso_allowed_email_domains` (Povolené e-mailové domény) | prázdné | Domény e-mailových adres, které se smějí přihlásit, oddělené čárkou (`example.com, example.org`); jen přesná shoda a jen domény ze znaků ASCII. Prázdné = bez omezení. **Pro Google povinné.** |

Skupiny i domény se kontrolují při každém přihlášení přes SSO a při každé
tiché kontrole relace, nejen při vytvoření účtu. Pokud zapnete `sso_enabled`
a v `.env` chybí `OIDC_ISSUER`, `OIDC_CLIENT_ID` nebo `OIDC_CLIENT_SECRET`
(u Entra ID proměnné `AZURE_SSO_*`), stránka po uložení zobrazí varování
a tlačítko se neobjeví; stejně varuje u Googlu bez povolené domény. Postup
nastavení je v kapitole [Jednotné přihlášení (SSO)](sso.md).

## Demo přístup (Demo Access) { #demo-access }

Demo odkaz přihlásí návštěvníka na omezenou dobu jako jeden zvolený účet, bez
hesla. Hodí se, když chcete aplikaci někomu ukázat a nezakládat mu účet.

| Pole | Výchozí | Význam |
|---|---|---|
| `demo_user` | prázdné | Účet, pod kterým se návštěvníci přihlašují. Prázdné demo odkazy vypíná. |
| `demo_link_default_days` | 7 | Platnost nabízená při generování odkazu. |

Vytvoření odkazu:

1. Založte pro demo běžný účet (bez oprávnění staff) a na jeho stránce zapněte
   oba **vynucené** přepínače secure mode, aby návštěvníci nemohli posílat data
   cloudovým poskytovatelům. Viz [Uživatelé](users.md#admin-controls).
2. Zvolte ho jako `demo_user` a uložte.
3. V panelu **Demo Link Generator** nahoře na stránce nastavte **Expiration
   (days)** (1 až 365) a klikněte na **Generate New Link**. Odkaz si
   zkopírujte; má tvar `https://<vase-domena>/demo/<token>/`.

Co je dobré vědět:

- **V jednu chvíli platí jen jeden odkaz.** Vygenerováním nového odkazu
  přestane platit předchozí. Tlačítko **Revoke** zneplatní aktuální odkaz, aniž
  by vznikl nový.
- Všichni, kdo odkaz mají, pracují ve stejném účtu a vidí stejné soubory
  a přepisy. Nedávejte tam skutečná data.
- Odkaz přestane fungovat, když vyprší, když je odvolán, když se `demo_user`
  změní nebo deaktivuje a když se změní `SECRET_KEY`.
- Otevírání demo odkazů je omezeno na 5 pokusů za minutu z jedné IP adresy.
  Úspěšné i neúspěšné pokusy se zapisují do auditu jako `Demo Login`
  a `Demo Login Failed`.

## Panely na stránce

Vedle formuláře jsou na stránce Site Settings tři nástroje. Jsou dostupné
superuživatelům.

### Celery workery a fronty (Celery Workers & Queues) { #celery-workers-queues }

Živý pohled na zpracování na pozadí, obnovuje se každých 10 sekund:

- **Workers**: které workery jsou připojené.
- **Queues**: kolik úloh čeká v jednotlivých frontách.
- **Active Transcriptions**: úlohy, které právě běží.

Když tu některý worker chybí, úlohy pro jeho frontu zůstávají čekat. Viz
[Služby a fronty](operations.md#sluzby-a-fronty).

### Diagnostika systému (System Diagnostics) { #system-diagnostics }

Každý test ověří jednu závislost a výsledek vypíše na stránce. Všechny kromě
testu pošty se spustí automaticky při otevření stránky.

| Test | Co ověřuje |
|---|---|
| SMTP Email | Pošle zkušební zprávu na adresu vašeho vlastního účtu. Spouští se ručně. |
| Ollama (AI Summarization) | Server Ollama odpovídá a nastavený model existuje. |
| OpenAI API, Anthropic Claude, Google Cloud STT, ElevenLabs STT, Deepgram STT | Klíč nebo přístupové údaje poskytovatele jsou nastavené; některé testy se navíc k poskytovateli připojí. Poskytovatel, kterého nepoužíváte, ohlásí, že není nastavený. |
| Redis / Celery | Broker je dostupný a workery odpovídají. |
| Whisper Models | Které soubory lokálních modelů jsou přítomné. |
| SSO (OpenID Connect) | Údaje poskytovatele v `.env` jsou nastavené, konfigurační dokument poskytovatele je dostupný a platný, JWKS obsahuje podpisové klíče, uložené povolené skupiny a domény nejsou poškozené a zda je SSO zde zapnuté. Viz [Diagnostika](sso.md#diagnostika). |

### Přehled využití (Usage Report) { #usage-report }

![Usage Report](../assets/screenshots/admin-usage-report.png)

**Usage Report** (tlačítko na stránce, také v postranním menu administrace;
adresa `/admin/core/sitesettings/usage-report/`) shrnuje přepisy a shrnutí za
období **All Time**, **This Year**, **This Quarter** nebo **This Month**:

- součty: počet přepisů, dokončené a neúspěšné, délka zvuku a doba zpracování;
- totéž rozdělené **By Strategy**, **By Model** a **By User**, u každého
  uživatele s počtem lokálních a cloudových přepisů;
- shrnutí **By Provider** (počet, tokeny, doba generování) a podle uživatelů.

Přehled počítá délku zvuku a tokeny, ne peníze. Započítává i nahrávky, které
byly mezitím smazány, protože čte samostatný záznam o využití. Názvy souborů
se v něm po uplynutí `audit_retention_days` vymažou.

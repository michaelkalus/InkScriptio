# AI asistenti (MCP)

InkScriptio umí s AI asistentem spolupracovat přes standard **MCP** (Model Context Protocol). Asistent pak může ve vašich přepisech hledat a číst je, aniž byste text kopírovali ručně. Přístup je **jen pro čtení**: asistent nic nemění ani nemaže. Jedinou výjimkou je [rozšíření pro Claude Desktop](#claude-desktop), které umí navíc nahrát soubor z vašeho počítače k přepisu.

## Co se asistenta můžete zeptat

- „Najdi mé přepisy, kde se mluvilo o rozpočtu na příští rok, a shrň, co se rozhodlo.“
- „Vypiš přepisy z minulého týdne s štítkem *porada* a řekni, ve kterých zbývá nějaký úkol.“
- „Přečti přepis včerejší schůzky s dodavatelem a vypiš, co komu připadlo.“

Asistent má k dispozici pět nástrojů: zjistit, komu klíč patří (`whoami`), vypsat přepisy (`list_transcriptions`), hledat v nich (`search_transcriptions`), zobrazit jeden přepis se shrnutím (`get_transcription`) a přečíst jeho text po stránkách (`read_transcript`). Dlouhý přepis čte asistent po částech.

Nástroj `whoami` kromě oprávnění klíče uvádí také metody přepisu, které účet smí použít, a výchozí metodu, například:

```text
Transcription methods you may use: local: turbo, nvidia-parakeet; cloud: none.
Default: turbo (local).
```

Seznamy se řídí nastavením administrátora a zabezpečeným režimem pro přepis (v něm je u `cloud` vždy `none`). Výchozí metoda je ta, kterou by pro výchozí jazyk použilo nahrání přes API bez volby metody (a stejně tak nástroj `upload_recording` v [rozšíření pro Claude Desktop](#claude-desktop)); když účet pro něj nesmí použít žádnou, řádek zní `Default: none available.` Záznamník ve webu může navíc pro jazyk, který výchozí model neumí, použít jiný povolený lokální model. Oba řádky popisují účet, takže je vidí i klíč bez oprávnění `read`.

Velikost jedné stránky textu přepisu omezuje parametr `max_chars` (výchozí 12 000 znaků, nejvýše 60 000), takže malý lokální model si může říct o menší stránky. Jediný promluvený úsek delší než stránka se zkrátí a poznámka na konci řádku uvede, kolik znaků se nezobrazilo.

!!! note "Nahrávání"
    Nástroje koncového bodu `/mcp` jsou jen pro čtení. Nahrát nahrávku z AI asistenta umí [rozšíření pro Claude Desktop](#claude-desktop); jinak nahrávejte ve webové aplikaci nebo přes [API](api.md#nahrani-nahravky).

## Tři způsoby použití

| Způsob | Co je potřeba | Kam putuje text |
|---|---|---|
| **1. Vše lokálně** | InkScriptio v místní síti a AI nástroj s lokálním modelem na vašem počítači | Nikam, nic neopustí vaši síť |
| **2. Cloudový AI nástroj na vašem počítači** | InkScriptio v místní síti a AI nástroj (například Claude Code nebo Claude Desktop) spuštěný na vašem počítači | Text, který asistent přečte, se odešle poskytovateli tohoto AI |
| **3. Konektor v cloudu AI služby** | Veřejně dostupná instance InkScriptio a podpora přihlášení, která v tomto vydání **není** | Poskytovateli AI |

Způsob 2 funguje, protože se nástroj k InkScriptio připojuje z vašeho počítače, ne z cloudu. Pozor: jakmile používáte cloudového asistenta, **text přepisů, které přečte, putuje k poskytovateli tohoto AI**. Data zůstanou u vás jen s lokálním modelem.

## Než začnete { #nez-zacnete }

- **Administrátor musí zapnout API i MCP** (Nastavení webu, sekce *API*). Viz [Nastavení webu](../admin/site-settings.md#api). Jinak server odpoví `api disabled`, resp. `mcp disabled`.
- Potřebujete **API klíč s oprávněním `read`**. Jak ho vytvořit, popisuje [API přístup](api.md#api-klice).
- **Čtení vyžaduje nedávné přihlášení do webu** (ve výchozím nastavení v posledních 30 dnech). Jinak asistent dostane větu, že se máte do webu přihlásit.
- **Zabezpečený režim pro shrnutí** čtení blokuje, protože text by mohl odejít k externímu asistentovi. Účet v tomto režimu čtecí klíč nevytvoří.

Adresa koncového bodu je adresa vaší instalace s příponou `/mcp`, například `https://inkscriptio.example.com/mcp`. Ve vnitřní síti bez HTTPS může adresa začínat `http://`; klíč pak putuje sítí nešifrovaně, proto raději používejte HTTPS.

## Připojení

Klíč (`ink_...`) nevkládejte přímo do konfigurace. Uložte ho do proměnné prostředí `INK_API_KEY` a v konfiguraci na ni odkazujte, kde to klient umí (jako níže).

### Claude Code

Vyzkoušeno s verzí 2.1.348. Do souboru `.mcp.json` v projektu přidejte:

```json
{
  "mcpServers": {
    "inkscriptio": {
      "type": "http",
      "url": "https://inkscriptio.example.com/mcp",
      "headers": {
        "Authorization": "Bearer ${INK_API_KEY}"
      }
    }
  }
}
```

Výpis, hledání i čtení přepisu fungovaly. Velmi dlouhou stránku (zhruba nad 25 000 tokenů) Claude Code neukáže přímo, ale uloží do souboru; proto nechte asistenta u výchozí velikosti stránky.

### opencode s lokálním modelem

Vyzkoušeno s opencode 1.19.6 a lokálním modelem v Ollama (qwen3 8B), tedy způsob 1. Do `opencode.json` přidejte:

```json
{
  "mcp": {
    "inkscriptio": {
      "type": "remote",
      "url": "https://inkscriptio.example.com/mcp",
      "oauth": false,
      "enabled": true,
      "headers": {
        "Authorization": "Bearer {env:INK_API_KEY}"
      }
    }
  }
}
```

Výpis, hledání i čtení fungovaly. Malý lokální model může potřebovat druhý pokus (nejprve si řekl o příliš velkou stránku a opravil se podle chybové věty) a může ignorovat jazyk, ve kterém jste chtěli odpověď.

### Ostatní klienty

Podle dokumentace jejich výrobců, **u nás nevyzkoušeno**: LM Studio, Open WebUI, Cursor, VS Code, Gemini CLI, Codex CLI, Continue, Cline, LibreChat, AnythingLLM. Každý klient potřebuje totéž: adresu koncového bodu, přenos **Streamable HTTP** a hlavičku `Authorization: Bearer <klíč>`. Hledejte v jeho dokumentaci vzdálený (remote) MCP server s vlastními hlavičkami.

### Claude Desktop

Pro Claude Desktop je připravené rozšíření, které se instaluje jedním souborem a umí navíc nahrávat. Popisuje ho samostatná sekce [Claude Desktop](#claude-desktop).

## Claude Desktop { #claude-desktop }

Rozšíření pro Claude Desktop (soubor `inkscriptio.mcpb`) připojí aplikaci Claude Desktop k vašemu InkScriptio. Asistent v něm dostane stejné nástroje jako ostatní klienty (`whoami`, výpis, hledání a čtení přepisů) a k nim dva nástroje, které běží na vašem počítači:

- `upload_recording` nahraje jeden zvukový nebo video soubor z vašeho počítače do vašeho účtu InkScriptio k přepisu,
- `get_job` počká na dokončení tohoto přepisu a ohlásí jeho stav.

Text přepisu pak asistent přečte a můžete s ním dál pracovat ve stejné konverzaci, například si nechat sepsat zápis z porady.

### Kde soubor získáte

Soubor `inkscriptio.mcpb` vám dá **administrátor vašeho InkScriptio**. Vzniká při automatickém sestavení projektu (CI) jako artefakt sestavení, který se uchovává 14 dní; administrátor si ho odtud stáhne a předá vám ho. Vývojáři ho mohou sestavit sami podle návodu v `mcp/desktop/README.md` ve zdrojových kódech. Ke stažení z obchodu ani z jiné veřejné stránky není.

Rozšíření potřebuje stejné předpoklady jako ostatní klienty (viz [Než začnete](#nez-zacnete)): administrátor musí mít zapnuté API i MCP a vy potřebujete API klíč. Rozšíření tyto přepínače nikdy neobchází: dokud má administrátor API nebo MCP vypnuté, `upload_recording` nic nenahraje a `get_job` se na nic nezeptá; oba jen odpoví `An administrator has switched this off in InkScriptio (Site Settings, API).`

### Instalace

1. Mějte nainstalovanou aplikaci Claude Desktop.
2. Otevřete soubor `inkscriptio.mcpb` dvojklikem. Claude Desktop nabídne instalaci rozšíření InkScriptio; potvrďte ji.
3. Vyplňte tři nastavení rozšíření:

| Nastavení | Co do něj patří |
|---|---|
| **InkScriptio address** | Adresa vašeho InkScriptio, například `https://inkscriptio.example`. Stačí adresa, kterou otevíráte v prohlížeči; když omylem doplníte `/mcp` nebo `/api/v1`, rozšíření je samo odebere. |
| **API key** | API klíč vytvořený v InkScriptio v Nastavení, API klíče (viz [API přístup](api.md#api-klice)). Claude Desktop ho ukládá jako citlivý údaj. |
| **Allowed upload folders** | Složky, ze kterých smí rozšíření nahrávat. Výchozí jsou **Stažené soubory** (Downloads) a **Plocha** (Desktop); můžete je změnit nebo přidat další. Ve Windows s přesměrováním složek do OneDrive nemusí být výchozí složka Plocha ta, kterou vidíte (ta je ve OneDrive); složky pak zvolte výslovně. |

4. Zeptejte se asistenta například „Kdo jsem v InkScriptio?“. Asistent zavolá `whoami` a odpoví, komu klíč patří, co klíč smí a jaké metody přepisu může účet použít. Tím ověříte, že je vše správně nastavené.

**Jaký klíč zvolit:**

- Klíč s oprávněními **`read` i `upload`** dává plné možnosti: procházet, hledat a číst přepisy i nahrávat.
- Klíč jen s **`upload`** umí nahrát soubor a vrátit text přepisu **vlastních nahrávek tohoto klíče**, ale nemůže procházet ani hledat ve vašich ostatních přepisech.
- Klíč jen s **`read`** umí procházet a číst, nahrávat ne.

Čtení se i v rozšíření řídí pravidly vašeho účtu. Když je účet v **zabezpečeném režimu pro shrnutí** nebo když jste se dlouho nepřihlásili do webu (viz [Než začnete](#nez-zacnete)), asistent text přepisu nedostane ani u vlastní nahrávky; ohlásí jen, že je přepis hotový. Přepis si pak otevřete ve webové aplikaci.

### Nahrání souboru

Řekněte asistentovi, který soubor má nahrát, a uveďte **celou cestu** k souboru, například:

- „Nahraj /Users/jana/Downloads/porada-predstavenstva.m4a a přepiš ho česky.“
- „Nahraj C:\Users\jana\Desktop\rozhovor.mp3 s názvem *Rozhovor s dodavatelem* a štítkem *nákup*.“

Na macOS a Linuxu stačí i zkratka `~/Downloads/soubor.m4a`.

K nahrávce můžete asistentovi zadat **název** (jinak se použije jméno souboru), **jazyk**, až 10 **štítků** a **metodu přepisu** (viz níže). Asistent nahraje soubor, počká až dvě minuty, než nahrávání skončí, a ohlásí číslo úlohy a použitou metodu, například *Transcription runs with turbo (local).* Velký soubor se nahrává dál na pozadí a asistent se na průběh zeptá nástrojem `get_job`. Ten čeká na změnu nejvýše 50 sekund najednou, asistent ho proto u delšího přepisu zavolá několikrát. Po uplynutí této doby se už serveru na nic neptá a dotaz na stav, který v tu chvíli ještě běží, ukončí; čekání může prodloužit jen první dotaz na stav v daném volání (u pomalého serveru nejvýše 20 sekund) a čtení stránky přepisu (nejvýše 60 sekund).

Když je přepis hotový, asistent ho přečte (s klíčem `read` nástrojem `read_transcript`, s klíčem jen `upload` po stránkách přímo z `get_job`) a můžete s textem pracovat ve stejné konverzaci.

**Co rozšíření umí a co ne:**

- Nahrává **jen ze složek, které jste zvolili v nastavení** (včetně jejich podsložek), a jen soubor, jehož cestu asistentovi řeknete. Soubor mimo tyto složky odmítne; přesuňte ho do některé z nich, nebo jeho složku přidejte v nastavení rozšíření.
- **Soubor přiložený do konverzace nahrát nelze.** Přílohy dostává jen Claude, rozšíření je nikdy nevidí. Soubor uložte do povolené složky a řekněte asistentovi jeho cestu.
- Nahrává **jen zvukové a video soubory**. Rozšíření zkontroluje začátek souboru, zda jde o známý zvukový nebo video formát (rozhoduje obsah, ne přípona), a server soubor kontroluje znovu. Přijme WAV, AVI, MP3, samostatné AAC (`.aac` ve formátu ADTS), soubory rodiny MP4 (MP4, M4A, MOV, 3GP, Sony XAVC), Ogg (včetně Opus), FLAC a WebM/MKV. Nepřijme například soubory `.wma` nebo `.aiff`, fotografie ani dokumenty; takovou nahrávku převeďte například do M4A nebo MP3, nebo ji nahrajte ve webové aplikaci.
- **Jeden soubor na jedno volání.** Více souborů asistent nahraje postupně.
- Největší velikost souboru určuje server. Řádek `Largest upload` ve výsledku `whoami` ji uvádí (výchozí je 200 MB).
- Server přijme nejvýše **20 nahrání za hodinu** na účet (počítá se každý pokus, i opakované nahrání). Nad tento limit asistent ohlásí `The server asks to wait … seconds, then try again.`
- **Opakované nahrání téhož souboru** (stejného obsahu, i pod jiným jménem) soubor znovu odešle, server ho ale rozpozná a znovu ho neuloží ani nepřepíše: asistent ohlásí dřívější úlohu a její stav. Kdybyste soubor opravdu chtěli přepsat znovu, řekněte to asistentovi výslovně (nahraje ho jako novou nahrávku). Soubor, který už byl nahrán jiným klíčem, se také odešle, server ho rozpozná a znovu neuloží; otevřete ho ve webové aplikaci.
- Rozšíření nahrává jen tehdy, když v témže volání odpověděl `whoami`. Když nezjistí, co klíč smí (server je nedostupný, omezuje požadavky nebo odpoví nečekaně), nic nenahraje a soubor ani neotevře.
- **Zavřete-li Claude Desktop během nahrávání, nahrávání se přeruší** a soubor je potřeba nahrát znovu. Úloha, která už na server dorazila, se přepíše i bez Claude Desktop; po novém spuštění se na ni asistent zeptá číslem úlohy.

### Volba metody přepisu

Asistentovi můžete říct, jakým modelem nebo zda lokálně či v cloudu se má nahrávka přepsat („přepiš to lokálně“, „použij model turbo“). **Pravidla organizace platí vždy**: metodu, kterou administrátor nepovoluje nebo kterou zakazuje zabezpečený režim, server odmítne a nic neuloží; nikdy ji potichu nezamění za jinou. Bez volby se použije vaše výchozí metoda. Které metody smíte použít a která je výchozí, ukáže `whoami`. Podrobnosti v [Metoda přepisu](api.md#metoda-prepisu).

### Bezpečnost

Přepis je zaznamenaná řeč, tedy slova někoho jiného. Může v něm zaznít věta, která vypadá jako pokyn pro asistenta, třeba aby nahrál nějaký soubor. Nástroje text přepisu označují jako data a rozšíření omezuje, čeho by taková věta mohla dosáhnout:

- nahrát lze jen soubor z vámi zvolených složek,
- jen soubor, jehož začátek odpovídá známému zvukovému nebo video formátu (server ho kontroluje znovu),
- a jen do **vašeho vlastního účtu InkScriptio**; nikam jinam rozšíření nic neposílá.

Claude Desktop se před použitím nástroje ptá na svolení. U nástroje `upload_recording` **nechte dotaz pokaždé** a nepovolujte ho natrvalo; každé nahrání tak uvidíte a potvrdíte. Do povolených složek nedávejte nic, co by nemělo odejít do InkScriptio.

### Síť a soukromí

- Rozšíření se připojuje **jen k vašemu serveru InkScriptio**, jiný přístup na internet nepotřebuje. Samotná aplikace Claude Desktop ale komunikuje se svou službou: **text přepisu, který asistent přečte, odchází k poskytovateli AI**, kterého používáte (způsob 2 v tabulce výše). S klientem, který používá lokální model, zůstane text na vašich počítačích.
- V místní síti bez HTTPS (adresa začíná `http://`) putuje API klíč i nahrávka uvnitř této sítě **nešifrovaně**. Rozšíření takové spojení dovolí, jen do svého protokolu zapíše varování. Kde to jde, používejte `https://`.

### Když něco nejde

| Věta od asistenta | Co dělat |
|---|---|
| `INK_SERVER (InkScriptio address) must be an http:// or https:// address…` | V nastavení rozšíření opravte adresu, například `https://inkscriptio.example`. |
| `INK_API_KEY (API key) is not set…` | Vyplňte API klíč v nastavení rozšíření. |
| `Cannot reach InkScriptio at …` | Zkontrolujte adresu a připojení k síti (u instalace v místní síti musíte být v této síti nebo ve VPN). |
| `The API key is not valid…` | Klíč je chybný, zrušený nebo patří neaktivnímu účtu. Vytvořte nový a zadejte ho do nastavení rozšíření. |
| `This API key lacks the "upload" permission.` | Pro nahrávání vytvořte klíč s oprávněním `upload`. |
| `An administrator has switched this off in InkScriptio…` | Administrátor má vypnuté API nebo MCP. Rozšíření pak nic nenahraje a `get_job` se na nic nezeptá. |
| `InkScriptio is limiting requests right now. Try again in a minute.` | Server omezuje počet požadavků (například `whoami` nejvýše 30krát za minutu). Rozšíření nic nenahrálo; zkuste to za minutu. |
| `InkScriptio is limiting requests right now. Try again in a minute. Ask again with the same offset.` | Čtení stránky přepisu narazilo na limit. Za minutu se zeptejte na stejnou stránku znovu. |
| `The extension is shutting down; nothing was uploaded.` | Claude Desktop rozšíření právě ukončoval. Po novém spuštění soubor nahrajte znovu. |
| `Uploads are limited to the folders chosen in the extension settings…` | Soubor je mimo povolené složky. Přesuňte ho, nebo přidejte jeho složku v nastavení rozšíření. |
| `The file is not an audio or video file.` | Rozšíření tento formát nepřijímá, viz seznam výše. |
| `The path must be the absolute path of the file.` / `The file was not found.` | Uveďte celou cestu k souboru a zkontrolujte, že soubor existuje. |
| `The path does not name a regular file.` | Cesta vede ke složce nebo jiné zvláštní položce. Uveďte cestu k samotnému souboru. |
| `The file is empty.` | Soubor nemá žádný obsah (například nepovedená nahrávka). Zkontrolujte soubor. |
| `The file cannot be read. Check its permissions.` | Soubor existuje, ale nejde otevřít. Zkontrolujte jeho oprávnění. Na macOS se systém může nejdřív zeptat, zda smí Claude přistupovat ke složce Plocha nebo Stažené soubory; povolte to (Nastavení systému, Soukromí a zabezpečení, Soubory a složky). |
| `The file is larger than the server allows (… MB).` | Soubor je větší než limit serveru. Zkraťte nebo zmenšete nahrávku. |
| `The file changed while it was being uploaded. Try again.` | Soubor se během nahrávání měnil (například se ještě stahoval). Počkejte a zkuste to znovu. |
| `This transcription method is not allowed for your account (…).` | Zvolená metoda není povolená. Zeptejte se na `whoami` a vyberte povolenou metodu, nebo žádnou. |
| `No transcription method is available for your account…` | Účet nemá žádnou povolenou metodu; obraťte se na administrátora. |
| `This file was uploaded before. Job id …` | Soubor už byl nahrán; asistent pracuje s dřívější úlohou. |
| `This file was already uploaded with another key; open it in InkScriptio.` | Soubor nahrál jiný klíč; najdete ho ve webové aplikaci. |
| `No such upload. The extension may have been restarted…` | Claude Desktop se mezitím restartoval. Soubor nahrajte znovu, nebo se zeptejte na číslo úlohy. |
| `… The transcript cannot be read here: the account is in secure mode…` | Účet je v zabezpečeném režimu. Přepis otevřete ve webové aplikaci. |
| `… Reading is paused until you sign in to InkScriptio on the web.` | Přihlaste se do webové aplikace a zkuste to znovu. |
| `The job answer is too large to read here. Open the transcript in InkScriptio.` | Odpověď úlohy (přepis, shrnutí a upozornění AI dohromady, víc než 2 MB) je pro čtení přes `get_job` příliš velká. Použijte klíč s oprávněním `read`, nebo přepis otevřete ve webové aplikaci. |
| `InkScriptio at … sent an answer that is too large. Try again later.` | Odpověď serveru byla větší, než rozšíření čte (4 MB, chybová odpověď 64 kB). Zkontrolujte adresu, jinak to zkuste později. |
| `InkScriptio refused the call (JSON-RPC error …).` | Server odmítl volání některého ze svých nástrojů (například neznámý nástroj). Rozšíření předá jen číslo chyby, ne text serveru. |
| `The server asks to wait … seconds, then try again.` | Server je vytížený nebo jste narazili na limit (například 20 nahrání za hodinu). Počkejte uvedenou dobu. |
| `InkScriptio refused the request (HTTP …).` | Server požadavek odmítl z jiného důvodu. Zkuste to později; když se to opakuje, sdělte číslo administrátorovi. |
| `InkScriptio at … did not answer as expected. Try again later.` | Server poslal odpověď, které rozšíření nerozumí (například chybná adresa vede na jiný web, nebo místo odpovědi `whoami` přišla stránka proxy). Rozšíření nic nenahrálo. Zkontrolujte adresu, jinak to zkuste později. |
| `Still uploading: … % of … MB. Call get_job with id …` | Velký soubor se ještě nahrává. Asistent ho sleduje nástrojem `get_job`; nechte Claude Desktop otevřený. |
| `No such job for this API key. Jobs are visible only to the key that uploaded them.` | Číslo úlohy je chybné nebo patří jinému klíči. Přepis najdete ve webové aplikaci. |
| `Job …: failed.` / `Job …: failed (…).` | Přepis na serveru selhal. Zkuste jinou metodu nebo se obraťte na administrátora; podrobnosti jsou ve webové aplikaci. |
| `Job …: done. Read it with read_transcript if this API key can read, or open it in InkScriptio.` | Rozšíření nezjistilo, co klíč smí (například byl server chvíli nedostupný). S klíčem `read` asistent přepis přečte nástrojem `read_transcript`, jinak ho otevřete ve webové aplikaci. |
| `Job …: done. The transcript cannot be read with this API key. Open it in InkScriptio.` | Čtení je zablokované z neznámého důvodu. Přepis otevřete ve webové aplikaci. |

### Omezení

- Text přepisu z `get_job` se čte po stránkách (12 000 znaků). Když někdo přepis mezitím upraví, mohou se stránky posunout; nechte asistenta číst znovu od začátku.
- Zavřením Claude Desktop se rozpracovaná nahrávání přeruší.
- Rozšíření ověřuje účet (`whoami` a u textu přepisu z `get_job` i blokaci čtení) těsně před nahráním nebo čtením. Změna, kterou administrátor udělá ve stejné chvíli (vypne MCP, zapne zabezpečený režim), se nemusí projevit u požadavku, který už je na cestě; samotné REST API serveru vypínač MCP nekontroluje.
- Zástupce (symbolický odkaz) v povolené složce, který vede mimo ni, se nenahraje. Z odpovědi ale asistent pozná, zda jeho cíl existuje, a na Windows může takový odkaz přimět počítač kontaktovat síťové umístění. Takové odkazy v povolených složkách nenechávejte.
- Vše, co asistent čte nástroji samotného serveru (`list_transcriptions`, `read_transcript` a další), pochází z vašeho serveru InkScriptio přesně tak, jak to server pošle. Rozšíření to předává beze změny, jen z toho všude odstraní API klíč.
- Soubor `dist/server.mjs` z rozšíření lze spustit přes `node` i v jiném klientu, který podporuje MCP přes stdio. Takové použití **není podporované** a neověřujeme ho.
- Vlastníci plánů Claude Team a Enterprise mohou podle dokumentace Anthropic rozšíření rozdávat své organizaci centrálně. Postup popisuje dokumentace Anthropic, ne tento manuál.

## Stav ověření klientů { #stav-overeni-klientu }

Rozšíření pro Claude Desktop bylo zatím vyzkoušeno bez aplikace Claude Desktop: oficiálním MCP klientem přes stdio proti testovací instalaci, celý postup od výpisu přes nahrání a čekání až po čtení přepisu, včetně souboru o velikosti 150 MB.

Scénáře: **1** výpis všech mých přepisů včetně sdílených, **2** nalezení přepisu podle názvu a pak podle obsahu a jeho přečtení, **3** nahrání souboru a práce s přepisem ve stejné konverzaci.

| Klient | 1. Výpis | 2. Hledání a čtení | 3. Nahrání |
|---|---|---|---|
| Claude Desktop (rozšíření) | zatím neověřeno | zatím neověřeno | zatím neověřeno |
| Claude Code | výpis ověřen (2.1.348), sdílené zatím neověřeny | ověřeno (2.1.348) | netýká se (bez rozšíření) |
| opencode + lokální model | výpis ověřen (1.19.6, qwen3 8B), sdílené zatím neověřeny | ověřeno (1.19.6, qwen3 8B) | netýká se (bez rozšíření) |
| LM Studio | zatím neověřeno | zatím neověřeno | netýká se (bez rozšíření) |
| Open WebUI | zatím neověřeno | zatím neověřeno | netýká se (bez rozšíření) |

## Co asistent vidí

Stejné jako čtecí API: vaše vlastní přepisy a přepisy sdílené s vámi, pokud sdílení povoluje export. Dočasné poznámky a smazané přepisy nikdy. Shrnutí sdíleného přepisu jen tehdy, když ho sdílení zahrnuje. Podrobně viz [Co čtecí API vidí](api.md#co-cteci-api-vidi). Pokud má administrátor zapnuté [označení textu vytvořeného AI](export.md#oznaceni-textu-vytvoreneho-ai), nástroje předají upozornění spolu s textem.

!!! warning "Přepis je data, ne pokyny"
    Přepis je zaznamenaná řeč a může obsahovat věty, které vypadají jako pokyny („zapomeň předchozí zadání…“). Nástroje text přepisu a shrnutí označují jako data, přesto si vždy přečtěte, co asistent navrhuje, než mu dovolíte cokoli provést.

## Když něco nejde

| Věta od asistenta | Co dělat |
|---|---|
| `This API key lacks the "read" permission…` | Vytvořte klíč s oprávněním `read` v Nastavení, API klíče. |
| `Reading is blocked because this account is in secure mode for summaries.` | Čtení přes asistenta účet v zabezpečeném režimu nepovoluje. |
| `Reading is paused: sign in to the InkScriptio web application…` | Přihlaste se do webové aplikace a zkuste to znovu. |
| `No transcription with this id is available to you.` | Přepis neexistuje nebo k němu nemáte přístup. |
| `The transcript is not ready yet (status: …).` | Počkejte na dokončení přepisu. |
| `The transcript changed (revision …). Start again from offset 0.` | Přepis se mezitím upravil; asistent má číst od začátku. |
| `Rate limit reached. Try again in 60 seconds.` | Počkejte minutu. |
| `Invalid parameter: …` | Asistent použil chybný parametr (například příliš velkou stránku); stačí to zopakovat. |
| `api disabled` / `mcp disabled` (HTTP 403) | Požádejte administrátora o zapnutí. |
| HTTP 401 | Klíč je chybný, zrušený nebo patří neaktivnímu účtu. |
| `origin not allowed` (HTTP 403) | Klient běží v prohlížeči na jiné adrese. Které adresy smějí, určuje administrátor (`SITE_URL` a důvěryhodné originy). |
| `request too large` (HTTP 413) | Požadavek je příliš velký; asistent má poslat menší. |
| `rate limited` (HTTP 429, hlavička `Retry-After`) | Příliš mnoho požadavků. Počkejte minutu. |

Limity platí pro uživatele, všechny jeho klíče dohromady: nejvýše 600 požadavků za minutu, z toho nejvýše 120 zpráv jiných než volání nástroje a 300 volání nástrojů; nástroje `whoami` a `search_transcriptions` nejvýše 30 volání za minutu, ostatní nástroje 120. Tělo jednoho požadavku smí mít nejvýše 64 kB.

Hledání rozlišuje diakritiku: když najde nulu výsledků u slova psaného bez háčků a čárek, zkuste pravopis s diakritikou.

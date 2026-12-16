# AI asistenti (MCP)

InkScriptio umí s AI asistentem spolupracovat přes standard **MCP** (Model Context Protocol). Asistent pak může ve vašich přepisech hledat a číst je, aniž byste text kopírovali ručně. Přístup je **jen pro čtení**: asistent nic nemění ani nemaže.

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

Seznamy se řídí nastavením administrátora a zabezpečeným režimem pro přepis (v něm je u `cloud` vždy `none`). Výchozí metoda je ta, kterou by pro výchozí jazyk použilo nahrání přes API bez volby metody (a stejně tak budoucí nástroj pro nahrávání); když účet pro něj nesmí použít žádnou, řádek zní `Default: none available.` Záznamník ve webu může navíc pro jazyk, který výchozí model neumí, použít jiný povolený lokální model. Oba řádky popisují účet, takže je vidí i klíč bez oprávnění `read`.

Velikost jedné stránky textu přepisu omezuje parametr `max_chars` (výchozí 12 000 znaků, nejvýše 60 000), takže malý lokální model si může říct o menší stránky. Jediný promluvený úsek delší než stránka se zkrátí a poznámka na konci řádku uvede, kolik znaků se nezobrazilo.

!!! note "Nahrávání se v této verzi nepodporuje"
    Nahrát nahrávku přes MCP zatím nelze, nástroje jsou jen pro čtení. Nahrávat můžete ve webové aplikaci nebo přes [API](api.md#nahrani-nahravky).

## Tři způsoby použití

| Způsob | Co je potřeba | Kam putuje text |
|---|---|---|
| **1. Vše lokálně** | InkScriptio v místní síti a AI nástroj s lokálním modelem na vašem počítači | Nikam, nic neopustí vaši síť |
| **2. Cloudový AI nástroj na vašem počítači** | InkScriptio v místní síti a AI nástroj (například Claude Code) spuštěný na vašem počítači | Text, který asistent přečte, se odešle poskytovateli tohoto AI |
| **3. Konektor v cloudu AI služby** | Veřejně dostupná instance InkScriptio a podpora přihlášení, která v tomto vydání **není** | Poskytovateli AI |

Způsob 2 funguje, protože se nástroj k InkScriptio připojuje z vašeho počítače, ne z cloudu. Pozor: jakmile používáte cloudového asistenta, **text přepisů, které přečte, putuje k poskytovateli tohoto AI**. Data zůstanou u vás jen s lokálním modelem.

## Než začnete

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

Claude Desktop toto vydání nepokrývá. Připravuje se pro něj rozšíření, které navíc přidá nahrávání souborů.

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

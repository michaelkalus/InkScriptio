# Živé nahrávání <span style="font-size: 0.6em; vertical-align: middle; background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; border-radius: 4px; padding: 2px 8px; font-weight: 600;">Beta</span>

!!! warning "Funkce ve vývoji"
    Živé nahrávání je aktuálně v beta verzi a může se chovat nestandardně. Funkce je aktivně testována a vylepšována. Pokud narazíte na problém, kontaktujte správce systému.

!!! warning "Souhlas s nahráváním"
    Před nahráváním schůzky vždy informujte všechny účastníky a získejte jejich souhlas. Nahrávání bez vědomí zúčastněných je v ČR v rozporu se zákonem (§ 86 občanského zákoníku).

InkScriptio umožňuje nahrávat zvuk přímo z vašeho mikrofonu v prohlížeči. K dispozici jsou dva režimy:

- **Nahrát pouze** — aplikace nahrávku zaznamená a uloží, přepis spustíte ručně po skončení.
- **Živý přepis** — text se zobrazuje průběžně v reálném čase během nahrávání.

![Živé nahrávání](../assets/screenshots/record.png)

## Jak spustit nahrávání

1. V horní liště klikněte na **Nahrávat** (ikona mikrofonu; na telefonu v menu ☰).
2. Povolte prohlížeči přístup k mikrofonu.
3. Vyberte **režim**: Nahrát pouze nebo Živý přepis.
4. Pokud zvolíte Živý přepis, vyberte jazyk a model (doporučujeme **Whisper Large v3** — běží lokálně a je nejpřesnější).
5. Chcete-li zaznamenat i hlas ostatních účastníků online schůzky nebo zvuk přehrávaného videa, zaškrtněte **Zachytit i zvuk schůzky / systému** (viz [Zachycení zvuku schůzky](#zachyceni-zvuku-schuzky) níže).
6. Klikněte na červené tlačítko **Start**.

!!! info "Dostupné modely pro live přepis"
    Živý přepis podporují pouze Whisper Large v3, Whisper Large v3 Turbo a cloudový Deepgram Nova-3. WhisperX používá živě stejný model jako Large v3, proto je v nabídce jen jedna položka **Whisper Large v3**. Modely Qwen3-ASR a Parakeet live přepis nepodporují.

## Zachycení zvuku schůzky

Ve výchozím stavu prohlížeč nahrává **pouze váš mikrofon**. Hlas ostatních účastníků online schůzky ani zvuk přehrávaného videa se do nahrávky (ani do živého přepisu) sám nedostane — reprodukovaný zvuk jde do reproduktorů, ke kterým prohlížeč z bezpečnostních důvodů nemá přístup.

Chcete-li zaznamenat i zvuk schůzky, zaškrtněte před spuštěním přepínač **Zachytit i zvuk schůzky / systému**. Po kliknutí na Start prohlížeč zobrazí druhý dialog pro sdílení obrazovky — vybraný zvuk se pak automaticky smíchá s vaším mikrofonem do jedné nahrávky.

!!! warning "Toto je zásadní omezení prohlížeče"
    Co lze zachytit, určuje operační systém a prohlížeč, nikoli aplikace. Nejde o chybu Inkscriptia — stejné omezení má každá webová aplikace.

### Co funguje na které platformě

| Scénář | Windows (Chrome/Edge) | macOS (Chrome/Edge) | Safari |
|---|---|---|---|
| Schůzka běžící v **záložce prohlížeče** (Teams/Meet ve webu) | ✅ ano | ✅ ano | ❌ ne |
| **Nativní aplikace** Teams / Zoom | ✅ ano (sdílet zvuk systému) | ❌ **nelze** | ❌ ne |
| Zvuk celé obrazovky | ✅ ano | ❌ ne | ❌ ne |

**Postup podle systému:**

- **Windows** — v dialogu sdílení vyberte okno nebo celou obrazovku a zapněte volbu **„Sdílet zvuk systému"**.
- **macOS** — v dialogu vyberte konkrétní **záložku prohlížeče** se schůzkou a zapněte **„Sdílet zvuk záložky"**. macOS neumožňuje aplikacím odposlouchávat zvuk jiných programů, takže nativní aplikaci Teams/Zoom ani celou obrazovku zde zachytit nelze.
- **Safari** — zachycení systémového zvuku nepodporuje. Použijte Chrome nebo Edge.

!!! tip "Nativní Teams/Zoom na macOS"
    Pokud schůzku vedete v nativní aplikaci na Macu, spusťte ji raději ve **webové verzi v záložce prohlížeče**. Plnohodnotné řešení pro nativní aplikace (samostatná desktopová aplikace) je v plánu.

!!! info "Zrušení nebo zdroj bez zvuku"
    Když dialog sdílení zavřete nebo vyberete zdroj bez zvukové stopy, nahrávání se nepřeruší — pokračuje pouze s mikrofonem a zobrazí se upozornění.

## Práce během nahrávání

- **Sledování textu**: Jak mluvíte, text se postupně objevuje na obrazovce.
- **Označování (Flags)**: Pokud slyšíte něco důležitého, klikněte na ikonu praporku. Tím označíte větu, která v tu chvíli zazněla, pro pozdější rychlé vyhledání. Když konečný přepis vzniká znovu z celé nahrávky (například po výpadku spojení), značky se zatím nepřenesou.
- **Pauza**: Nahrávání můžete dočasně přerušit a poté znovu spustit.
- **Výpadek spojení**: Nahrávání pokračuje v prohlížeči a živý text se po obnovení spojení znovu rozběhne. Text z doby výpadku na obrazovce chybí, konečný přepis proto vznikne z celé nahrávky a je hotový o něco později.

!!! note "Když organizace živý přepis zakáže"
    Aplikace během nahrávání průběžně ověřuje, zda nastavení organizace zvolenou metodu stále povoluje (například když administrátor zapne zabezpečený režim nebo model vypne). Pokud ne, živý přepis se okamžitě ukončí a nahrávání pokračuje lokálně v prohlížeči. Kontrola probíhá zhruba každých 10 sekund, takže změna nastavení se projeví nejpozději do té doby (při pozastavení, pokračování nebo zastavení hned). Po dokončení se celá nahrávka přepíše metodou, kterou nastavení povoluje; částečný živý text se nepoužije.

## Dokončení nahrávky

Jakmile skončíte, klikněte na tlačítko **Zastavit**. Aplikace nahrávku uloží a spustí finální zpracování na pozadí:

- **Identifikace mluvčích** (diarizace) probíhá asynchronně po zastavení. V detailu přepisu uvidíte indikátor *"Přiřazuji mluvčí…"*, který zmizí po dokončení — obvykle do několika minut.
- Výsledný přepis je dostupný okamžitě, jména mluvčích se doplní automaticky.

!!! tip "Záloha nahrávky"
    Během nahrávání si můžete stáhnout audio soubor jako lokální zálohu do svého počítače.

!!! warning "Nejdelší nahrávka při přihlášení přes SSO: 8 hodin"
    Pokud se přihlašujete přes jednotné přihlášení (SSO), musí být nahrávka uložena nejpozději asi 8 hodin po otevření stránky nahrávání (administrátor může tuto dobu změnit); počítá se i čas, kdy je stránka otevřená a nenahrává. Stránka nahrávání totiž vaše přihlášení neobnovuje, a po této době ho aplikace ukončí. Delší nahrávka se po zastavení neuloží; stránka vám ji nabídne ke stažení, abyste ji po novém přihlášení mohli nahrát jako soubor. Delší jednání rozdělte na více nahrávek.

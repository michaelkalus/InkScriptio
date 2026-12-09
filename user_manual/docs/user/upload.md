# Nahrávání souborů a spuštění přepisu

InkScriptio rozlišuje dva oddělené pracovní postupy: **nahrání souboru** (bez okamžitého přepisu) a **spuštění nového přepisu** (soubor + přepis dohromady).

!!! warning "Souhlas s nahráváním"
    Před nahráváním schůzky vždy informujte všechny účastníky a získejte jejich souhlas. Nahrávání bez vědomí zúčastněných je v ČR v rozporu se zákonem (§ 86 občanského zákoníku).

---

## Způsob 1: Nový přepis (soubor + přepis najednou)

![Formulář nového přepisu](../assets/screenshots/upload.png)

Tento postup je nejběžnější — nahrajete soubor a rovnou spustíte přepis.

1. Klikněte na tlačítko **+ Nový** v pravém horním rohu a zvolte **Nový přepis**.
2. Vyplňte formulář (viz níže) a klikněte na **Nahrát a přepsat** (nebo **Stáhnout a přepsat** při zadání URL).

### Pole formuláře

**Zdroj souboru** (záložky):

- **Nahrát soubor** — přetáhněte soubor (nebo několik souborů) do pole nebo klikněte pro výběr z disku.
- **Stáhnout z URL** — vložte přímý odkaz na audio/video. Podporovány jsou přímé URL a SharePoint/OneDrive odkazy nastavené jako „Kdokoli s odkazem". Viz [Správa souborů](files.md) pro podrobnosti o SharePoint.

![Formulář — záložka Stáhnout z URL](../assets/screenshots/upload-url-tab.png)

Stahovaný soubor může mít nejvýše **500 MB**; větší soubor aplikace odmítne.

### Více souborů najednou

Vybrat nebo přetáhnout můžete i **několik souborů současně** (nejvýše 10) — typicky několik schůzek z jednoho dne. Pro všechny se použije stejné nastavení (model, jazyk, štítky, smazání po přepisu, upozornění e-mailem) a z každého souboru vznikne samostatný přepis.

- Soubory se odesílají postupně. Každý má vlastní řádek s průběhem a výsledkem.
- Když se některý soubor nepodaří nahrát, ostatní pokračují. U neúspěšného řádku je tlačítko **Zkusit znovu**, které odešle jen tento soubor; při více neúspěšných souborech je k dispozici i **Zkusit vše znovu**. Opakování se nenabídne u souboru, který není audio ani video, a u příliš velkého souboru.
- Soubor větší než **500 MB** aplikace odmítne ještě před odesláním. Složky nahrát nelze — vyberte soubory, které jsou uvnitř.
- Po dokončení vás formulář přesune na seznam přepisů. Pokud se část souborů nenahrála, zůstanete na stránce a dál pokračujete tlačítkem **Pokračovat**.
- Během nahrávání stránku nezavírejte — prohlížeč vás na to upozorní.
- Odkaz ke stažení (URL) lze zadat vždy jen jeden.
- Za hodinu lze nahrát nejvýše 30 souborů; každý soubor se počítá zvlášť.

**Odkazy sdílené jen v organizaci.** Pokud odkaz ze SharePointu nebo OneDrivu není nastaven jako „Kdokoli s odkazem", aplikace zobrazí upozornění **Vyžadováno ověření SharePoint**. Má-li administrátor nastavené propojení s Microsoftem, je v upozornění tlačítko **Přihlásit se přes Microsoft** — po přihlášení se u pole pro URL zobrazí **Připojeno k Microsoftu** (s odkazem **odpojit**) a soubor lze stáhnout pod vaším účtem. Pokud propojení nastavené není, stáhněte soubor ručně a nahrajte ho ze svého počítače.

**Jazyk** — vyberte jazyk nahrávky. Správná volba zlepšuje přesnost přepisu. Nabídku jazyků určuje administrátor (výchozí je čeština a angličtina); ne každý model umí každý jazyk — pokud vybraný model zvolený jazyk nepodporuje, aplikace vás na to upozorní a přepis nespustí. Přehled je na stránce [Modely](models.md).

**Strategie zpracování**:

- **Secure Local** — přepis probíhá na vašem serveru, data nikam neodesílá. Doporučeno pro citlivé nahrávky.
- **Cloud Fast** — přepis odešle nahrávku ke cloudovému poskytovateli (rychlejší, zejména pro dlouhé nahrávky). Zobrazí se pouze pokud administrátor cloudové zpracování povolil a není zapnutý Secure mode. Viz [Bezpečnost a soukromí](privacy.md).

**Model** — závisí na zvolené strategii. Dostupné modely povoluje administrátor. Popis modelů viz [Modely a strategie](models.md).

**Identifikace mluvčích** — pokud vybraný model diarizaci podporuje (např. WhisperX), aplikace automaticky rozdělí text podle mluvčích.

**Smazat soubor po přepisu** *(volitelné)* — originální soubor bude po dokončení přepisu automaticky smazán. Hodí se pokud nepotřebujete archivovat nahrávku.

**Upozornit e-mailem po dokončení** *(volitelné)* — zobrazí se pouze pokud máte nastavenu e-mailovou adresu a administrátor e-mailová upozornění povolil. Výchozí hodnota vychází z vašeho [nastavení profilu](settings.md).

**Štítky** *(volitelné)* — přiřaďte přepisu štítky pro pozdější organizaci a filtrování. Zadejte název a stiskněte Enter nebo čárku. Štítky lze přidat nebo odebrat i dodatečně v detailu přepisu. Viz [Štítky](tags.md).

### Podporované formáty

- **Audio**: MP3, WAV, FLAC, M4A, OGG
- **Video**: MP4, WebM, MOV, AVI

!!! note "Zpracování videa"
    Při nahrání videa aplikace automaticky extrahuje zvukovou stopu a tu přepíše. Samotné video zůstane uloženo v sekci Soubory, pokud nezaškrtnete „Smazat soubor po přepisu".

---

## Způsob 2: Nahrání souboru bez přepisu

Pokud chcete soubor nejdříve uložit a přepis spustit později (nebo vůbec), použijte sekci **Soubory**.

1. Klikněte na **Soubory** v horní navigaci.
2. V horní části stránky je upload zona — soubory lze přidat přetažením nebo přes tlačítko pro výběr, případně zadat URL. I zde můžete vybrat až 10 souborů najednou; po nahrání se seznam souborů obnoví.
3. Soubor se uloží bez spuštění přepisu.
4. Přepis zahájíte kdykoli kliknutím na ikonu **+** u daného souboru.

Viz [Správa souborů](files.md) pro podrobnosti.

---

## Fronta zpracování

Při nahrání souboru se přepis zařadí do fronty. Pokud ve frontě čekají soubory od ostatních uživatelů, zobrazí se nad formulářem informační banner s aktuálním stavem. Podrobnosti o fungování front viz [Fronty zpracování](queues.md).

## Nemusíte čekat u obrazovky

Zpracování dlouhých nahrávek může trvat několik minut. V Inkscriptiu nemusíte mít otevřené okno ani čekat na dokončení:

1. **Zavření prohlížeče** — po nahrání souboru můžete okno zavřít. Zpracování běží na pozadí na serveru.
2. **E-mailová notifikace** — pokud si v [nastavení profilu](settings.md#e-mailove-notifikace) aktivujete upozornění, pošleme vám e-mail v momentě, kdy je přepis hotový. V e-mailu najdete přímý odkaz na výsledek.

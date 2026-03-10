# Nahrávání souborů

Inkscriptio umožňuje nahrávat audio a video soubory různými způsoby, aby byl přepis co nejjednodušší.

## Jak nahrát soubor

V horní navigační liště klikněte na tlačítko **Nahrát** (ikona mraku).

### 1. Přetažení souboru (Drag & Drop)
Můžete jednoduše přetáhnout jeden nebo více souborů přímo do označené oblasti na stránce.

### 2. Výběr z počítače
Kliknutím do označené oblasti se otevře dialogové okno pro výběr souboru z vašeho disku.

### 3. Stažení z internetu (URL)
Do pole **URL** můžete vložit přímý odkaz na soubor. Systém si soubor stáhne sám na pozadí.

**Přímé URL** (např. odkaz na MP3 nebo MP4 soubor) fungují bez dalšího nastavení.

**SharePoint a OneDrive** fungují za podmínky, že odkaz je nastaven jako **Sdílet s kýmkoli (Anyone)**:

1. V SharePointu nebo OneDrivu klikněte na soubor pravým tlačítkem → **Sdílet**.
2. V dialogu nastavte přístup na **Kdokoli s odkazem** (Anyone with the link).
3. Zkopírujte vygenerovaný odkaz a vložte ho do Inkscriptio.

!!! warning "Firemní (organizační) odkaz nefunguje"
    Odkaz sdílený pouze *v rámci organizace* (Organization) vyžaduje speciální konfiguraci Azure AD na straně administrátora. Pokud nahráváte ze SharePointu a stahování selže, ověřte, že odkaz je skutečně nastaven na „Kdokoli".

## Nastavení přepisu

Před spuštěním nahrávání můžete nastavit několik parametrů:

- **Jazyk**: Vyberte jazyk nahrávky (např. Čeština, Angličtina). Správný jazyk zlepšuje přesnost přepisu.
- **Strategie**: **Local** zpracuje nahrávku na vašem serveru (data nikam neodesílá), **Cloud** ji odešle ke cloudovému poskytovateli. Viz [Modely a strategie](models.md).
- **Model**: Výběr závisí na tom, které modely povolil administrátor. Dostupné modely jsou vždy viditelné v rozbalovacím seznamu — popis každého najdete v [Modely a strategie](models.md).
- **Identifikace mluvčích**: Pokud vybraný model diarizaci podporuje (např. WhisperX), aplikace automaticky rozdělí text podle mluvčích.

!!! info "Dostupné modely se liší podle instalace"
    Administrátor může povolit nebo zakázat jednotlivé modely podle potřeb organizace. Pokud model v seznamu nevidíte, není na vašem serveru aktivní.

## Volba modelu: Lokální vs. Cloud

Při nahrávání souboru máte na výběr mezi dvěma hlavními typy zpracování. Každý z nich má své specifické výhody:

### Lokální zpracování (Local)
*   **Bezpečnost**: Data nikdy neopouštějí váš server. Je to ideální volba pro citlivé schůzky a interní data.
*   **Náklady**: Zpracování probíhá na vlastní infrastruktuře bez dalších poplatků externím dodavatelům.
*   **Rychlost**: Je závislá na výkonu vašeho serveru. U velmi dlouhých nahrávek může být pomalejší než v cloudu.

### Cloudové zpracování (Cloud)
*   **Kvalita**: Cloudové modely (např. OpenAI Whisper v3 nebo Deepgram Nova-3) jsou neustále aktualizovány a často nabízí nejvyšší možnou přesnost přepisu i u nekvalitních nahrávek.
*   **Výkon a rychlost**: Cloudoví poskytovatelé disponují obrovským výpočetním výkonem, díky čemuž je přepis i sumarizace hotová v extrémně krátkém čase, bez ohledu na délku souboru.
*   **Dostupnost**: Fronty pro cloudové a lokální zpracování jsou **zcela oddělené**. Pokud je lokální server vytížen, cloudové zpracování na něj nemusí čekat a proběhne okamžitě.

## Nemusíte čekat u obrazovky

Zpracování dlouhých nahrávek může trvat několik minut. V aplikaci Inkscriptio nemusíte mít otevřené okno ani čekat na dokončení:

1.  **Zavření prohlížeče**: Po nahrání souboru můžete okno zavřít nebo aplikaci opustit. Zpracování běží na pozadí na serveru.
2.  **E-mailové notifikace**: Pokud si v [nastavení profilu](settings.md#e-mailove-notifikace) aktivujete upozornění, pošleme vám e-mail v momentě, kdy je přepis hotový. V e-mailu najdete i přímý odkaz na výsledek.

## Podporované formáty

Inkscriptio si poradí s většinou běžných formátů:
- **Audio**: MP3, WAV, FLAC, M4A, OGG
- **Video**: MP4, WebM, MOV, AVI

!!! note "Zpracování videa"
    Při nahrání video souboru aplikace automaticky extrahuje zvukovou stopu a tu následně přepíše. Samotné video nezůstává uloženo, pokud nenastavíte jinak.

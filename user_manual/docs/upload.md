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

- **Jazyk**: Vyberte, v jakém jazyce je nahrávka (např. Čeština, Angličtina).
- **Model**: Vyberte si úroveň přesnosti. Obecně platí:
    - **Tiny/Base**: Velmi rychlé, vhodné pro kvalitní nahrávky.
    - **Medium/Large**: Pomalejší, ale mnohem přesnější i v horších podmínkách.
    - **WhisperX**: Doporučeno pro identifikaci mluvčích.
- **Identifikace mluvčích**: Pokud použijete podporovaný model (např. WhisperX), aplikace automaticky rozdělí text podle toho, kdo právě mluví.

## Podporované formáty

Inkscriptio si poradí s většinou běžných formátů:
- **Audio**: MP3, WAV, FLAC, M4A, OGG
- **Video**: MP4, WebM, MOV, AVI

!!! note "Zpracování videa"
    Při nahrání video souboru aplikace automaticky extrahuje zvukovou stopu a tu následně přepíše. Samotné video nezůstává uloženo, pokud nenastavíte jinak.

# Export a sdílení

Dokončené přepisy a shrnutí lze exportovat do různých formátů pro archivaci, sdílení nebo další zpracování.

## Jak exportovat přepis

1. Otevřete detail přepisu.
2. Klikněte na tlačítko **Exportovat** vpravo v záhlaví.
3. Zvolte formát.
4. Soubor se okamžitě stáhne do vašeho počítače.

Pokud přepis obsahuje segmenty označené vlaječkou, je v nabídce exportu zaškrtávací políčko **Zvýraznit označené** (ve výchozím stavu zapnuté). Označené segmenty se pak v exportu do **PDF** a **DOCX** zvýrazní; na export do TXT nemá volba vliv.

## Dostupné formáty

### TXT — prostý text
Jednoduchý textový soubor s přepisem. Vhodný pro vložení do jiných dokumentů nebo dalšího zpracování.

### PDF — dokument
Formátovaný dokument vhodný pro archivaci nebo sdílení. Obsahuje název souboru, datum přepisu a text se segmenty.

### DOCX — Word dokument
Editovatelný dokument pro Microsoft Word nebo LibreOffice. Vhodný pokud chcete přepis dále upravovat nebo doplnit.

### SRT — titulky
Titulky s časovými značkami pro přehrávače videa a střihové programy. Řečník je uveden na začátku titulku (`SPEAKER_00: text`).

### VTT — webové titulky
Titulky WebVTT pro webové přehrávače (HTML5 video). Řečník je zapsán jako `<v SPEAKER_00>`.

!!! info "Nabídka formátů"
    Které formáty se v nabídce zobrazí, určuje administrátor. Pokud některý formát nevidíte, je v nastavení webu vypnutý.

## Branding footer

Exportované dokumenty obsahují na konci malou poznámku *Vygenerováno pomocí InkScriptio* s adresou vašeho serveru. Tuto poznámku nelze v základní konfiguraci vypnout.

!!! info
    Footer se nezobrazuje, pokud administrátor nenastavil URL serveru (`SITE_URL`).

## Export shrnutí

Shrnutí se exportují tlačítkem **Exportovat** u souhrnu v záložce **Souhrn** v detailu přepisu — dostupné jsou TXT, PDF a DOCX (titulkové formáty u shrnutí nedávají smysl), pokud je administrátor nevypnul.

## Označení textu vytvořeného AI

Podle nařízení EU o umělé inteligenci (AI Act, čl. 50) má být text vytvořený AI označen viditelně i ve strojově čitelné podobě. InkScriptio proto do exportů doplňuje větu, kterou nastavuje administrátor — ve výchozím stavu „Shrnutí vytvořila AI" u shrnutí. Administrátor může stejné označení zapnout i pro přepisy.

- **Viditelně:** věta je pod nadpisem dokumentu (TXT, PDF, DOCX) a na prvním řádku textu zkopírovaného tlačítkem **Kopírovat do schránky** (záložka **Celý text**), volbou **Kopírovat text** v nabídce **Další akce** (⋯) nebo tlačítkem **Kopírovat** u souhrnu.
- **Strojově čitelně:** v PDF ve vlastnostech dokumentu (Předmět, Klíčová slova, XMP metadata), v DOCX ve vlastnostech souboru (Předmět, Klíčová slova, Komentáře a vlastní vlastnost `AIGenerated`). Ve VTT je věta v bloku `NOTE` za hlavičkou. Soubory TXT a SRT metadata nemají; TXT nese jen viditelnou větu, SRT ani tu.

Administrátor může zapnout volbu **jen formáty s AI metadaty** — pak se TXT a SRT v nabídce exportu nezobrazí a nejdou stáhnout ani přes API.

Označení se doplňuje při exportu, platí tedy i pro dříve vytvořená shrnutí. Pokud text dále upravujete nebo přebíráte do jiného dokumentu, označení zachovejte podle pravidel vaší organizace.

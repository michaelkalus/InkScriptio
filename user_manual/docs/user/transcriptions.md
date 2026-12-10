# Správa přepisů

Všechny vaše transkripce najdete v sekci **Přepisy**, kde je můžete spravovat, prohledávat a dále zpracovávat.

## Seznam přepisů

![Seznam přepisů](../assets/screenshots/transcription-list.png)

Zde vidíte přehled všech vašich nahrávek.

- **Status**: Každý přepis má svůj stav (**Čeká**, **Zpracovává se**, **Dokončeno**, **Chyba**).
- **Filtrování**: Filtrujte podle stavu, jazyka, modelu nebo přiřazených štítků.
- **Vyhledávání**: Hledejte podle názvu souboru.

V řádku přepisu dále uvidíte:

- **ikonu hvězdičky** (popisek *Má souhrn*), pokud k přepisu existuje AI shrnutí,
- nejvýše **tři štítky**; má-li přepis více štítků, zbytek je shrnut číslem (např. **+2**),
- upozornění, pokud bude přepis do 7 dnů automaticky smazán.

## Detail přepisu

Kliknutím na název v seznamu se dostanete do detailního zobrazení. Hlavní plochu zabírá samotný přepis, vpravo je panel se souhrnem, mluvčími, štítky a údaji o zpracování (na telefonu je panel pod přepisem; odkaz **Souhrn ↓** u záložek na něj skočí).

![Detail přepisu](../assets/screenshots/transcription-detail.png)

Pod názvem je jeden řádek údajů: soubor, délka, model, jazyk, zda se zpracovalo na tomto serveru, nebo v cloudu, a kdy přepis vznikl. Vpravo jsou tlačítka **Upravit text**, **Exportovat** a **Další akce** (⋯) s volbami **Kopírovat text**, **Smazat pouze mediální soubor** a **Smazat přepis**.

### Přejmenování přepisu

Přepis se v seznamu i v detailu jmenuje podle nahraného souboru. U dokončeného přepisu mu můžete dát vlastní název:

1. Klikněte na ikonu tužky (**Přejmenovat**) vedle názvu v záhlaví detailu.
2. Zadejte název a potvrďte klávesou **Enter** nebo tlačítkem **Uložit**.

Název přepisu je nezávislý na názvu souboru — soubor v sekci **Soubory** se nepřejmenuje. Pokud název smažete, zobrazí se znovu název souboru. Název souboru pak zůstává vidět v řádku údajů pod názvem.

### Přehrávač a synchronizace

Lišta přehrávače zůstává při čtení přichycená nahoře. Obsahuje tlačítko přehrát/pozastavit, čas, zvukovou vlnu, **rychlost přehrávání** (0,75× až 2×) a hlasitost. U videa je obraz nad přepisem a místo vlny je posuvník pozice.

- Kliknutím na větu (nebo na její čas) se přehrávání přesune na dané místo. Právě přehrávaná věta je zvýrazněná a text se sám posouvá.
- Kliknutím do zvukové vlny přeskočíte na dané místo nahrávky. Věty označené vlaječkou jsou ve vlně vyznačeny oranžovou čárkou — kliknutím na ni skočíte přímo na označené místo.
- **Klávesové zkratky**: mezerník spouští a zastavuje přehrávání, šipky vlevo a vpravo posouvají o 5 sekund. Fungují i u videa, pokud zrovna nepíšete do pole.

### Hledání v přepisu

Pole **Hledat v přepisu** nad textem zvýrazní všechny věty, které hledaný výraz obsahují, a ukáže počet výskytů (např. *2/6*). Šipkami vedle pole nebo klávesou **Enter** (zpět **Shift+Enter**) přecházíte mezi výskyty; ostatní text zůstává vidět. Hledání prochází i jména řečníků: zadáte-li přesné jméno nebo označení řečníka (např. *SPEAKER_03*), zvýrazní se jen jeho věty. Klávesa **Esc** hledání zruší.

Záložky **Přepis** a **Celý text** přepínají mezi větami s časy a souvislým textem (ten lze zkopírovat tlačítkem **Kopírovat do schránky**). Jakmile má přepis hotový souhrn, přibude záložka **Souhrn**.

### Editace textu

Přepis vytvořený AI můžete kdykoliv opravit:

1. Klikněte na tlačítko **Upravit text** v záhlaví detailu.
2. Klikněte na větu, kterou chcete opravit, a upravte text v poli.
3. Změny potvrďte kliknutím na **Uložit** (nebo Ctrl+Enter); **Zrušit** nebo Esc úpravu zahodí.
4. Po dokončení klikněte na **Hotovo**.

Stránka úprav vypadá stejně jako detail: věty jsou seskupené podle mluvčích, čas vlevo přehraje nahrávku od daného místa a u každé věty lze změnit mluvčího nebo ji označit vlaječkou. Každá věta se ukládá samostatně. Záložka **Celý text** umožní přepsat text vcelku; tím se ale všechny věty nahradí jedinou a ztratí se časy i mluvčí.

![Úprava věty na stránce úprav](../assets/screenshots/transcription-edit.png)

#### Historie úprav

Každá uložená změna věty, mluvčího nebo názvu se zaznamená: kdo ji udělal, kdy
a jak text zněl před ní a po ní. Jakmile je přepis jednou upraven, detail pod
názvem ukazuje, kdo ho upravil naposledy, a odkaz **Historie úprav** (stejný
odkaz je na stránce úprav).

- Historie vypisuje změny od nejnovější. U každé je původní znění přeškrtnuté
  a pod ním nové.
- **Obnovit dřívější znění** zapíše původní text zpět. Je to nová položka
  historie, takže i obnovení lze vrátit.
- Úpravu jedné věty už nelze vrátit, pokud byl později celý text nahrazen na
  záložce **Celý text**; vrátit jde samotné nahrazení, tím se věty obnoví.
- Vlaječky se do historie nezapisují.
- Historie se maže spolu s přepisem.

Pokud tutéž větu mezitím změnil někdo jiný (nebo vy v jiném okně), změna se
neuloží potichu přes tu jeho. Editor ukáže aktuální znění a nabídne
**Ponechat aktuální text** nebo **Uložit moji verzi**.

### Práce s mluvčími

![Věty seskupené podle mluvčích](../assets/screenshots/transcription-segments.png)

Pokud model rozpoznal mluvčí, jsou po sobě jdoucí věty jednoho mluvčího seskupené pod jeho jménem. Každý mluvčí má vlastní barvu, jméno je ale vždy vypsané. Seznam mluvčích s počtem vět je i v panelu vpravo.

- **Přejmenovat mluvčího ve všech větách**: klikněte na jeho jméno (nad skupinou vět nebo v panelu **Mluvčí**) a zadejte skutečné jméno, např. místo **SPEAKER_00**.
- **Změnit mluvčího u jedné věty**: klikněte na ikonu osoby na konci řádku věty. Pokud tento mluvčí mluví i jinde, můžete zvolit, zda změnu použít jen u této věty, nebo u všech jeho vět. Prázdné jméno mluvčího u věty odebere.
- **Přiřadit mluvčího** větě, která žádného nemá: klikněte na **+ Mluvčí** na konci řádku.

Po uložení se stránka obnoví.

## Štítky (Tags)

Ke každému přepisu můžete přiřadit libovolné štítky pro snadnou organizaci. V detailu přepisu je v panelu vpravo sekce **Štítky** s polem **Přidat štítek** — začněte psát, vyberte z nabídnutých štítků nebo zadejte nový a stiskněte **Enter**. Štítky lze přidat i přímo při nahrávání souboru. V seznamu přepisů lze filtrovat kliknutím na libovolný štítek.

Podrobněji viz [Štítky](tags.md).

## Segmentové značky (Flags)

Během nahrávání nebo při prohlížení detailu můžete důležitá místa označit vlaječkou (Flag) — ikonou na konci řádku věty. To vám usnadní pozdější hledání klíčových informací v dlouhých záznamech. Označené věty jsou zvýrazněny.

Jakmile přepis obsahuje alespoň jednu označenou větu, objeví se nad textem přepínač **Pouze označené**, který ostatní věty skryje; tlačítkem **Zobrazit vše** se vrátíte k celému přepisu. Označené věty lze také zvýraznit v exportu do PDF a DOCX (viz [Export](export.md)).

## Zrušení běžícího přepisu

Dokud přepis čeká ve frontě nebo se zpracovává, je v záhlaví detailu tlačítko **Zrušit přepis**. Nad ním se ukazuje, v jakém kroku je zpracování a kolik zbývá; stránka se po dokončení sama obnoví. Po kliknutí se zpracování zastaví a přepis přejde do stavu **Zrušeno**. Zrušit lze pouze čekající nebo zpracovávané přepisy; nahraný soubor zůstává v sekci **Soubory** a přepis z něj můžete spustit znovu.

## Částečný přepis dlouhé nahrávky

Dlouhé nahrávky se zpracovávají po částech. Pokud se některou část nepodaří přepsat, přepis se přesto dokončí a v detailu se zobrazí upozornění **Částečný přepis** se seznamem chybějících úseků (např. *Chybí: 600s - 1200s*). U každého úseku je tlačítko **Opakovat**, které danou část zpracuje znovu a doplní ji do přepisu. U modelů NVIDIA Parakeet a Canary se stejně zobrazí i část, pro kterou model nevrátil žádný výstup, ale tlačítko **Opakovat** u ní není; místo toho spusťte nový přepis souboru. Tlačítko **Opakovat** není ani u neúspěšných částí přepisu modelem Qwen3-ASR.

## Smazání přepisu nebo nahrávky

V nabídce **Další akce** (⋯) v záhlaví detailu jsou dvě možnosti smazání:

- **Smazat pouze mediální soubor** — odstraní originální audio/video soubor, textový přepis zůstane zachován (včetně segmentů, štítků a shrnutí). Vhodné pro úsporu místa.
- **Smazat přepis** — odstraní celý záznam včetně textu. Pokud je k přepisu stále přiložen soubor, bude smazán i ten.

!!! warning "Pozor"
    Smazání je nevratné.

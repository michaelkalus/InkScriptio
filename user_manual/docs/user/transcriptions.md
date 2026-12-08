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

Kliknutím na název v seznamu se dostanete do detailního zobrazení.

![Detail přepisu](../assets/screenshots/transcription-detail.png)

### Přejmenování přepisu

Přepis se v seznamu i v detailu jmenuje podle nahraného souboru. U dokončeného přepisu mu můžete dát vlastní název:

1. Klikněte na ikonu tužky (**Přejmenovat**) vedle názvu v záhlaví detailu.
2. Zadejte název a potvrďte klávesou **Enter** nebo zaškrtnutím.

Název přepisu je nezávislý na názvu souboru — soubor v sekci **Soubory** se nepřejmenuje. Pokud název smažete, zobrazí se znovu název souboru.

### Přehrávač a synchronizace

V horní části najdete audio přehrávač. Při přehrávání aplikace automaticky zvýrazňuje aktuálně mluvený segment v textu. Kliknutím na libovolný segment v textu se přehrávání přesune na příslušné místo v nahrávce.

Funguje to i opačně: kliknutím do zvukové vlny přeskočíte na dané místo nahrávky a při přehrávání se text sám posouvá na právě čtený segment. Segmenty označené vlaječkou jsou ve vlně vyznačeny červenou čárkou — kliknutím na ni skočíte přímo na označené místo.

### Editace textu

Přepis vytvořený AI můžete kdykoliv opravit:

1. Klikněte na tlačítko **Upravit** u daného segmentu.
2. Upravte text v poli.
3. Změny potvrďte kliknutím na **Uložit**.

### Práce s mluvčími

![Segmenty s mluvčími](../assets/screenshots/transcription-segments.png)

Pokud AI identifikovala mluvčí, můžete je přejmenovat:

1. Klikněte na jméno mluvčího (např. **SPEAKER_00**).
2. Zadejte skutečné jméno.
3. Vyberte, zda chcete přejmenovat pouze tento výskyt, nebo všechna místa, kde tento člověk mluví.

## Štítky (Tags)

Ke každému přepisu můžete přiřadit libovolné štítky pro snadnou organizaci. Klikněte na **+ Přidat štítek** v detailu přepisu, zadejte název nebo vyberte z existujících. Štítky lze přidat i přímo při nahrávání souboru. V seznamu přepisů lze filtrovat kliknutím na libovolný štítek.

Podrobněji viz [Štítky](tags.md).

## Segmentové značky (Flags)

Během nahrávání nebo při prohlížení detailu můžete důležitá místa označit "praporkem" (Flag). To vám usnadní pozdější hledání klíčových informací v dlouhých záznamech. Označené segmenty jsou vizuálně zvýrazněny.

Jakmile přepis obsahuje alespoň jeden označený segment, objeví se nad seznamem segmentů přepínač **Pouze označené**, který ostatní segmenty skryje; tlačítkem **Zobrazit vše** se vrátíte k celému přepisu. Označené segmenty lze také zvýraznit v exportu do PDF a DOCX (viz [Export](export.md)).

## Zrušení běžícího přepisu

Dokud přepis čeká ve frontě nebo se zpracovává, je v záhlaví detailu tlačítko **Zrušit**. Po kliknutí se zpracování zastaví a přepis přejde do stavu **Zrušeno**. Zrušit lze pouze čekající nebo zpracovávané přepisy; nahraný soubor zůstává v sekci **Soubory** a přepis z něj můžete spustit znovu.

## Částečný přepis dlouhé nahrávky

Dlouhé nahrávky se zpracovávají po částech. Pokud se některou část nepodaří přepsat, přepis se přesto dokončí a v detailu se zobrazí upozornění **Částečný přepis** se seznamem chybějících úseků (např. *Chybí: 600s - 1200s*). U každého úseku je tlačítko **Opakovat**, které danou část zpracuje znovu a doplní ji do přepisu. U modelů NVIDIA Parakeet a Canary se stejně zobrazí i část, pro kterou model nevrátil žádný výstup, ale tlačítko **Opakovat** u ní není; místo toho spusťte nový přepis souboru. Tlačítko **Opakovat** není ani u neúspěšných částí přepisu modelem Qwen3-ASR.

## Smazání přepisu nebo nahrávky

U každého přepisu jsou k dispozici dvě možnosti smazání:

- **Smazat pouze nahrávku** — odstraní originální audio/video soubor, textový přepis zůstane zachován (včetně segmentů, štítků a shrnutí). Vhodné pro úsporu místa.
- **Smazat přepis** — odstraní celý záznam včetně textu. Pokud je k přepisu stále přiložen soubor, bude smazán i ten.

!!! warning "Pozor"
    Smazání je nevratné.

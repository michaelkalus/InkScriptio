# Uživatelský profil a nastavení

V sekci **Nastavení** (kolečko s vašimi iniciálami vpravo v horní liště → **Nastavení**) si můžete přizpůsobit chování aplikace svým potřebám.

Nastavení je rozdělené do sekcí, mezi kterými přepínáte v bočním menu (na telefonu v rozbalovacím výběru **Sekce** nad obsahem). Každá sekce má vlastní tlačítko **Uložit** a ukládá jen své hodnoty:

| Skupina | Sekce | Co obsahuje |
|---|---|---|
| Osobní | **Obecné** | údaje o účtu, jazyk rozhraní, e-mailové notifikace |
| Osobní | **Přepis** | výchozí strategie a model, mazání souboru po přepisu |
| Osobní | **Soukromí a data** | automatické mazání (retence), Secure mode |
| Nástroje | **Automatizace** | viz [Automatizace](automations.md) |
| Nástroje | **Šablony shrnutí** | viz [AI shrnutí](summaries.md#sablony-shrnuti) |
| Pro vývojáře | **API klíče** | klíče pro zařízení a aplikace |

![Nastavení profilu](../assets/screenshots/settings.png)

## Osobní preference

V sekcích **Obecné** a **Přepis** můžete nastavit výchozí hodnoty, které se vám budou automaticky předvyplňovat při nahrávání nových souborů:

- **Výchozí jazyk**: Nastavte si češtinu nebo angličtinu jako preferovaný jazyk nahrávek.
- **Výchozí model**: Pokud nejčastěji používáte například model **WhisperX**, uložte si jej zde jako výchozí.
- **Jazyk rozhraní**: Přepínejte mezi češtinou a angličtinou pomocí přepínače jazyka v nabídce účtu (kolečko s iniciálami v horní liště; na telefonu v menu ☰). Volba se uloží do vašeho profilu, takže platí i po příštím přihlášení a na jiném zařízení, a ve stejném jazyce vám chodí i e-maily z aplikace.

## E-mailové notifikace

InkScriptio vás může informovat o dokončení přepisu e-mailem. To je užitečné zejména u dlouhých nahrávek, jejichž zpracování může trvat déle.

- **Dostávat upozornění**: Zapněte nebo vypněte zasílání e-mailů.
- **Upozornění u jednotlivých nahrávek**: I když máte notifikace globálně vypnuté, můžete si je zapnout individuálně u konkrétního nahrávání zaškrtnutím volby při uploadu.

## Secure Mode

Secure mode zakazuje odesílání dat cloudovým poskytovatelům. Lze nastavit **nezávisle pro přepis a sumarizaci**.

- **Bezpečný režim (přepis + sumarizace)** — zkratka, která zapne oba níže uvedené přepínače najednou.
- **Bezpečný režim přepis** — při zapnutí je dostupná pouze lokální strategie přepisu; cloudové modely (OpenAI, Google, ElevenLabs, Deepgram) jsou skryty.
- **Bezpečný režim sumarizace** — při zapnutí je dostupná pouze lokální sumarizace (Ollama); cloudové poskytovatele shrnutí (Claude, OpenAI) jsou skryty.

!!! warning "Administrátorská omezení"
    Administrátor může Secure mode vynutit globálně nebo pro váš účet. V takovém případě je příslušný přepínač zobrazený jako zakázaný (šedý) a nelze ho změnit. Svůj Secure mode lze pouze zpřísnit, ne zmírnit nad rámec toho, co povolil administrátor.

## API klíče

Sekce **API klíče** (skupina *Pro vývojáře*) slouží k připojení externích zařízení a aplikací (např. hardwarového diktafonu) k vašemu účtu přes API.

- **Vytvořit klíč**: zadejte název, zaškrtněte oprávnění (**Číst přepisy** a/nebo **Nahrávat nahrávky**) a klikněte na tlačítko — klíč se zobrazí **pouze jednou**, hned si ho zkopírujte. Oprávnění klíče, který má číst přepisy (například pro AI asistenta), je `read`; diktafon stačí s `upload`.
- **Zabezpečený režim**: pokud máte zabezpečený režim pro shrnutí, oprávnění ke čtení se nenabízí (text by mohl odejít k AI asistentovi).
- **Tabulka klíčů**: u každého klíče vidíte název, prefix, oprávnění, datum vytvoření a poslední použití.
- Pokud administrátor API vypnul, stránka to říká a klíče nefungují.
- **Revokovat**: okamžitě a nevratně zneplatní klíč; zařízení s tímto klíčem ztratí přístup.

Podrobnosti o samotném API (endpointy, limity, bezpečnost) najdete na stránce [API přístup](api.md).

## Automatické mazání (Retence)

Pro ochranu soukromí a úsporu místa na serveru se data po určité době automaticky mažou. V sekci **Soukromí a data** nastavíte, po kolika dnech:

- **Keep files for (days)** — se smaže původní nahrávka (audio/video). Přepis zůstane zachován.
- **Keep transcriptions for (days)** — se smaže samotný přepis.

Pod každým polem vidíte, co pro vás **aktuálně platí** a jaké je **maximum** povolené administrátorem.

- **Prázdné pole** znamená „použít výchozí hodnotu organizace“ — ta je uvedená šedě přímo v poli (např. *Výchozí: 60 dní*). Prázdné tedy **neznamená** „nikdy nemazat“.
- Vlastní hodnotou můžete dobu uchování **jen zkrátit**. Hodnotu vyšší než maximum formulář odmítne.

!!! info "Kdy se data skutečně smažou"
    Mazání probíhá jednou denně v noci. Datum plánovaného smazání najdete v **detailu přepisu** (u souboru i přepisu) a u každého souboru na stránce [Soubory](files.md). Méně než 7 dní před smazáním je datum zvýrazněné žlutě a upozornění se objeví i v seznamu přepisů — pokud nahrávku potřebujete, stáhněte si ji včas.

**AI shrnutí** se smažou spolu s přepisem (nebo dříve, pokud administrátor nastavil kratší dobu pro shrnutí); datum je uvedeno u každého shrnutí. Přehled všech dob uchování najdete na stránce [Bezpečnost a soukromí dat](privacy.md#jak-dlouho-inkscriptio-data-uchovava).

Když retence smaže nahrávku, detail přepisu to uvede (např. *Automaticky smazáno 6. 12. 2026 podle pravidla uchování dat.*). Stejně tak je rozlišeno ruční smazání a smazání po přepisu zvolené při nahrání.

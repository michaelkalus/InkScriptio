# Automatizace

Automatizace udělá po dokončení přepisu práci za vás: vytvoří souhrn podle zvolené šablony a může vám ho poslat e-mailem. Hodí se pro nahrávky, které zpracováváte pořád stejně — například každá porada má dostat stručný souhrn do pošty. Nedávné přihlášení do webu vyžaduje ze souhrnů jen režim Cloud (stejně jako e-mail se souhrnem).

Každá automatizace má tři části:

1. **Co ji spouští** — dokončený přepis, nebo dokončení jiné vaší automatizace.
2. **Za jakých podmínek** — jen přepisy s určitými štítky nebo z určitého zdroje; bez podmínek běží pro každý přepis.
3. **Akce** — jeden až pět kroků, které se provedou v daném pořadí.

Automatizace jsou vaše vlastní: pracují jen s vašimi přepisy a ostatní uživatelé je nevidí.

!!! info "Dostupnost funkce"
    Automatizace musí zapnout administrátor. Dokud jsou vypnuté, stránka to oznamuje žlutým pruhem: automatizace neběží a nelze je vytvářet, upravovat ani zapínat (smazat je můžete). Odesílání e-mailem povoluje administrátor zvlášť.

## Kde automatizace najdete

Přejděte do **Nastavení → Automatizace** (v bočním menu skupina *Nástroje*).

![Seznam automatizací](../assets/screenshots/automations.png)

U každé automatizace seznam ukazuje:

- název a stav **Zapnuto** / **Vypnuto**,
- stručný popis — co ji spouští, podmínky a kroky oddělené šipkami,
- **Poslední běh** — jak dopadl a kdy,
- tlačítka **Vypnout** / **Zapnout**, **Upravit** a **Smazat**.

Dokud žádnou automatizaci nemáte, je seznam prázdný:

![Prázdný seznam automatizací](../assets/screenshots/automations-empty.png)

## Vytvoření automatizace

1. Klikněte na **Nová automatizace**.
2. Zadejte **Název**, podle kterého ji poznáte v seznamu i v e-mailu. Zaškrtnutí **Zapnuto** nechte, pokud má začít hned pracovat.
3. V kartě **Co automatizaci spouští** nechte **Přepis dokončen**.
4. V kartě **Za jakých podmínek** vyplňte **Štítky** nebo zaškrtněte **Zdroj**, pokud nemá běžet pro každý přepis.
5. V kartě **Akce** vyberte **Typ akce**. Další akci přidáte tlačítkem **Přidat krok**, nepotřebnou odstraníte odkazem **Odebrat**.
6. Klikněte na **Uložit automatizaci**.

![Úprava automatizace](../assets/screenshots/automation-edit.png)

Automatizace na obrázku se spustí po dokončení každého přepisu se štítkem `porada`, vytvoří souhrn podle šablony a pošle ho e-mailem.

## Co automatizaci spouští

- **Přepis dokončen** — automatizace se spustí, jakmile se přepis dokončí. Platí to pro nahraný soubor, stažení z URL, živý záznam i nahrávku poslanou přes API.
- **Jiná automatizace dokončena** — automatizace naváže na jinou vaši automatizaci a spustí se nad stejným přepisem poté, co ta první úspěšně skončí. Vyberete ji ze seznamu; volba je dostupná, až když máte aspoň jednu další automatizaci. Řetězit lze nejvýše do tří úrovní a automatizace se nemohou spouštět v kruhu.

## Podmínky

**Štítky** — zadejte jeden nebo více štítků oddělených čárkou (nejvýše 20). Volba **Shoda** určuje, zda stačí **Kterýkoli ze štítků**, nebo musí mít přepis **Všechny štítky**. Prázdné pole znamená, že na štítcích nezáleží.

Podmínky se vyhodnocují ve chvíli, kdy se přepis dokončí. Štítek proto přidejte už při nahrávání souboru, při živém nahrávání nebo při vytváření přepisu ze stránky Soubory. Štítek doplněný k hotovému přepisu automatizaci nespustí.

**Zdroj** — zaškrtněte, odkud nahrávka pochází: **Nahrání souboru**, **Stažení z URL**, **Živý záznam**, **Zařízení / API**. Nic nezaškrtnuto znamená jakýkoli zdroj.

Zadáte-li štítky i zdroj, musí přepis splnit obojí.

## Akce

Automatizace může mít nejvýše pět akcí. Provádějí se shora dolů a další začne až po dokončení předchozí.

### Vytvořit souhrn

Vytvoří souhrn přepisu, stejný, jaký byste vygenerovali ručně v detailu přepisu.

- **Šablona** — určuje, co má souhrn obsahovat. Na výběr jsou globální šablony i vaše vlastní; viz [AI Shrnutí](summaries.md#sablony-shrnuti).
- **Zpracování** — kde souhrn vznikne:
    - **Automaticky** — aplikace zvolí sama podle toho, co je na serveru dostupné a povolené.
    - **Lokálně (Ollama)** — souhrn vytvoří model na vašem serveru, text přepisu server neopustí.
    - **Cloud** — text přepisu se pošle poskytovateli (Claude). Volba je dostupná, jen pokud administrátor cloudovou sumarizaci povolil; jinak je u ní uveden důvod.

Hotový souhrn najdete v detailu přepisu v záložce **Souhrn** s poznámkou **Vytvořeno automatizací** a názvem automatizace.

### Odeslat upozornění e-mailem

Pošle na e-mailovou adresu z vašeho profilu krátké upozornění, že automatizace doběhla, s odkazem na přepis a na automatizace. E-mail **neobsahuje** žádný text, název souboru, název automatizace ani šablony. Hodí se, když chcete vědět, že je výsledek hotový, ale obsah nechcete posílat poštou. Souhrn k tomu nepotřebujete.

Tip: dejte tuto akci na **první místo**. Odešle se i tehdy, když pozdější krok selže, a nemusí čekat na souhrn. Odešle se pak dřív, než se provedou další kroky, takže nepotvrzuje, že se jim podařilo.

### Odeslat souhrn e-mailem

Pošle nejbližší předchozí souhrn na e-mailovou adresu z vašeho profilu. Adresu příjemce nelze změnit — automatizace neposílá nic nikomu jinému.

Před tuto akci proto patří akce **Vytvořit souhrn** (v téže automatizaci, nebo v automatizaci, na kterou tato navazuje). Bez ní aplikace automatizaci neuloží.

Akce je dostupná, jen pokud administrátor povolil odesílání výsledků automatizací e-mailem (kanál **E-mail se souhrnem**; upozornění bez obsahu má kanál **E-mailové upozornění (bez obsahu)** a povoluje se zvlášť), na serveru funguje pošta a váš účet má vyplněnou e-mailovou adresu. Jinak je u ní uvedeno, proč ji nelze vybrat.

### Kdy se odchozí kroky přeskočí

E-mail se souhrnem i souhrn z cloudu, který spustila automatizace, vyžadují, abyste se během limitu nastaveného administrátorem (výchozí 30 dní) přihlásili do webové aplikace. Pokud ne:

- **E-mail se souhrnem** se neodešle a krok skončí zprávou, že je potřeba se znovu přihlásit. Přeskočený krok se **nedoručuje později**, ani po novém přihlášení; platí jen pro další běhy. Počítá se do jednoho upozornění níže.
- **Souhrn v režimu Cloud**: krok selže a souhrn se později nevytvoří. Kontrola se opakuje těsně před odesláním textu poskytovateli. Počítá se do jednoho upozornění níže.
- **Souhrn v režimu Automaticky** vznikne v lokálním modelu. Nic se nepřeskočí a žádné upozornění nepřijde. Lokální model se volí při spuštění kroku; cloudový souhrn, který už byl ve frontě, když limit uplynul, selže při odeslání a počítá se do upozornění.
- Dostanete **jedno** upozornění e-mailem (bez obsahu) na každé období bez přihlášení; po přihlášení se automatizace znovu zapnou a další upozornění přijde, až když se opět překročí limit. Upozornění se posílá nejvýše jednou za období bez přihlášení; pokud se tento jediný e-mail nepodaří doručit, znovu se neodesílá. Upozornění bez obsahu se neposílá, když jsou e-mailová oznámení na serveru vypnuta.

## Poslední běhy

Pod formulářem pro úpravu automatizace je přehled **Poslední běhy**. U každého běhu vidíte, jak dopadl, kdy začal a ke kterému přepisu patří (odkaz otevře detail přepisu). U běhu, který selhal, je uveden krok a důvod.

- Pro jeden přepis proběhne každá automatizace nejvýše jednou.
- Když některý krok selže, automatizace skončí a další kroky se neprovedou. Na přepis samotný to nemá vliv — zůstává dokončený a souhrn si můžete vygenerovat ručně.
- Pokud se část dlouhé nahrávky nepodařilo přepsat, automatizace přesto proběhne. V přehledu je u takového běhu poznámka, že proběhl nad neúplným přepisem, a e-mail se souhrnem na to upozorní.

Nejčastější důvody selhání:

| Důvod | Co s tím |
|---|---|
| Byl dosažen hodinový limit automatických sumarizací | Administrátor omezuje, kolik souhrnů mohou vaše automatizace vytvořit za hodinu. Souhrn vygenerujte ručně, nebo počkejte. |
| Šablona shrnutí byla smazána | Otevřete automatizaci a vyberte jinou šablonu. |
| Přepis neobsahuje žádný text | Nahrávka neobsahovala rozpoznatelnou řeč; není co shrnout. |
| Cloudová sumarizace není povolena | Změňte **Zpracování** na **Automaticky** nebo **Lokálně (Ollama)**. |
| E-mail se nepodařilo doručit | Zkontrolujte adresu ve svém profilu; pokud je správná, obraťte se na administrátora. |

## Úprava, vypnutí a smazání

- **Upravit** — změny se projeví jen u budoucích běhů. Běh, který už začal, se dokončí podle původního nastavení.
- **Vypnout** / **Zapnout** — vypnutá automatizace zůstane uložená i s historií, jen se nespouští.
- **Smazat** — odstraní automatizaci včetně historie jejích běhů. Souhrny, které vytvořila, u přepisů zůstanou.

Automatizace se vypne sama, když smažete šablonu, kterou používá. V seznamu je u ní pak uvedeno **Nemůže běžet** s důvodem; otevřete ji, opravte nastavení a znovu ji zapněte.

Štítek, na který se odkazuje podmínka některé automatizace, se nesmaže ani tehdy, když ho odeberete z posledního přepisu (viz [Štítky](tags.md#automaticke-mazani-stitku)).

## Limity

| Limit | Hodnota |
|---|---|
| Automatizací na uživatele | 10 |
| Akcí v jedné automatizaci | 5 |
| Štítků v podmínce | 20 |
| Úrovní řetězení | 3 |
| Souhrnů vytvořených automatizacemi za hodinu | nastavuje administrátor (výchozí 20) |

## Soukromí

Automatizace nedělá nic, co byste nemohli udělat ručně. Platí pro ni stejná pravidla jako pro ruční souhrn: je-li zapnutý secure mode nebo není-li cloudová sumarizace povolena, souhrn vzniká vždy lokálně. E-mail se souhrnem odchází jen na vaši vlastní adresu, jen tehdy, když to administrátor povolil, a jen když jste se v nastaveném limitu přihlásili do webu. Podrobnosti viz [Bezpečnost a soukromí](privacy.md).

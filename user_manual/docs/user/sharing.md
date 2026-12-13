# Sdílení přepisů

Přepis můžete zpřístupnit kolegům ze stejné organizace. Každý se přihlašuje
vlastním účtem a nic neopouští server. Veřejné odkazy bez přihlášení
neexistují.

!!! note "Sdílení zapíná správce"
    Tlačítko **Sdílet** a záložka **Sdíleno se mnou** se zobrazí jen tehdy,
    když správce sdílení zapnul a váš účet patří do organizace. Účty
    přihlašované přes SSO do ní patří automaticky, lokální účty zařazuje správce.

## Sdílení přepisu

![Stránka Sdílet u přepisu](../assets/screenshots/sharing-page.png)

1. Otevřete dokončený přepis a klikněte na **Sdílet**.
2. Zadejte e-mailovou adresu kolegy. Podle nastavení správce buď celou adresu,
   nebo začněte psát jméno a vyberte z nabídky.
3. Zvolte roli a rozhodněte, zda sdílení zahrnuje shrnutí a nahrávku a zda
   smí příjemce exportovat.
4. Volitelně nastavte **Sdílet do** – datum, po kterém sdílení samo skončí.
5. Potvrďte tlačítkem **Sdílet**.

Pokud to správce zapnul, dostane příjemce e-mail se jménem sdílejícího
a odkazem do aplikace (bez názvu a textu přepisu). Posílá se jen těm, kdo mají
ve svém nastavení zapnutá e-mailová oznámení.

Když adresa nepatří aktivnímu účtu ve vaší organizaci, aplikace jen oznámí, že
osobu nenašla. Nerozlišuje, zda účet neexistuje, je mimo organizaci, nebo je
vypnutý.

## Role

| Může | Čtenář | Editor | Správce | Vlastník |
|------|:------:|:------:|:-------:|:--------:|
| číst přepis, hledat v něm, kopírovat text | ano | ano | ano | ano |
| číst shrnutí (pokud je součástí sdílení) | ano | ano | ano | ano |
| přehrát nahrávku (pokud je součástí sdílení) | ano | ano | ano | ano |
| exportovat (pokud to sdílení povoluje) | ano | ano | ano | ano |
| opravovat věty, mluvčí a název, přidávat vlaječky | – | ano | ano | ano |
| vidět historii úprav a vracet změny | – | ano | ano | ano |
| sdílet s dalšími lidmi, měnit a ukončovat jejich sdílení | – | – | ano | ano |
| vytvořit odkaz pro organizaci, sdílet se skupinou | – | – | – | ano |
| vytvářet a mazat shrnutí, spravovat štítky | – | – | – | ano |
| mazat přepis nebo nahrávku | – | – | – | ano |

Roli **Správce** nabízí aplikace jen tehdy, když ji povolil správce systému.
Správce přepisu nemůže měnit své vlastní sdílení (může se ho jen vzdát),
sdílí jen s lidmi z organizace vlastníka a nemůže dát víc, než má jeho vlastní
osobní sdílení: když nezahrnuje nahrávku nebo export, nemůže je udělit ani
ostatním, a co vytvoří nebo rozšíří, neskončí později než jeho vlastní sdílení.
Co má jen díky odkazu pro organizaci, dál předat nemůže.

- Export příjemce je stejný jako váš, včetně upozornění, že text vytvořila
  umělá inteligence. Formát SRT, do kterého upozornění vložit nelze, příjemce
  při zapnutém upozornění nedostane. Exportovaný soubor už aplikace nemá pod kontrolou; export
  povolujte jen tam, kde to nevadí.
- Povolený export zpřístupní přepis příjemci i přes [API](api.md), například
  jeho AI asistentovi. Shrnutí jen tehdy, když sdílení shrnutí zahrnuje. Bez
  povoleného exportu přes API sdílený přepis vidět není.

- Nahrávku lze příjemci jen přehrát. Stažení původního souboru nabízeno není.
  Počítejte ale s tím, že kdo může nahrávku přehrát, může si ji technicky
  i uložit nebo nahrát; pokud to nechcete, sdílejte bez nahrávky.
- Vaše štítky příjemce nevidí. Jiné přepisy téže nahrávky se nesdílejí.
- Úpravy editora jsou podepsané jeho jménem v [historii úprav](transcriptions.md#historie-uprav)
  a lze je vrátit. Když dva lidé změní tutéž větu, druhý dostane upozornění
  místo tichého přepsání.
- Upozornění, že text vytvořila umělá inteligence, vidí i příjemce.

## Přehled toho, co sdílíte

V seznamu **Přepisy → Moje přepisy** a na nástěnce má sdílený přepis štítek
**sdíleno**; po najetí myší ukáže, s kým (počet lidí, skupin, odkaz pro
organizaci). Filtr **Sdílení** nad seznamem zobrazí jen přepisy, které právě
s někým sdílíte – všechny, nebo jen sdílené s kolegou, se skupinou či odkazem.
Ukončená a vypršelá sdílení se nepočítají.

## Změna a ukončení sdílení

Na stránce **Sdílet** je seznam lidí, se kterými přepis sdílíte. U každého
můžete změnit roli a rozsah (**Uložit**) nebo sdílení ukončit (**Ukončit
sdílení**). Ukončení platí okamžitě, i pro stránku, kterou má příjemce právě
otevřenou.

Sdílení skončí také samo:

- uplynutím data **Sdílet do** – záznam zůstane v seznamu označený jako
  vypršelý a novým datem ho obnovíte;
- smazáním přepisu (ručně i podle pravidel uchování dat) – příjemce o přepis
  přijde ve stejný okamžik jako vy;
- smazáním nahrávky – text zůstává sdílený, přehrávání ne;
- deaktivací účtu příjemce – natrvalo;
- deaktivací vašeho účtu nebo vyřazením z organizace – dočasně, dokud to trvá.
  Správce může přepisy odcházejícího kolegy převést na jiného vlastníka;
  sdílení pak pokračují pod ním.

## Sdílení se skupinou

Když to správce povolil, nabídne stránka **Sdílet** také **Sdílet se
skupinou**. Skupiny (například oddělení) pocházejí z adresáře vaší organizace
a jejich seznam připravuje správce.

- Přepis otevře každý, kdo byl při svém posledním přihlášení členem skupiny,
  a najde ho ve **Sdíleno se mnou**. Nikomu se nic neposílá.
- Členství se nebere z aplikace, ale z adresáře: kdo do skupiny přibude nebo
  z ní odejde, tomu se přístup změní po dalším přihlášení.
- Skupina dostává roli Čtenář, případně Editor, pokud to správce dovolil.
  Rozsah a datum konce nastavíte stejně jako u sdílení s jedním člověkem.
- Člen skupiny si takový přepis ze seznamu odebrat nemůže; sdílení se skupinou
  ukončuje vlastník.

## Odkaz pro organizaci

![Stránka, kterou otevře odkaz pro organizaci](../assets/screenshots/sharing-join.png)

Když to správce povolil, můžete na stránce **Sdílet** vytvořit odkaz. Přepis
pak otevře každý z vaší organizace, kdo odkaz má a přihlásí se vlastním účtem.
Bez přihlášení a pro lidi mimo organizaci odkaz nefunguje.

- Adresa odkazu se zobrazí **jen jednou**, hned po vytvoření. Zkopírujte si ji;
  aplikace ji neukládá. Když ji ztratíte, vytvořte nový odkaz.
- Odkaz dává roli Čtenář, případně Editor, pokud to správce dovolil. Rozsah
  (shrnutí, nahrávka, export, datum konce) můžete kdykoli změnit, odkaz přitom
  zůstává stejný.
- Kdo odkaz otevře, přihlásí se a potvrdí tlačítkem **Otevřít přepis**. Od té
  chvíle má přepis ve **Sdíleno se mnou**. U odkazu vidíte, kolik lidí ho
  otevřelo.
- **Vypnout odkaz** ukončí přístup všem, kdo ho otevřeli. Totéž udělá
  vytvoření nového odkazu: přepis může mít jen jeden platný odkaz.
- Odkaz posílejte jen lidem, kterým je přepis určen. Kdokoli z organizace, ke
  komu se dostane, přepis otevře.

## Sdíleno se mnou

![Seznam Sdíleno se mnou](../assets/screenshots/shared-with-me.png)

![Detail přepisu, jak ho vidí příjemce](../assets/screenshots/shared-detail.png)

Přepisy, které s vámi někdo sdílí, najdete v **Přepisy → Sdíleno se mnou**.
V běžném seznamu, na přehledu ani mezi soubory se neobjevují. U každého je
vidět, kdo ho sdílí a v jaké roli.

Přepis patří vlastníkovi: o době uchování rozhoduje jeho nastavení a datum
smazání zobrazené u přepisu je jeho. Pokud o sdílený přepis nestojíte, v nabídce
**Další akce** zvolte **Odebrat z mého seznamu**.

## Co se zaznamenává

Správce v auditním logu vidí, kdo s kým co sdílel, změny a ukončení sdílení,
kdo otevřel odkaz pro organizaci a to, že příjemce sdílený přepis otevřel,
přehrál nahrávku, text upravil nebo exportoval.
Text přepisu ani shrnutí se do auditního logu nezapisuje.

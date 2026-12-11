# Sdílení přepisů

Přepis můžete zpřístupnit kolegům ze stejné organizace. Každý se přihlašuje
vlastním účtem, nic se nikam neposílá a nic neopouští server. Veřejné odkazy
bez přihlášení neexistují.

!!! note "Sdílení zapíná správce"
    Tlačítko **Sdílet** a záložka **Sdíleno se mnou** se zobrazí jen tehdy,
    když správce sdílení zapnul a váš účet patří do organizace. Účty
    přihlašované přes SSO do ní patří automaticky, lokální účty zařazuje správce.

## Sdílení přepisu

1. Otevřete dokončený přepis a klikněte na **Sdílet**.
2. Zadejte e-mailovou adresu kolegy. Podle nastavení správce buď celou adresu,
   nebo začněte psát jméno a vyberte z nabídky.
3. Zvolte roli a rozhodněte, zda sdílení zahrnuje shrnutí a nahrávku.
4. Potvrďte tlačítkem **Sdílet**.

Když adresa nepatří aktivnímu účtu ve vaší organizaci, aplikace jen oznámí, že
osobu nenašla. Nerozlišuje, zda účet neexistuje, je mimo organizaci, nebo je
vypnutý.

## Role

| Může | Čtenář | Editor | Vlastník |
|------|:------:|:------:|:--------:|
| číst přepis, hledat v něm, kopírovat text | ano | ano | ano |
| číst shrnutí (pokud je součástí sdílení) | ano | ano | ano |
| přehrát nahrávku (pokud je součástí sdílení) | ano | ano | ano |
| opravovat věty, mluvčí a název, přidávat vlaječky | – | ano | ano |
| vidět historii úprav a vracet změny | – | ano | ano |
| exportovat (TXT, PDF, DOCX, SRT, VTT) | – | – | ano |
| vytvářet a mazat shrnutí, spravovat štítky | – | – | ano |
| sdílet dál, mazat přepis nebo nahrávku | – | – | ano |

- Nahrávku lze příjemci jen přehrát. Stažení původního souboru nabízeno není.
  Počítejte ale s tím, že kdo může nahrávku přehrát, může si ji technicky
  i uložit nebo nahrát; pokud to nechcete, sdílejte bez nahrávky.
- Vaše štítky příjemce nevidí. Jiné přepisy téže nahrávky se nesdílejí.
- Úpravy editora jsou podepsané jeho jménem v [historii úprav](transcriptions.md#historie-uprav)
  a lze je vrátit. Když dva lidé změní tutéž větu, druhý dostane upozornění
  místo tichého přepsání.
- Upozornění, že text vytvořila umělá inteligence, vidí i příjemce.

## Změna a ukončení sdílení

Na stránce **Sdílet** je seznam lidí, se kterými přepis sdílíte. U každého
můžete změnit roli a rozsah (**Uložit**) nebo sdílení ukončit (**Ukončit
sdílení**). Ukončení platí okamžitě, i pro stránku, kterou má příjemce právě
otevřenou.

Sdílení skončí také samo:

- smazáním přepisu (ručně i podle pravidel uchování dat) – příjemce o přepis
  přijde ve stejný okamžik jako vy;
- smazáním nahrávky – text zůstává sdílený, přehrávání ne;
- deaktivací účtu příjemce – natrvalo;
- deaktivací vašeho účtu nebo vyřazením z organizace – dočasně, dokud to trvá.

## Sdíleno se mnou

Přepisy, které s vámi někdo sdílí, najdete v **Přepisy → Sdíleno se mnou**.
V běžném seznamu, na přehledu ani mezi soubory se neobjevují. U každého je
vidět, kdo ho sdílí a v jaké roli.

Přepis patří vlastníkovi: o době uchování rozhoduje jeho nastavení a datum
smazání zobrazené u přepisu je jeho. Pokud o sdílený přepis nestojíte, v nabídce
**Další akce** zvolte **Odebrat z mého seznamu**.

## Co se zaznamenává

Správce v auditním logu vidí, kdo s kým co sdílel, změny a ukončení sdílení
a to, že příjemce sdílený přepis otevřel, přehrál nahrávku nebo text upravil.
Text přepisu ani shrnutí se do auditního logu nezapisuje.

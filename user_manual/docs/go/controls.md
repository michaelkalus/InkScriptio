# Ovládání

Zařízení má na boku tři tlačítka. Prostřední **PWR** nahrává a potvrzuje, krajními se pohybujete nahoru a dolů.

## Tlačítka

Směr určuje poloha: horní tlačítko jde vždy nahoru, dolní dolů. Když v [portálu](portal.md#nastaveni) změníte orientaci displeje a zařízení otočíte, směry se otočí s ním.

**Tlačítka vlevo** (výchozí orientace): nahoře **+/KEY**, uprostřed **PWR**, dole **BOOT**.

![Zařízení s tlačítky vlevo, shora: +/KEY nahoru, PWR, BOOT dolů](../assets/go/buttons-left.webp){ width=480 }

**Tlačítka vpravo**: nahoře **BOOT**, uprostřed **PWR**, dole **+/KEY**.

![Zařízení s tlačítky vpravo, shora: BOOT nahoru, PWR, +/KEY dolů](../assets/go/buttons-right.webp){ width=480 }

| Tlačítko | Krátký stisk | Dvojklik | Podržení |
|---|---|---|---|
| **Horní** | Nahoru: předchozí položka nebo stránka | Další [typ nahrávky](#typy) | Uspání |
| **PWR** (prostřední) | Domovská obrazovka: otevře menu. Menu a seznam: vybere. Přepis, Portál a Info: zpět | Odkudkoli na domovskou obrazovku | Spustí nebo ukončí nahrávání |
| **Dolní** | Dolů: další položka nebo stránka | Další [typ nahrávky](#typy) | Uspání |

- Dvojklik přepíná typ i v menu a v seznamu; seznam pak ukáže nahrávky nového typu od začátku. Když se chcete posunout o víc položek, dělejte mezi stisky krátkou pauzu.
- **PWR** také probouzí zařízení z uspání.
- Když je displej zhasnutý, první krátký stisk ho jen rozsvítí. Podržení **PWR** spustí nebo ukončí nahrávání i potmě.
- Během nahrávání nejde zařízení uspat ani přepnout typ.
- S připojeným USB kabelem se zařízení podržením krajního tlačítka jen uspí, úplně se nevypne.
- **BOOT** nedržte při připojování kabelu ani při restartu. Zařízení by se nespustilo a čekalo by na nahrání firmwaru; pomůže odpojit kabel a znovu ho připojit.

## Menu { #menu }

![Menu zařízení s položkami Nahrávky, Portál, Info a Zpět](../assets/go/menu.webp){ width=320 }

| Položka | Co ukáže |
|---|---|
| **Nahrávky** | Seznam 64 nejnovějších nahrávek zvoleného typu a jejich přepisy |
| **Portál** | Adresu, jméno a heslo webového portálu, po stisku dolního tlačítka QR kód |
| **Info** | Verzi firmwaru |
| **Zpět** | Domovskou obrazovku |

V seznamu se posouváte horním a dolním tlačítkem a **PWR** otevře přepis. Stejně listujete dlouhým textem oběma směry, konec označuje `[konec]`.

![Přepis nahrávky otevřený na displeji](../assets/go/transcript.webp){ width=320 }

## Typy nahrávek { #typy }

Každá nahrávka má typ. Na začátku jsou připravené dva:

| Typ | K čemu je | Zvuk na serveru |
|---|---|---|
| `Meeting` | Schůzky | Zůstane |
| `Todo` | Krátké mluvené úkoly a poznámky | Po úspěšném přepisu se smaže |

Další typ vyberete dvojím stiskem horního nebo dolního tlačítka. Jeho název je nahoře na displeji, podle něj se řídí i seznam nahrávek a zařízení si ho pamatuje i po restartu. Název typu dostane nahrávka v InkScriptiu jako štítek, psaný malými písmeny.

Vlastní typy přidáte v [portálu](portal.md#typy). Odesílání úkolů do úkolovníku zatím součástí není.

## Ukazatel mikrofonu { #mikrofon }

| Hláška | Co znamená |
|---|---|
| `ZVUK DOBRÝ` | Řeč je dost hlasitá |
| `ZVUK SLABÝ` | Řeč je slabá, dejte zařízení blíž |
| `TICHO?` | Několik sekund není nic slyšet |
| `MOC NAHLAS` | Zvuk je přebuzený, dejte zařízení dál |

## Hlášky na displeji { #hlasky }

Displeji můžete přepnout jazyk v [portálu](portal.md#jazyk). Tady jsou hlášky v češtině.

| Hláška | Co znamená |
|---|---|
| `ODESÍLÁM`, `PŘEPIS`, `HOTOVO` | Odesílání, čekání na přepis, přepis je v zařízení |
| `NA WEBU` | Server nahrávku už má, text ale zařízení nestáhlo. Otevřete ho v InkScriptiu. |
| `CHYBA` | Nahrání, přepis nebo zápis se nepovedl, viz [Řešení potíží](troubleshooting.md#prepis-selhal) |
| `LIMIT SERVERU` | Server hlásí příliš mnoho požadavků. Zařízení to zkusí později samo. |
| `API VYPNUTÉ` | API je na serveru vypnuté, musí ho zapnout správce |
| `ZAŘÍZENÍ PRACUJE` | Zařízení teď nejde uspat, zkuste to za chvíli |
| `BEZ SÍTĚ` | Zařízení není připojené k WiFi, nahrávky čekají na kartě |
| `CHYBÍ KARTA`, `KARTA NEJDE ČÍST` | Bez čitelné SD karty se nenahrává |
| `SLABÁ BATERIE` | Nabijte zařízení. Běžící nahrávka se při velmi nízkém napětí sama uloží. |
| `SOUBORY V KOŘENI` | Na kartě jsou nahrávky ze staršího firmwaru |

## Displej a uspání { #uspani }

Displej při nahrávání po 15 sekundách zhasne a nahrává se dál. Při nečinnosti zhasne po minutě a po 10 minutách se zařízení uspí. Neuspí se při nahrávání, odesílání ani nabíjení. Všechny časy změníte v [portálu](portal.md#nastaveni).

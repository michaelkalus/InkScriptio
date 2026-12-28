# Ovládání

Zařízení se ovládá dvěma tlačítky: **PWR** a **+/KEY**.

## Tlačítka

| Akce | Tlačítko |
|---|---|
| Spustit nebo ukončit nahrávání | podržet **PWR** |
| Otevřít menu, vybrat, zpět z detailu | krátce **PWR** |
| Zpět na domovskou obrazovku | dvakrát **PWR** |
| Další položka nebo další část textu | krátce **+/KEY** |
| Přepnout [typ nahrávky](#typy) | dvakrát **+/KEY** |
| Uspat | podržet **+/KEY** |
| Probudit | krátce **PWR** |

- Když je displej zhasnutý, první krátký stisk ho jen rozsvítí. Podržení **PWR** spustí nebo ukončí nahrávání i potmě.
- Během nahrávání nejde zařízení uspat ani přepnout typ.
- S připojeným USB kabelem se zařízení podržením **+/KEY** jen uspí, úplně se nevypne.

## Menu { #menu }

| Položka | Co ukáže |
|---|---|
| **Nahravky** | Seznam 64 nejnovějších nahrávek zvoleného typu a jejich přepisy |
| **Portal** | Adresu, jméno a heslo webového portálu, po stisku **+/KEY** QR kód |
| **Info** | Verzi firmwaru |
| **Zpet** | Domovskou obrazovku |

V seznamu se posouváte tlačítkem **+/KEY** a **PWR** otevře přepis. Dlouhý text listujete **+/KEY**, konec označuje `[konec]`.

## Typy nahrávek { #typy }

Každá nahrávka má typ. Na začátku jsou připravené dva:

| Typ | K čemu je | Zvuk na serveru |
|---|---|---|
| `Meeting` | Schůzky | Zůstane |
| `Todo` | Krátké mluvené úkoly a poznámky | Po úspěšném přepisu se smaže |

Další typ vyberete dvojím stiskem **+/KEY**. Jeho název je nahoře na displeji, podle něj se řídí i seznam nahrávek a zařízení si ho pamatuje i po restartu. Název typu dostane nahrávka v InkScriptiu jako štítek, psaný malými písmeny.

Vlastní typy přidáte v [portálu](portal.md#typy). Odesílání úkolů do úkolovníku zatím součástí není.

## Ukazatel mikrofonu { #mikrofon }

| Hláška | Co znamená |
|---|---|
| `ZVUK DOBRY` | Řeč je dost hlasitá |
| `ZVUK SLABY` | Řeč je slabá, dejte zařízení blíž |
| `TICHO?` | Několik sekund není nic slyšet |
| `MOC NAHLAS` | Zvuk je přebuzený, dejte zařízení dál |

## Hlášky na displeji { #hlasky }

| Hláška | Co znamená |
|---|---|
| `UPLOAD`, `PREPIS`, `HOTOVO` | Odesílání, čekání na přepis, přepis je v zařízení |
| `NA WEBU` | Server nahrávku už má, text ale zařízení nestáhlo. Otevřete ho v InkScriptiu. |
| `CHYBA` | Nahrání, přepis nebo zápis se nepovedl, viz [Řešení potíží](troubleshooting.md#prepis-selhal) |
| `LIMIT` | Server hlásí příliš mnoho požadavků. Zařízení to zkusí později samo. |
| `API VYP` | API je na serveru vypnuté, musí ho zapnout správce |
| `BUSY` | Zařízení právě pracuje a nejde uspat |
| `CHYBI KARTA`, `KARTA NEJDE CIST` | Bez čitelné SD karty se nenahrává |
| `SLABA BATERIE` | Nabijte zařízení. Běžící nahrávka se při velmi nízkém napětí sama uloží. |
| `SOUBORY V KORENI` | Na kartě jsou nahrávky ze staršího firmwaru |

## Displej a uspání { #uspani }

Displej při nahrávání po 15 sekundách zhasne a nahrává se dál. Při nečinnosti zhasne po minutě a po 10 minutách se zařízení uspí. Neuspí se při nahrávání, odesílání ani nabíjení. Všechny časy změníte v [portálu](portal.md#nastaveni).

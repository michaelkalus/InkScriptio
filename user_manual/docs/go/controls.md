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

![Menu zařízení s položkami Nahrávky, Portál, Info a Zpět](../assets/go/menu.webp){ width=320 }

| Položka | Co ukáže |
|---|---|
| **Nahrávky** | Seznam 64 nejnovějších nahrávek zvoleného typu a jejich přepisy |
| **Portál** | Adresu, jméno a heslo webového portálu, po stisku **+/KEY** QR kód |
| **Info** | Verzi firmwaru |
| **Zpět** | Domovskou obrazovku |

V seznamu se posouváte tlačítkem **+/KEY** a **PWR** otevře přepis. Dlouhý text listujete **+/KEY**, konec označuje `[konec]`.

![Přepis nahrávky otevřený na displeji](../assets/go/transcript.webp){ width=320 }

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

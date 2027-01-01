# Webový portál zařízení

Portál je webová stránka, která běží přímo v zařízení. Přehrajete a stáhnete v ní nahrávky a změníte nastavení.

## Přihlášení { #prihlaseni }

1. V zařízení otevřete **MENU → Portál**. Stiskem dolního tlačítka zobrazíte QR kód s adresou.
2. Adresu otevřete v prohlížeči. Počítač nebo telefon musí být ve stejné síti jako zařízení.
3. Přihlaste se jménem `admin` a heslem z displeje.

Každé zařízení si při prvním spuštění vytvoří vlastní náhodné heslo. Když si nastavíte jiné, displej ukáže jen `vlastní`.

!!! warning "Spojení není šifrované"
    Portál běží přes HTTP. Používejte ho jen v síti, které věříte.

## Nahrávky { #nahravky }

![Seznam nahrávek v portálu s hledáním a filtrem podle typu](../assets/go/portal-recordings.webp){ width=560 }

Seznam řadí nahrávky od nejnovější a jde v něm:

- filtrovat podle [typu](#typy),
- **hledat v přepisech**, i bez diakritiky,
- otevřít detail, přečíst a zkopírovat přepis,
- [přehrát zvuk](#prehravani) přímo v prohlížeči,
- stáhnout zvuk (WAV) nebo přepis (TXT),
- [smazat nahrávku](recordings.md#mazani) nebo získat smazaný přepis znovu.

## Přehrávání { #prehravani }

![Detail nahrávky s přehrávačem, tlačítky ke stažení a přepisem](../assets/go/portal-recording.webp){ width=560 }

Přehrávač je v detailu nahrávky, vedle data a velikosti tam najdete i její délku. V nahrávce můžete libovolně přetáčet, i když je dlouhá. Zvuk hraje v počítači nebo telefonu, ne v zařízení.

- **Zařízení má přednost.** Když začnete nahrávat, uspíte ho nebo ho restartujete, zvuk se přestane načítat. Prohlížeč může ještě chvíli hrát to, co už má stažené. Pak stránku načtěte znovu.
- **Při stahování se nepřehrává.** Zařízení posílá vždy jen jeden zvuk, a to i když stahuje někdo jiný. Detail nahrávky ukáže, co se stahuje a kolik procent je hotovo. Tlačítkem **Zastavit stahování** ho ukončíte.
- **Odkaz na zvuk po čase vyprší:** pro přehrávání za 6 hodin, pro stažení za hodinu a vždy po restartu zařízení. Stačí načíst stránku znovu.

!!! tip "Stahování na iPhonu"
    Na iPhonu může stahování běžet dál, i když stránku zavřete. Když se jinde zvuk nenačítá, podívejte se do detailu nahrávky, jestli se něco nestahuje.

## Nastavení { #nastaveni }

![Začátek stránky Nastavení](../assets/go/portal-settings.webp){ width=560 }

| Volba | Výchozí | Rozsah a význam |
|---|---|---|
| [Jazyk](#jazyk) | angličtina u nového zařízení | Čeština nebo angličtina |
| Orientace displeje | Levák | Pravák otočí obraz o 180° |
| Zisk mikrofonu | 34,5 dB | 0 až 42 dB. Vyšší zisk je hlasitější, ale přidá šum. |
| Zesílení nahrávky | 15 dB | 1 až 24 dB, 0 = vypnuto. Pomáhá u tiché řeči, zesílí ale i šum v pozadí. Platí pro nové nahrávky. |
| Nejdelší nahrávka | 120 min | 10 až 240 min |
| Zhasnout displej při nahrávání | 15 s | 5 až 600 s, 0 = nezhasínat |
| Zhasnout displej při nečinnosti | 60 s | 10 až 3600 s, 0 = nezhasínat |
| Uspat při nečinnosti | 10 min | 1 až 240 min, 0 = vypnuto |
| Tlumit cvakání tlačítek | Zapnuto | Ztlumí v nahrávce cvaknutí tlačítka. Kousek slova řečeného přesně v tu chvíli se může ztratit. Platí pro nové nahrávky. |
| Nové heslo portálu | heslo zařízení | 8 až 47 znaků bez mezer a diakritiky |
| Webový portál | Zapnutý | Vypnutý portál zapnete už jen v souboru [`device.txt`](configuration.md#device-txt) na kartě |

Po uložení se zařízení restartuje. Během nahrávání nebo odesílání nastavení uložit nejde, zkuste to za chvíli.

## Jazyk { #jazyk }

Displej i portál umí česky a anglicky. Jazyk vyberete v **Nastavení → Jazyk** a potvrdíte **Uložit a restartovat**. Při prvním nastavování WiFi ho přepnete tlačítkem nahoře na stránce, bez restartu.

Jazyk zařízení nemá vliv na přepisy. Jakou řečí se mluví v nahrávkách, určuje `language` v souboru [`server.txt`](configuration.md#server-txt).

## Typy nahrávek { #typy }

![Stránka Typy nahrávek s typy Meeting a Todo](../assets/go/portal-types.webp){ width=560 }

V **Nastavení → Typy nahrávek** si typy upravíte podle sebe. Může jich být nejvýš 8 a aspoň jeden musí zůstat. Smazat jde i `Meeting` a `Todo`.

- **Název** má 1 až 16 znaků: písmena bez diakritiky, číslice, mezera, `-` a `_`.
- **Ukládat zvuk na serveru:** když volbu vypnete, InkScriptio zvuk po úspěšném přepisu smaže. Na SD kartě zůstane vždy.
- **Přidat typ** přidá nový řádek.
- **Smazat typ** označí typ ke smazání, **Vrátit** to zruší.

Změny platí až po stisku **Uložit a restartovat**. Během nahrávání nebo odesílání uložit nejdou.

Změna platí jen pro nové nahrávky, starší si nechají svůj štítek i volbu ukládání zvuku. Smazání typu nesmaže žádnou nahrávku: jeho nahrávky zmizí ze seznamu na displeji a v portálu je najdete pod **Ostatní**.

!!! note "Seznam typů je na SD kartě"
    Na nové kartě se vytvoří znovu `Meeting` a `Todo`. Vlastní typy pak nastavte znovu.

## Server { #server }

Vyberte službu, zadejte adresu a token. Uložený token portál z bezpečnostních důvodů nikdy neukáže, jen napíše, že je uložený. Při změně adresy nebo služby ho InkScriptio vyžaduje znovu, aby se starý token neposlal na jiný server.

## Změna WiFi { #zmena-wifi }

Na stránce nastavení zvolte **Změnit WiFi**, vyberte síť a zadejte heslo. Když se připojení nepovede, zařízení spustí znovu síť InkScriptio-Go-Setup. Pokud máte na kartě `wifi.txt`, má síť z něj přednost.

# Webový portál zařízení

Portál je webová stránka, která běží přímo v zařízení. Stáhnete z ní nahrávky a změníte nastavení.

## Přihlášení { #prihlaseni }

1. V zařízení otevřete **MENU → Portal**. Stiskem **+/KEY** zobrazíte QR kód s adresou.
2. Adresu otevřete v prohlížeči. Počítač nebo telefon musí být ve stejné síti jako zařízení.
3. Přihlaste se jménem `admin` a heslem z displeje.

Každé zařízení si při prvním spuštění vytvoří vlastní náhodné heslo. Když si nastavíte jiné, displej ukáže jen `vlastni`.

!!! warning "Spojení není šifrované"
    Portál běží přes HTTP. Používejte ho jen v síti, které věříte.

## Nahrávky { #nahravky }

Seznam řadí nahrávky od nejnovější a jde v něm:

- filtrovat schůzky a úkoly,
- **hledat v přepisech**, i bez diakritiky,
- otevřít detail, přečíst a zkopírovat přepis,
- stáhnout zvuk (WAV) nebo přepis (TXT),
- [smazat nahrávku](recordings.md#mazani) nebo získat smazaný přepis znovu.

## Nastavení { #nastaveni }

| Volba | Výchozí | Rozsah a význam |
|---|---|---|
| Orientace displeje | Levák | Pravák otočí obraz o 180° |
| Zisk mikrofonu | 34,5 dB | 0 až 42 dB. Vyšší zisk je hlasitější, ale přidá šum. |
| Nejdelší nahrávka | 120 min | 10 až 240 min |
| Zhasnout displej při nahrávání | 15 s | 5 až 600 s, 0 = nezhasínat |
| Zhasnout displej při nečinnosti | 60 s | 10 až 3600 s, 0 = nezhasínat |
| Uspat při nečinnosti | 10 min | 1 až 240 min, 0 = vypnuto |
| Nové heslo portálu | heslo zařízení | 8 až 47 znaků bez mezer a diakritiky |
| Webový portál | Zapnutý | Vypnutý portál zapnete už jen v souboru [`device.txt`](configuration.md#device-txt) na kartě |

Po uložení se zařízení restartuje. Během nahrávání nebo odesílání nastavení uložit nejde, zkuste to za chvíli.

## Server { #server }

Vyberte službu, zadejte adresu a token. Uložený token portál z bezpečnostních důvodů nikdy neukáže, jen napíše, že je uložený. Při změně adresy nebo služby ho InkScriptio vyžaduje znovu, aby se starý token neposlal na jiný server.

## Změna WiFi { #zmena-wifi }

Na stránce nastavení zvolte **Zmenit WiFi**, vyberte síť a zadejte heslo. Když se připojení nepovede, zařízení spustí znovu síť InkScriptio-Go-Setup. Pokud máte na kartě `wifi.txt`, má síť z něj přednost.

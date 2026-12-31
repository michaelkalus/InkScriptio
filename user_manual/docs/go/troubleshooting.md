# Řešení potíží

## Zařízení nejde zapnout nebo má černý displej { #cerny-displej }

1. Stiskněte **PWR**. Zhasnutý displej se rozsvítí a spící zařízení se probudí.
2. Připojte nabíječku a po chvíli to zkuste znovu.
3. Odpojte USB kabel a znovu ho připojte.
4. Když to nepomůže, otevřete [stránku instalace](https://inkscriptio.cz/cs/go), připojte zařízení a spusťte instalaci znovu.

## Počítač zařízení nevidí { #zarizeni-neni-v-seznamu }

Nejčastěji je to kabelem, který umí jen nabíjet. Zkuste jiný a připojte ho přímo do počítače, ne přes rozbočovač. Spící zařízení se v seznamu také neukáže, probuďte ho tlačítkem **PWR**. Když se připojení nedaří ani tak, stránka instalace nabídne ruční nahrávací režim s postupem.

## Zařízení mluví jiným jazykem { #jazyk }

V portálu otevřete **Settings** (Nastavení), v poli **Language** vyberte jazyk a zvolte **Save and restart** (Uložit a restartovat). Podrobnosti jsou v části [Jazyk](portal.md#jazyk).

## Zařízení nevidí SD kartu { #sd-karta }

Displej hlásí `CHYBÍ KARTA` nebo `KARTA NEJDE ČÍST`. Kartu vyndejte a znovu vložte, zařízení se pak samo restartuje. Karta musí být naformátovaná na **FAT32**. Karty větší než 32 GB bývají z obchodu ve formátu exFAT, který zařízení nepodporuje.

!!! warning "Formátování smaže všechno na kartě"
    Nahrávky si předtím zkopírujte do počítače.

## WiFi se nepřipojí { #wifi }

- Zařízení umí jen sítě 2,4 GHz.
- Po delším výpadku WiFi se zařízení samo znovu připojit nemusí. Uspěte ho podržením horního nebo dolního tlačítka a probuďte tlačítkem **PWR**.
- Pokud máte na kartě `wifi.txt`, má přednost. Zkontrolujte, jestli v něm není stará síť.
- Když displej ukazuje síť **InkScriptio-Go-Setup**, nastavte WiFi [znovu](start.md#wifi).

## Neznám heslo portálu { #heslo-portalu }

Heslo ukazuje **MENU → Portál**. Když je tam `vlastní`, nastavil ho někdo ručně: v počítači smažte ze souboru `device.txt` na SD kartě řádek `web_pass=` a zařízení restartujte. Platit pak bude heslo z displeje.

## Chyba přepisu { #prepis-selhal }

Nahrávka zůstává na kartě. Výpadky sítě a serveru zařízení opakuje samo, po opakovaném neúspěchu zhruba za hodinu. Když server nahrávku odmítne, zkontrolujte:

- **Adresu a token** na stránce Server v portálu. Po jejich změně se nahrávky odešlou znovu.
- **Oprávnění klíče.** Musí mít `upload` a nesmí být zrušený.
- **Délku nahrávky.** Nad výchozí limit InkScriptia se nevejde záznam delší než asi 1 h 49 min, viz [limit serveru](recordings.md).

Pokud jste chybu opravili jen na serveru, například zvýšením limitu, smažte v počítači z karty soubor `system/rec_NNNN.err` s číslem nahrávky. Zařízení ji pak odešle znovu.

## Přepis je prázdný nebo nesmyslný { #spatny-prepis }

Nejčastěji je řeč slabá nebo je kolem hluk. Dejte zařízení blíž k mluvčím a sledujte [ukazatel mikrofonu](controls.md#mikrofon). Nahrávku si [přehrajte v portálu](portal.md#prehravani). Zkontrolujte i jazyk nahrávek v souboru [`server.txt`](configuration.md#server-txt).

## Nahrávku nejde v portálu přehrát { #prehravani }

- **Spí zařízení?** Probuďte ho tlačítkem **PWR** a stránku načtěte znovu.
- **Právě nahrává?** Počkejte, až nahrávka skončí, a stránku načtěte znovu.
- **Stahuje se jiný zvuk?** Detail nahrávky to ukáže. Počkejte, nebo zvolte **Zastavit stahování**.
- **Máte stránku otevřenou dlouho?** Odkaz na zvuk mohl vypršet, načtěte ji znovu.

## Displej ukazuje Memory error { #chyba-pameti }

To znamená chybu paměti: zařízení neumí přečíst uložené nastavení, tedy ani zvolený jazyk, a proto je nadpis vždy anglicky. Nahrávky na kartě jsou v pořádku. Na [stránce instalace](https://inkscriptio.cz/cs/go) zvolte čistou instalaci a WiFi pak nastavte znovu.

## Displej ukazuje SOUBORY V KOŘENI { #soubory-v-koreni }

Na kartě jsou nahrávky ze staršího firmwaru, který je neukládal do složek. Zařízení je nemaže ani neodesílá. V počítači kartu nejdřív zálohujte a pak je přesuňte skriptem `sd-presun.sh` ze zdrojového kódu firmwaru.

## Předávám zařízení někomu jinému { #predani }

Udělejte na [stránce instalace](https://inkscriptio.cz/cs/go) **čistou instalaci**, která smaže uloženou WiFi. Kartu vyndejte nebo naformátujte, protože jsou na ní nahrávky, token i vlastní heslo. V InkScriptiu [zrušte API klíč](../user/api.md) zařízení.

## Nic nepomohlo

Napište do [Issues projektu InkScriptio](https://github.com/michaelkalus/InkScriptio/issues) a do názvu dejte „InkScriptio Go“. Přidejte verzi z **MENU → Info**. Hesla ani tokeny do hlášení nevkládejte.

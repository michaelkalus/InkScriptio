# Začínáme s InkScriptio Go

Než začnete, podívejte se, [co budete potřebovat](index.md#co-budete-potrebovat). SD kartu vložte do vypnutého zařízení.

## 1. Nainstalujte firmware { #instalace }

1. Na počítači otevřete v prohlížeči Chrome nebo Edge stránku [inkscriptio.cz/cs/go](https://inkscriptio.cz/cs/go).
2. Připojte zařízení datovým kabelem a zapněte ho tlačítkem **PWR**.
3. Klikněte na **Připojit zařízení** a v okně prohlížeče vyberte *USB JTAG/serial debug unit*.
4. Postupujte podle průvodce. Kabel neodpojujte, dokud stránka nenapíše, že je hotovo.

Instalace po vás nechce žádné heslo ani token. První instalace smaže celou paměť zařízení včetně továrního programu, SD kartu nechá beze změny.

Chcete firmware upravit nebo si ho sestavit sami? Postup je na stránce [Sestavení ze zdroje](build.md).

## 2. Připojte WiFi { #wifi }

Nenastavené zařízení vytvoří vlastní síť **InkScriptio-Go-Setup**. Její heslo ukazuje na displeji na řádku `Heslo` a každý kus má jiné. Nové zařízení mluví anglicky, heslo je pak na řádku `Password`.

1. Připojte se k síti InkScriptio-Go-Setup telefonem nebo počítačem.
2. Stránka nastavení se na telefonu obvykle otevře sama. Jinak otevřete `http://192.168.4.1`.
3. Nahoře na stránce klepněte na **Čeština**. Přepne se hned stránka i displej.
4. Klepněte na svou WiFi, zadejte její heslo a zvolte **Uložit a připojit**.

Zařízení se restartuje a připojí. Jazyk můžete kdykoli změnit v [portálu](portal.md#jazyk). Na displeji pak uvidíte jeho IP adresu.

!!! tip "Připojení přes QR kód"
    V zařízení otevřete **MENU → Portál** a stiskněte dolní tlačítko. Displej ukáže QR kód pro připojení k síti a po dalším stisku QR kód s adresou stránky.

Raději bez telefonu? Zapište síť na kartu do souboru [`wifi.txt`](configuration.md#wifi-txt).

## 3. Vytvořte API klíč v InkScriptiu { #api-klic }

1. API musí být na serveru zapnuté. Zajistí to [správce](../admin/site-settings.md#api).
2. V InkScriptiu otevřete **Nastavení → API klíče**.
3. Vytvořte klíč s oprávněním pro nahrávání (`upload`) a hned si ho zkopírujte, zobrazí se jen jednou. Podrobnosti jsou na stránce [API přístup](../user/api.md).

Pro každé zařízení vytvořte vlastní klíč. Když ho ztratíte, zrušíte jen ten jeden.

## 4. Nastavte server { #server }

1. V zařízení otevřete **MENU → Portál**: krátce stiskněte **PWR**, dolním tlačítkem přejděte na Portál a potvrďte **PWR**. Displej ukáže adresu, jméno `admin` a heslo.
2. Adresu otevřete v prohlížeči ve stejné WiFi a přihlaste se.
3. Klikněte na **Server** a vyberte službu InkScriptio.
4. Vyplňte adresu serveru (začíná `https://`) a jako token vložte API klíč.
5. Zvolte **Uložit a restartovat**.

Místo InkScriptia můžete použít i [jiný přepisovač](configuration.md#jiny-prepisovac) nebo [přímo OpenAI](configuration.md#openai).

## 5. Pořiďte první nahrávku { #prvni-nahravka }

1. Podržte **PWR**, dokud se na displeji neobjeví nahrávání a běžící čas.
2. Něco řekněte. Ukazatel mikrofonu by měl hlásit `ZVUK DOBRÝ`.
3. Dalším podržením **PWR** nahrávání ukončíte.

![Displej při nahrávání: běžící čas, ukazatel mikrofonu a hláška ZVUK DOBRÝ](../assets/go/recording.webp){ width=320 }

Displej postupně ukáže `ODESÍLÁM`, `PŘEPIS` a `HOTOVO`. Přepis pak najdete v **MENU → Nahrávky**.

## Aktualizace firmwaru { #aktualizace }

Otevřete stejnou [stránku instalace](https://inkscriptio.cz/cs/go) a připojte zařízení. Stránka pozná, jakou verzi v něm máte, a nabídne aktualizaci. Nastavení i nahrávky zůstanou. Nainstalovanou verzi ukazuje **MENU → Info** a patička portálu.

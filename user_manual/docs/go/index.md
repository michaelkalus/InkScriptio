# InkScriptio Go

InkScriptio Go je kapesní nahrávač schůzek a hlasových poznámek. Nahrává na SD kartu, nahrávku pošle přes WiFi na server, který si zvolíte, a hotový přepis uloží zpátky do zařízení. Je to otevřený firmware pro běžně prodávanou desku Waveshare, takže si zařízení připravíte sami.

![InkScriptio Go v bílém krytu s domovskou obrazovkou](../assets/go/home.webp){ width=320 }

!!! warning "Souhlas s nahráváním"
    Před nahráváním schůzky informujte všechny účastníky a získejte jejich souhlas. Ověřte si pravidla, která se na vás vztahují.

## Jak to funguje

1. Podržíte tlačítko **PWR** a zařízení nahrává na SD kartu. WiFi k tomu nepotřebuje.
2. Po ukončení se nahrávka zařadí do fronty a odešle se, jakmile je k dispozici WiFi a server.
3. Server nahrávku přepíše. V InkScriptiu ji najdete mezi svými přepisy.
4. Text přepisu si zařízení stáhne na SD kartu. Přečtete ho na displeji nebo ve [webovém portálu zařízení](portal.md).

## Co budete potřebovat { #co-budete-potrebovat }

| Věc | Na co si dát pozor |
|---|---|
| Deska **Waveshare ESP32-S3-LCD-1.54** | Jen varianta **bez dotyku**. Když je na štítku slovo Touch, jde o dotykovou variantu a ta zatím podporovaná není. Varianta s `-EN` na konci názvu je bez baterie. |
| Karta microSD | Naformátovaná na **FAT32**. Karty do 32 GB tak obvykle jsou už z obchodu. |
| Datový kabel USB-C | Některé kabely umí jen nabíjet a k instalaci nestačí. |
| Počítač s Chrome nebo Edge | Jen pro instalaci a aktualizaci firmwaru. |
| WiFi 2,4 GHz | Síť 5 GHz zařízení nevidí. |
| Server pro přepis | Vlastní InkScriptio s adresou `https://`, nebo [jiný přepisovač](configuration.md#jiny-prepisovac) s rozhraním kompatibilním s OpenAI. |

## Kolik se toho vejde

Hodina zvuku zabere asi 110 MB, na kartu 32 GB se tedy vejde přes 250 hodin.

Při našem testu zařízení na jedno nabití nepřetržitě nahrávalo 8 h 15 min se zhasnutým displejem. Jde o jedno měření na jednom kusu, ne o záruku. Výsledek ovlivňuje stav baterie, teplota, používání displeje, WiFi i odesílání nahrávek.

## Kam putují vaše data { #soukromi }

- **Zvuk dostane jen server, který nastavíte.** Jestli použije lokální modely, nebo cloudovou službu, určuje nastavení toho serveru.
- **Spojení s InkScriptiem jde vždy přes HTTPS.** U jiného přepisovače můžete výslovně povolit nešifrované HTTP. Používejte ho jen ve vlastní síti nebo VPN.
- **SD karta není šifrovaná.** Nahrávky, přepisy, token serveru i heslo ve `wifi.txt` přečte každý, kdo má kartu v ruce.
- **Portál zařízení běží přes HTTP.** Používejte ho v síti, které věříte, nebo ho [vypněte](portal.md#nastaveni).

## Kde pokračovat

- [Začínáme](start.md): instalace, WiFi, server a první nahrávka.
- [Ovládání](controls.md): tlačítka, menu a hlášky na displeji.
- [Nahrávky a přepisy](recordings.md): odesílání, stavy a mazání.
- [Webový portál](portal.md): přehrávání, stahování, hledání a nastavení z prohlížeče.
- [Soubory na SD kartě](configuration.md): nastavení bez portálu a jiný přepisovač.
- [Řešení potíží](troubleshooting.md)
- [Sestavení ze zdroje](build.md): vlastní firmware z GitHubu.

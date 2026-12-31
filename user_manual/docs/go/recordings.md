# Nahrávky a přepisy

## Jak se nahrává

Zvuk se průběžně ukládá na SD kartu (WAV, 16 kHz, mono). Zařízení nahrává i bez WiFi a bez nastaveného serveru.

- **Nejdelší nahrávka** je ve výchozím nastavení 2 hodiny. Pak se uloží a sama nová nezačne. Změníte to v [portálu](portal.md#nastaveni) na 10 minut až 4 hodiny.
- **Výpadek napájení:** přerušená nahrávka se po dalším startu zachrání. Ztratit se může posledních asi 10 sekund.
- **Slabá baterie:** nahrávka se řádně ukončí a uloží.

!!! warning "Limit serveru"
    InkScriptio ve výchozím nastavení přijme přes API nejvýš 200 MB, tedy asi **1 h 49 min** záznamu. Pro delší nahrávky musí správce zvýšit [`API_MAX_UPLOAD_MB`](../admin/configuration.md). Nahrávka, kterou server odmítne, zůstane na kartě.

## Odeslání a přepis { #odeslani }

Nahrávky se odesílají samy, jedna po druhé. Bez WiFi čekají na kartě. Když spojení vypadne a samo se neobnoví, zařízení uspěte podržením horního nebo dolního tlačítka a probuďte tlačítkem **PWR**.

V InkScriptiu nahrávka dostane název podle [názvu zařízení](configuration.md#server-txt) a čísla, například `noter-01 rec_0074`, a [štítek podle typu](controls.md#typy). Přepis se v zařízení uloží jako prostý text. Pozdější úpravy v InkScriptiu se do zařízení nepřenášejí.

## Stavy nahrávek { #stavy }

| Stav | Co znamená | Co dělat |
|---|---|---|
| Bez označení | Přepis je v zařízení | Nic |
| Čeká na přepis | Nahrávka čeká na odeslání nebo na server | Zkontrolujte WiFi a server, jinak jen počkejte |
| Chyba přepisu | Odeslání nebo přepis se nepovedl | Viz [Řešení potíží](troubleshooting.md#prepis-selhal) |
| Přepis je na webu | Server nahrávku má, zařízení text nestáhlo | Otevřete ji v InkScriptiu |
| Bez přepisu | Přepis jste v zařízení smazali nebo je poškozený pomocný soubor | V detailu v portálu případně zvolte **Získat přepis znovu** |

## Mazání { #mazani }

Mazat jde v portálu v detailu nahrávky tlačítkem **Smazat...**:

- **Vše** smaže zvuk i přepis,
- **Jen zvuk** uvolní místo na kartě a přepis nechá,
- **Jen přepis** nechá zvuk, který se už sám znovu neodešle.

Maže se **jen ze zařízení**. Co je na serveru, tam zůstane a smažete to v InkScriptiu. Nahrávku, která na přepis teprve čeká, portál smazat nedovolí.

## Kde jsou soubory { #soubory }

| Složka na SD kartě | Obsah |
|---|---|
| `recordings` | Zvuk: `rec_0052.wav`; úkoly ze staršího firmwaru `task_0007.wav` |
| `transcripts` | Přepisy: `rec_0052.txt` |
| `system` | Pomocné soubory zařízení |

Kartu můžete vložit do počítače a soubory zkopírovat. Soubory nepřejmenovávejte a před vytažením kartu v počítači bezpečně odpojte.

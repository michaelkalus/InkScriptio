# Sestavení firmwaru ze zdroje

Nejsnazší je [instalace z prohlížeče](start.md#instalace) a pro běžné používání stačí. Vlastní sestavení se hodí, když chcete firmware upravit, zkontrolovat nebo vyzkoušet rozpracovanou verzi.

## Co budete potřebovat { #potreby }

- Desku a datový kabel podle [přehledu](index.md#co-budete-potrebovat).
- **ESP-IDF v5.5.5**, vývojové prostředí výrobce čipu. S jinou verzí projekt nezkoušíme.
- Git a několik GB volného místa.

Projekt je pro ESP-IDF. V Arduino IDE ho otevřít nejde.

!!! tip "Umístění složek"
    ESP-IDF i projekt uložte do krátké cesty bez mezer a diakritiky, například `C:\esp` nebo `~/esp`. S mezerami v cestě sestavení nefunguje.

## Příkazová řádka { #prikazova-radka }

### 1. Nainstalujte ESP-IDF

=== "macOS a Linux"

    Nejdřív nainstalujte balíčky, které pro váš systém uvádí [návod Espressif](https://docs.espressif.com/projects/esp-idf/en/v5.5.5/esp32s3/get-started/linux-macos-setup.html). Pak:

    ```sh
    mkdir -p ~/esp
    cd ~/esp
    git clone -b v5.5.5 --recursive https://github.com/espressif/esp-idf.git
    cd esp-idf
    ./install.sh esp32s3
    . ./export.sh
    ```

    Poslední příkaz připraví jen otevřený terminál. V každém novém spusťte `. ~/esp/esp-idf/export.sh`.

=== "Windows"

    Použijte instalátor podle [návodu Espressif](https://docs.espressif.com/projects/esp-idf/en/v5.5.5/esp32s3/get-started/windows-setup.html) a vyberte v něm verzi 5.5.5. Další příkazy pište do okna **ESP-IDF Command Prompt**, které najdete v nabídce Start.

### 2. Stáhněte a sestavte firmware

```sh
git clone https://github.com/michaelkalus/InkScriptio-Go.git
cd InkScriptio-Go
idf.py set-target esp32s3
idf.py build
```

Větev `main` odpovídá vydaným verzím. Rozpracovanou verzi dostanete příkazem `git switch dev`. `set-target` stačí spustit jednou; vytvoří soubor `sdkconfig` s nastavením sestavení. Knihovny se stáhnou samy.

### 3. Nahrajte ho do zařízení { #nahrani }

Zařízení zapněte, připojte kabelem a spusťte:

```sh
idf.py -p PORT flash monitor
```

| Systém | Jak vypadá `PORT` |
|---|---|
| macOS | `/dev/cu.usbmodem…`, vypíše ho `ls /dev/cu.usbmodem*` |
| Linux | obvykle `/dev/ttyACM0` |
| Windows | `COM3` a podobně, najdete ho ve Správci zařízení |

Příkaz firmware nahraje, zařízení restartuje a začne vypisovat jeho záznam. Ukončíte ho klávesami ++ctrl+bracket-right++. WiFi a ostatní nastavení v zařízení zůstane, stejně jako SD karta.

!!! warning "Před prvním nahráním smažte paměť"
    Pokud je v desce tovární nebo cizí firmware, spusťte nejdřív `idf.py -p PORT erase-flash`. Smaže celou paměť zařízení včetně nastavení, SD karty se nedotkne.

## Visual Studio Code { #vscode }

Kdo nechce pracovat v příkazové řádce, může použít VS Code s rozšířením od Espressif:

1. Nainstalujte rozšíření **ESP-IDF** (`espressif.esp-idf-extension`).
2. Otevřete paletu příkazů (**View → Command Palette**) a spusťte **ESP-IDF: Open ESP-IDF Installation Manager**. Nainstalujte ESP-IDF 5.5.5. Pokud ho správce nenabízí, nainstalujte ho postupem pro příkazovou řádku.
3. Příkazem **ESP-IDF: Select Current ESP-IDF Version** vyberte verzi 5.5.5.
4. Stáhněte projekt z GitHubu a otevřete ho příkazem **ESP-IDF: Import ESP-IDF Project**.
5. Příkazem **ESP-IDF: Set Espressif Device Target** zvolte `esp32s3`.
6. Připojte zařízení a vyberte port příkazem **ESP-IDF: Select Port to Use**.
7. Spusťte **ESP-IDF: Build, Flash and Start a Monitor on Your Device**.

Podrobnosti a řešení potíží s rozšířením jsou v [jeho dokumentaci](https://docs.espressif.com/projects/vscode-esp-idf-extension/en/latest/). Starší Espressif-IDE založené na Eclipse výrobce pro nové projekty nedoporučuje.

## Potíže se sestavením { #potize }

| Potíž | Co s tím |
|---|---|
| `idf.py` není nalezen | V tomto terminálu není připravené prostředí. Spusťte `export.sh`, na Windows otevřete ESP-IDF Command Prompt. |
| Sestavení hlásí jiný čip nebo malou paměť | Smažte `sdkconfig` a složku `build`, pak znovu spusťte `idf.py set-target esp32s3`. Stejně postupujte po změně `sdkconfig.defaults`. |
| Port není vidět | Zkuste jiný kabel a zařízení probuďte tlačítkem **PWR**. Na Linuxu může chybět oprávnění: přidejte uživatele do skupiny `dialout` (někde `uucp`) a znovu se přihlaste. |
| Port je obsazený | Zavřete monitor, stránku instalace a jiné programy, které se zařízením pracují. |
| Nahrávání se nespustí | Přepněte zařízení do nahrávacího režimu: odpojte kabel, zařízení uspěte podržením **+/KEY**, podržte tlačítko BOOT a připojte kabel. Po nahrání kabel odpojte a znovu připojte. |

## Vlastní verze a návrat zpět { #navrat }

Vlastní sestavení má v **MENU → Info** verzi `0.0.0-dev+` a označení commitu. K vydané verzi se vrátíte na [stránce instalace](https://inkscriptio.cz/cs/go).

Upravenou verzi smíte podle licence MIT šířit dál. Použijte ale vlastní název a logo, licence nezahrnuje značku InkScriptio. Jak poslat úpravu do projektu, popisuje [CONTRIBUTING.md](https://github.com/michaelkalus/InkScriptio-Go/blob/main/CONTRIBUTING.md).

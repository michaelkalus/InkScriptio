# Building the firmware from source

The [browser installation](start.md#instalace) is the easiest route and is enough for everyday use. Build it yourself if you want to change the firmware, inspect it or try a version in development.

## What you need { #potreby }

- The board and a data cable, see the [overview](index.md#co-budete-potrebovat).
- **ESP-IDF v5.5.5**, the chip maker's development framework. We do not test the project with other versions.
- Git and several GB of free space.

The project is built with ESP-IDF. It cannot be opened in the Arduino IDE.

!!! tip "Where to put the folders"
    Keep both ESP-IDF and the project in a short path without spaces or accented letters, such as `C:\esp` or `~/esp`. The build does not work with spaces in the path.

## Command line { #prikazova-radka }

### 1. Install ESP-IDF

=== "macOS and Linux"

    First install the packages that [Espressif's guide](https://docs.espressif.com/projects/esp-idf/en/v5.5.5/esp32s3/get-started/linux-macos-setup.html) lists for your system. Then:

    ```sh
    mkdir -p ~/esp
    cd ~/esp
    git clone -b v5.5.5 --recursive https://github.com/espressif/esp-idf.git
    cd esp-idf
    ./install.sh esp32s3
    . ./export.sh
    ```

    The last command prepares only the open terminal. Run `. ~/esp/esp-idf/export.sh` in every new one.

=== "Windows"

    Use the installer described in [Espressif's guide](https://docs.espressif.com/projects/esp-idf/en/v5.5.5/esp32s3/get-started/windows-setup.html) and choose version 5.5.5 in it. Type the following commands in the **ESP-IDF Command Prompt** window, which you find in the Start menu.

### 2. Download and build the firmware

```sh
git clone https://github.com/michaelkalus/InkScriptio-Go.git
cd InkScriptio-Go
idf.py set-target esp32s3
idf.py build
```

The `main` branch matches the released versions. For the version in development, run `git switch dev`. `set-target` is needed only once; it creates the `sdkconfig` file with the build settings. Libraries are downloaded automatically.

### 3. Load it onto the device { #nahrani }

Switch the device on, connect the cable and run:

```sh
idf.py -p PORT flash monitor
```

| System | What `PORT` looks like |
|---|---|
| macOS | `/dev/cu.usbmodem…`, listed by `ls /dev/cu.usbmodem*` |
| Linux | usually `/dev/ttyACM0` |
| Windows | `COM3` or similar, shown in Device Manager |

The command loads the firmware, restarts the device and starts printing its log. Press ++ctrl+bracket-right++ to quit. Wi-Fi and the other settings stay on the device, and so does the SD card.

!!! warning "Erase the memory before the first load"
    If the board has the factory or other firmware, run `idf.py -p PORT erase-flash` first. It erases the device's whole memory including the settings. It does not touch the SD card.

## Visual Studio Code { #vscode }

If you would rather not use the command line, use VS Code with Espressif's extension:

1. Install the **ESP-IDF** extension (`espressif.esp-idf-extension`).
2. Open the command palette (**View → Command Palette**) and run **ESP-IDF: Open ESP-IDF Installation Manager**. Install ESP-IDF 5.5.5. If the manager does not offer it, install it with the command line steps.
3. Run **ESP-IDF: Select Current ESP-IDF Version** and choose 5.5.5.
4. Download the project from GitHub and open it with **ESP-IDF: Import ESP-IDF Project**.
5. Run **ESP-IDF: Set Espressif Device Target** and choose `esp32s3`.
6. Connect the device and pick its port with **ESP-IDF: Select Port to Use**.
7. Run **ESP-IDF: Build, Flash and Start a Monitor on Your Device**.

See the [extension's documentation](https://docs.espressif.com/projects/vscode-esp-idf-extension/en/latest/) for details and troubleshooting. Espressif does not recommend its older Eclipse-based Espressif-IDE for new projects.

## Build problems { #potize }

| Problem | What to do |
|---|---|
| `idf.py` is not found | The environment is not ready in this terminal. Run `export.sh`, or open the ESP-IDF Command Prompt on Windows. |
| The build reports a different chip or too little memory | Delete `sdkconfig` and the `build` folder, then run `idf.py set-target esp32s3` again. Do the same after changing `sdkconfig.defaults`. |
| The port is not listed | Try another cable and wake the device with **PWR**. On Linux you may lack permission: add your user to the `dialout` group (`uucp` on some systems) and sign in again. |
| The port is busy | Close the monitor, the installation page and other programs that use the device. |
| Loading does not start | Put the device in download mode: unplug the cable, put the device to sleep by holding **+/KEY**, hold the BOOT button and plug the cable in. After loading, unplug the cable and plug it in again. |

## Your own version and going back { #navrat }

In **MENU → Info** your own build shows the version `0.0.0-dev+` followed by the commit. To return to a released version, use the [installation page](https://inkscriptio.cz/en/go).

The MIT License lets you distribute a modified version. Use your own name and logo, though: the licence does not cover the InkScriptio brand. To send a change to the project, see [CONTRIBUTING.md](https://github.com/michaelkalus/InkScriptio-Go/blob/main/CONTRIBUTING.md).

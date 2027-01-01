# Getting started with InkScriptio Go

Before you start, check [what you need](index.md#co-budete-potrebovat). Insert the SD card while the device is off.

## 1. Install the firmware { #instalace }

1. On a computer, open [inkscriptio.cz/en/go](https://inkscriptio.cz/en/go) in Chrome or Edge.
2. Connect the device with a data cable and switch it on with **PWR**.
3. Click the button that connects the device and choose *USB JTAG/serial debug unit* in the browser window.
4. Follow the guide. Do not unplug the cable until the page says it is done.

The installation does not ask for any password or token. The first installation erases the device's whole memory, including the factory program. It does not touch the SD card.

Want to change the firmware or build it yourself? See [Building from source](build.md).

## 2. Connect Wi-Fi { #wifi }

A device that has not been set up creates its own network, **InkScriptio-Go-Setup**. The display shows its password on the `Password` line, and every unit has a different one.

1. Connect a phone or computer to InkScriptio-Go-Setup.
2. On a phone the setup page usually opens on its own. Otherwise open `http://192.168.4.1`.
3. Tap your Wi-Fi, enter its password and choose **Save and connect**. To use Czech instead of English, tap **Čeština** at the top of the page first.

The device restarts and connects. The display then shows its IP address.

!!! tip "Connecting with a QR code"
    On the device, open **MENU → Portal** and press the bottom button. The display shows a QR code for joining the network, and after another press a QR code with the page address.

Prefer not to use a phone? Write the network to a [`wifi.txt`](configuration.md#wifi-txt) file on the card.

## 3. Create an API key in InkScriptio { #api-klic }

1. The API has to be enabled on the server. An [administrator](../admin/site-settings.md#api) does that.
2. In InkScriptio, open **Settings → API Keys**.
3. Create a key with the `upload` permission and copy it right away, because it is shown only once. See [API access](../user/api.md) for details.

Create a separate key for each device. If you lose one, you revoke only that key.

## 4. Set the server { #server }

1. On the device, open **MENU → Portal**: press **PWR** briefly, move to Portal with the bottom button and confirm with **PWR**. The display shows the address, the user name `admin` and the password.
2. Open the address in a browser on the same Wi-Fi and sign in.
3. Click **Server** and choose InkScriptio as the **Service**.
4. Fill in the server **Address** (starting with `https://`) and paste the API key as the token.
5. Choose **Save and restart**.

Instead of InkScriptio you can also use [another transcription server](configuration.md#jiny-prepisovac) or [OpenAI directly](configuration.md#openai).

## 5. Make your first recording { #prvni-nahravka }

1. Hold **PWR** until the display shows recording and a running timer.
2. Say something. The microphone indicator should read `GOOD SOUND`.
3. Hold **PWR** again to stop.

![The display while recording: the running time, the microphone level and the message GOOD SOUND](../assets/go/recording.en.webp){ width=320 }

The display goes through `SENDING`, `TRANSCRIBING` and `DONE`. You then find the transcript in **MENU → Recordings**.

## Updating the firmware { #aktualizace }

Open the same [installation page](https://inkscriptio.cz/en/go) and connect the device. The page recognises the installed version and offers the update. Settings and recordings stay. **MENU → Info** and the portal's footer show the installed version.

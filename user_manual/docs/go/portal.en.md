# The device's web portal

The portal is a web page that runs on the device itself. Use it to download recordings and change settings. Its labels are in Czech.

## Signing in { #prihlaseni }

1. On the device, open **MENU → Portal**. Press **+/KEY** to show a QR code with the address.
2. Open the address in a browser. Your computer or phone has to be on the same network as the device.
3. Sign in as `admin` with the password from the display.

Each device creates its own random password at first start. Once you set a different one, the display shows only `vlastni` (custom).

!!! warning "The connection is not encrypted"
    The portal runs over HTTP. Use it only on a network you trust.

## Recordings { #nahravky }

The list shows the newest recordings first. In it you can:

- filter meetings and tasks,
- **search the transcripts**, with or without diacritics,
- open a detail, read and copy the transcript,
- download the audio (WAV) or the transcript (TXT),
- [delete a recording](recordings.md#mazani) or get a deleted transcript again.

## Settings (*Nastaveni*) { #nastaveni }

| Option | Default | Range and meaning |
|---|---|---|
| *Orientace displeje* (display orientation) | *Levak* (left-handed) | *Pravak* (right-handed) rotates the image by 180° |
| *Zisk mikrofonu* (microphone gain) | 34.5 dB | 0 to 42 dB. A higher gain is louder but adds noise. |
| *Nejdelsi nahravka* (longest recording) | 120 min | 10 to 240 min |
| *Zhasnout displej pri nahravani* (display off while recording) | 15 s | 5 to 600 s, 0 = never |
| *Zhasnout displej pri necinnosti* (display off when idle) | 60 s | 10 to 3600 s, 0 = never |
| *Uspat pri necinnosti* (sleep when idle) | 10 min | 1 to 240 min, 0 = off |
| *Nove heslo portalu* (new portal password) | the device's password | 8 to 47 characters, no spaces or diacritics |
| Web portal | On | Once turned off, it can only be turned on in the [`device.txt`](configuration.md#device-txt) file on the card |

The device restarts after saving. Settings cannot be saved while it is recording or uploading; try again in a moment.

## Server { #server }

Choose the service and enter the address and token. For security the portal never shows a saved token, only that one is saved. When you change the address or service, InkScriptio requires the token again, so that the old one is not sent to a different server.

## Changing Wi-Fi { #zmena-wifi }

On the settings page choose **Zmenit WiFi**, pick a network and enter its password. If the connection fails, the device starts the InkScriptio-Go-Setup network again. If the card holds a `wifi.txt`, the network in it takes priority.

# The device's web portal

The portal is a web page that runs on the device itself. Use it to play and download recordings and change settings.

## Signing in { #prihlaseni }

1. On the device, open **MENU → Portal**. Press the bottom button to show a QR code with the address.
2. Open the address in a browser. Your computer or phone has to be on the same network as the device.
3. Sign in as `admin` with the password from the display.

Each device creates its own random password at first start. Once you set a different one, the display shows only `your own`.

!!! warning "The connection is not encrypted"
    The portal runs over HTTP. Use it only on a network you trust.

## Recordings { #nahravky }

![The list of recordings in the portal with search and a filter by type](../assets/go/portal-recordings.en.webp){ width=560 }

The list shows the newest recordings first. In it you can:

- filter by [type](#typy),
- **search the transcripts**, with or without diacritics,
- open a detail, read and copy the transcript,
- [play the audio](#prehravani) right in the browser,
- download the audio (WAV) or the transcript (TXT),
- [delete a recording](recordings.md#mazani) or get a deleted transcript again.

## Playback { #prehravani }

![A recording's detail with the player, download buttons and transcript](../assets/go/portal-recording.en.webp){ width=560 }

The player is in the recording's detail, where you also find its length next to the date and size. You can jump anywhere in a recording, even a long one. The sound plays on your computer or phone, not on the device.

- **The device goes first.** When you start recording, put it to sleep or restart it, the audio stops loading. The browser may keep playing what it has already loaded for a while. Then load the page again.
- **No playback during a download.** The device sends only one audio file at a time, even when someone else is downloading. The recording's detail shows what is being downloaded and the percentage done. **Stop the download** ends it.
- **Links to the audio expire:** after 6 hours for playback, after an hour for a download, and always when the device restarts. Just load the page again.

!!! tip "Downloading on an iPhone"
    On an iPhone a download may continue even after you close the page. If audio does not load elsewhere, check the recording's detail to see whether something is being downloaded.

## Settings { #nastaveni }

![The start of the Settings page](../assets/go/portal-settings.en.webp){ width=560 }

| Option | Default | Range and meaning |
|---|---|---|
| [Language](#jazyk) | English on a new device | English or Czech |
| Display orientation | Left-handed | Right-handed rotates the image by 180° |
| Microphone gain | 34.5 dB | 0 to 42 dB. A higher gain is louder but adds noise. |
| Recording boost | 15 dB | 1 to 24 dB, 0 = off. Helps with quiet speech, but makes background noise louder too. Applies to new recordings. |
| Longest recording | 120 min | 10 to 240 min |
| Turn the display off while recording | 15 s | 5 to 600 s, 0 = never |
| Turn the display off when idle | 60 s | 10 to 3600 s, 0 = never |
| Sleep when idle | 10 min | 1 to 240 min, 0 = off |
| Lower button clicks | On | Lowers the click of a button in the recording. A bit of a word spoken exactly at that moment can be lost. Applies to new recordings. |
| New portal password | the device's password | 8 to 47 characters, no spaces or diacritics |
| Web portal | On | Once turned off, it can only be turned on in the [`device.txt`](configuration.md#device-txt) file on the card |

The device restarts after saving. Settings cannot be saved while it is recording or uploading; try again in a moment.

## Language { #jazyk }

The display and the portal can be in English or Czech. Choose the language in **Settings → Language** and confirm with **Save and restart**. When you set up Wi-Fi for the first time, switch it with the button at the top of the page, without a restart.

If the portal is in Czech, open **Nastavení**, choose the language in the **Jazyk / Language** field and confirm with **Uložit a restartovat**.

The device's language does not affect transcripts. The language spoken in the recordings is set by `language` in [`server.txt`](configuration.md#server-txt).

## Recording types { #typy }

![The Recording types page with the types Meeting and Todo](../assets/go/portal-types.en.webp){ width=560 }

Under **Settings → Recording types** you can change the types to suit you. There can be up to 8 and at least one has to remain. You can delete `Meeting` and `Todo` too.

- **Name** has 1 to 16 characters: letters without accents, digits, space, `-` and `_`.
- **Keep the audio on the server:** when this is off, InkScriptio deletes the audio after a successful transcription. The audio on the SD card always stays.
- **Add a type** adds a new row.
- **Delete the type** marks the type for deletion, **Undo** cancels it.

Changes apply only after you press **Save and restart**. They cannot be saved while the device is recording or uploading.

A change applies only to new recordings; older ones keep their tag and their audio setting. Deleting a type deletes no recording: its recordings disappear from the list on the display, and in the portal you find them under **Other**.

!!! note "The list of types is on the SD card"
    On a new card `Meeting` and `Todo` are created again. Set up your own types again after changing the card.

## Server { #server }

Choose the service and enter the address and token. For security the portal never shows a saved token, only that one is saved. When you change the address or service, InkScriptio requires the token again, so that the old one is not sent to a different server.

## Changing Wi-Fi { #zmena-wifi }

On the settings page choose **Change Wi-Fi**, pick a network and enter its password. If the connection fails, the device starts the InkScriptio-Go-Setup network again. If the card holds a `wifi.txt`, the network in it takes priority.

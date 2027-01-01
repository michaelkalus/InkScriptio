# InkScriptio Go

InkScriptio Go is a pocket recorder for meetings and voice notes. It records to an SD card, sends the recording over Wi-Fi to a server you choose, and saves the finished transcript back on the device. It is open firmware for an off-the-shelf Waveshare board, so you set the device up yourself.

![InkScriptio Go in a white case showing the home screen](../assets/go/home.webp){ width=320 }

!!! warning "Consent to recording"
    Before recording a meeting, inform all participants and obtain their consent. Check the rules that apply to you.

!!! info "English and Czech"
    The display and the device's web portal are in English or Czech. This guide quotes the English labels. If your device shows Czech, [switch the language](portal.md#jazyk).

## How it works

1. You hold **PWR** and the device records to the SD card. It does not need Wi-Fi for that.
2. When you stop, the recording joins a queue and is sent as soon as Wi-Fi and the server are available.
3. The server transcribes it. In InkScriptio you find it among your transcriptions.
4. The device downloads the text to the SD card. Read it on the display or in the [device's web portal](portal.md).

## What you need { #co-budete-potrebovat }

| Item | What to watch for |
|---|---|
| **Waveshare ESP32-S3-LCD-1.54** board | Only the **non-touch** variant. If the label says Touch, it is the touch variant, which is not supported yet. The variant ending in `-EN` comes without a battery. |
| microSD card | Formatted as **FAT32**. Cards up to 32 GB usually come that way. |
| USB-C data cable | Some cables only charge and cannot be used for the installation. |
| Computer with Chrome or Edge | Only for installing and updating the firmware. |
| 2.4 GHz Wi-Fi | The device cannot see 5 GHz networks. |
| Transcription server | Your own InkScriptio with an `https://` address, or [another transcription server](configuration.md#jiny-prepisovac) with an OpenAI-compatible interface. |

## How much fits

One hour of audio takes about 110 MB, so a 32 GB card holds over 250 hours.

In our test the device recorded continuously for 8 h 15 min on one charge with the display off. That is a single measurement on one unit, not a guarantee. Battery condition, temperature, display use, Wi-Fi and uploads all affect the result.

## Where your data goes { #soukromi }

- **Only the server you set receives the audio.** Whether it uses local models or a cloud service depends on that server's settings.
- **The connection to InkScriptio always uses HTTPS.** For another transcription server you can explicitly allow unencrypted HTTP. Use it only on your own network or a VPN.
- **The SD card is not encrypted.** Anyone holding the card can read the recordings, transcripts, the server token and the password in `wifi.txt`.
- **The device's portal runs over HTTP.** Use it on a network you trust, or [turn it off](portal.md#nastaveni).

## Where next

- [Getting started](start.md): installation, Wi-Fi, server and the first recording.
- [Controls](controls.md): buttons, menu and display messages.
- [Recordings and transcripts](recordings.md): uploading, states and deleting.
- [Web portal](portal.md): playback, downloads, search and settings in a browser.
- [Files on the SD card](configuration.md): settings without the portal, and other transcription servers.
- [Troubleshooting](troubleshooting.md)
- [Building from source](build.md): your own firmware from GitHub.

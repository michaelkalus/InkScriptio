# Recordings and transcripts

## How recording works

Audio is saved to the SD card as you go (WAV, 16 kHz, mono). The device records even without Wi-Fi and without a server.

- **The longest recording** is 2 hours by default. It is then saved, and a new one does not start on its own. You can change this in the [portal](portal.md#nastaveni) to anything from 10 minutes to 4 hours.
- **Power loss:** an interrupted recording is recovered at the next start. About the last 10 seconds may be lost.
- **Low battery:** the recording is ended properly and saved.

!!! warning "Server limit"
    By default InkScriptio accepts at most 200 MB through the API, which is about **1 h 49 min** of audio. For longer recordings an administrator has to raise [`API_MAX_UPLOAD_MB`](../admin/configuration.md). A recording the server rejects stays on the card.

## Uploading and transcribing { #odeslani }

Recordings are sent automatically, one after another. Without Wi-Fi they wait on the card. If the connection drops and does not come back on its own, put the device to sleep by holding **+/KEY** and wake it with **PWR**.

In InkScriptio the recording is named after the [device name](configuration.md#server-txt) and its number, for example `noter-01 rec_0074`, and gets a [tag based on its type](controls.md#typy). The device saves the transcript as plain text. Later edits in InkScriptio are not copied to the device.

## Recording states { #stavy }

| State | Meaning | What to do |
|---|---|---|
| Done | The transcript is on the device | Nothing |
| *Ceka na prepis* | Waiting to be sent or for the server | Check Wi-Fi and the server, otherwise just wait |
| *Prepis selhal* | Uploading or transcribing failed | See [Troubleshooting](troubleshooting.md#prepis-selhal) |
| *Prepis je na webu* | The server has the recording, the device did not download the text | Open it in InkScriptio |
| *Bez prepisu* | You deleted the transcript from the device, or a helper file is damaged | If you want it back, choose **Ziskat prepis znovu** (get the transcript again) in the portal's detail |

## Deleting { #mazani }

Delete in the portal, in the recording's detail, with **Smazat...**:

- **Vse** (everything) deletes the audio and the transcript,
- **Jen zvuk** (audio only) frees space on the card and keeps the transcript,
- **Jen prepis** (transcript only) keeps the audio, which is not sent again on its own.

This deletes **only from the device**. Whatever is on the server stays there; delete it in InkScriptio. The portal does not let you delete a recording that is still waiting for its transcript.

## Where the files are { #soubory }

| Folder on the SD card | Contents |
|---|---|
| `recordings` | Audio: `rec_0052.wav`; tasks made by older firmware `task_0007.wav` |
| `transcripts` | Transcripts: `rec_0052.txt` |
| `system` | The device's helper files |

You can put the card in a computer and copy the files. Do not rename them, and eject the card safely before removing it.

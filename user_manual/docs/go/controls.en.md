# Controls

The device has two buttons to work with: **PWR** and **+/KEY**.

## Buttons

| Action | Button |
|---|---|
| Start or stop recording | hold **PWR** |
| Open the menu, select, go back from a detail | press **PWR** |
| Back to the home screen | press **PWR** twice |
| Next item or next part of the text | press **+/KEY** |
| Switch the [recording type](#typy) | press **+/KEY** twice |
| Put to sleep | hold **+/KEY** |
| Wake up | press **PWR** |

- When the display is off, the first short press only turns it on. Holding **PWR** starts or stops recording even in the dark.
- While recording, the device cannot be put to sleep or switched to another type.
- With the USB cable plugged in, holding **+/KEY** only puts the device to sleep; it does not switch off completely.

## Menu { #menu }

![The device menu with Recordings, Portal, Info and Back](../assets/go/menu.en.webp){ width=320 }

| Item | What it shows |
|---|---|
| **Recordings** | The 64 newest recordings of the selected type and their transcripts |
| **Portal** | The web portal's address, user name and password, and a QR code after pressing **+/KEY** |
| **Info** | The firmware version |
| **Back** | The home screen |

In the list, **+/KEY** moves down and **PWR** opens the transcript. Page through a long text with **+/KEY**; `[end]` marks the end.

![A transcript open on the display](../assets/go/transcript.en.webp){ width=320 }

## Recording types { #typy }

Every recording has a type. Two are ready to start with:

| Type | What it is for | Audio on the server |
|---|---|---|
| `Meeting` | Meetings | Kept |
| `Todo` | Short spoken tasks and notes | Deleted after a successful transcription |

Press **+/KEY** twice to select the next type. Its name is at the top of the display, the list of recordings follows it, and the device remembers it after a restart. In InkScriptio the recording gets the name of the type as a tag, in lowercase.

Add your own types in the [portal](portal.md#typy). Sending tasks to a task manager is not included yet.

## Microphone indicator { #mikrofon }

| Message | Meaning |
|---|---|
| `GOOD SOUND` | Speech is loud enough |
| `WEAK SOUND` | Speech is quiet, move the device closer |
| `NO SOUND?` | Nothing has been heard for several seconds |
| `TOO LOUD` | The sound is distorted, move the device away |

## Display messages { #hlasky }

These are the messages in English. You can switch the language of the display in the [portal](portal.md#jazyk).

| Message | Meaning |
|---|---|
| `SENDING`, `TRANSCRIBING`, `DONE` | Uploading, waiting for the transcript, transcript saved on the device |
| `ON THE WEB` | The server already has the recording, but the device did not download the text. Open it in InkScriptio. |
| `ERROR` | Uploading, transcribing or writing failed, see [Troubleshooting](troubleshooting.md#prepis-selhal) |
| `SERVER LIMIT` | The server reports too many requests. The device tries again later on its own. |
| `API OFF` | The API is disabled on the server; an administrator has to enable it |
| `DEVICE IS BUSY` | The device cannot be put to sleep now, try again in a moment |
| `NO NETWORK` | The device is not connected to Wi-Fi, recordings wait on the card |
| `NO CARD`, `CARD UNREADABLE` | SD card missing or unreadable; the device does not record without it |
| `LOW BATTERY` | Charge the device. At a very low voltage a running recording is saved on its own. |
| `FILES IN ROOT` | The card holds recordings made by older firmware |

## Display and sleep { #uspani }

While recording, the display turns off after 15 seconds and recording continues. When idle, it turns off after a minute, and after 10 minutes the device goes to sleep. It does not go to sleep while recording, uploading or charging. You can change all the times in the [portal](portal.md#nastaveni).

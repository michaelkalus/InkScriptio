# Controls

The device has three buttons on its side. The middle one, **PWR**, records and confirms; the other two move up and down.

## Buttons

The position decides the direction: the top button always goes up, the bottom one down. When you change the display orientation in the [portal](portal.md#nastaveni) and turn the device over, the directions turn with it.

**Buttons on the left** (the default): **+/KEY** at the top, **PWR** in the middle, **BOOT** at the bottom.

![The device with the buttons on the left, from the top: +/KEY up, PWR, BOOT down](../assets/go/buttons-left.webp){ width=480 }

**Buttons on the right**: **BOOT** at the top, **PWR** in the middle, **+/KEY** at the bottom.

![The device with the buttons on the right, from the top: BOOT up, PWR, +/KEY down](../assets/go/buttons-right.webp){ width=480 }

| Button | Press | Double-press | Hold |
|---|---|---|---|
| **Top** | Up: previous item or page | Next [recording type](#typy) | Sleep |
| **PWR** (middle) | Home screen: open the menu. Menu and list: select. Transcript, Portal and Info: go back | Home screen from anywhere | Start or stop recording |
| **Bottom** | Down: next item or page | Next [recording type](#typy) | Sleep |

- A double-press switches the type in the menu and in the list too; the list then shows the recordings of the new type from the start. To move by several items, leave a short pause between the presses.
- **PWR** also wakes the device from sleep.
- When the display is off, the first short press only turns it on. Holding **PWR** starts or stops recording even in the dark.
- While recording, the device cannot be put to sleep or switched to another type.
- With the USB cable plugged in, holding the top or bottom button only puts the device to sleep; it does not switch off completely.
- Do not hold **BOOT** while plugging in the cable or restarting. The device would not start and would wait for firmware; unplug the cable and plug it in again.

## Menu { #menu }

![The device menu with Recordings, Portal, Info and Back](../assets/go/menu.en.webp){ width=320 }

| Item | What it shows |
|---|---|
| **Recordings** | The 64 newest recordings of the selected type and their transcripts |
| **Portal** | The web portal's address, user name and password, and a QR code after pressing the bottom button |
| **Info** | The firmware version |
| **Back** | The home screen |

In the list, the top and bottom buttons move up and down and **PWR** opens the transcript. They page through a long text the same way; `[end]` marks the end.

![A transcript open on the display](../assets/go/transcript.en.webp){ width=320 }

## Recording types { #typy }

Every recording has a type. Two are ready to start with:

| Type | What it is for | Audio on the server |
|---|---|---|
| `Meeting` | Meetings | Kept |
| `Todo` | Short spoken tasks and notes | Deleted after a successful transcription |

Press the top or bottom button twice to select the next type. Its name is at the top of the display, the list of recordings follows it, and the device remembers it after a restart. In InkScriptio the recording gets the name of the type as a tag, in lowercase.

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

# Troubleshooting

## The device does not switch on or the display is black { #cerny-displej }

1. Press **PWR**. A display that is off turns on, and a sleeping device wakes up.
2. Connect a charger and try again after a while.
3. Unplug the USB cable and plug it in again.
4. If that does not help, open the [installation page](https://inkscriptio.cz/en/go), connect the device and run the installation again.

## The computer does not see the device { #zarizeni-neni-v-seznamu }

The usual cause is a cable that only charges. Try another one and plug it straight into the computer, not through a hub. A sleeping device is not listed either; wake it with **PWR**. If it still does not connect, the installation page offers a manual download mode with instructions.

## The device is in the wrong language { #jazyk }

In the portal open **Nastavení** (Settings), choose the language in the **Jazyk / Language** field and confirm with **Uložit a restartovat** (Save and restart). See [Language](portal.md#jazyk) for details.

## The device does not see the SD card { #sd-karta }

The display says `NO CARD` or `CARD UNREADABLE`. Take the card out and insert it again; the device then restarts on its own. The card has to be formatted as **FAT32**. Cards over 32 GB usually come as exFAT, which the device does not support.

!!! warning "Formatting erases everything on the card"
    Copy your recordings to a computer first.

## Wi-Fi does not connect { #wifi }

- The device supports only 2.4 GHz networks.
- After a longer Wi-Fi outage the device may not reconnect on its own. Put it to sleep by holding the top or bottom button and wake it with **PWR**.
- If the card holds a `wifi.txt`, it takes priority. Check that it does not contain an old network.
- If the display shows the **InkScriptio-Go-Setup** network, set up Wi-Fi [again](start.md#wifi).

## I do not know the portal password { #heslo-portalu }

**MENU → Portal** shows it. If it says `your own`, someone set it by hand: on a computer, delete the `web_pass=` line from `device.txt` on the SD card and restart the device. The password from the display then applies.

## Transcription failed { #prepis-selhal }

The recording stays on the card. The device retries network and server outages on its own, and after repeated failures about an hour later. If the server rejects the recording, check:

- **The address and token** on the portal's Server page. After you change them, the recordings are sent again.
- **The key's permission.** It needs `upload` and must not be revoked.
- **The length of the recording.** Audio longer than about 1 h 49 min exceeds InkScriptio's default limit, see [server limit](recordings.md).

If you fixed the problem only on the server, for example by raising the limit, delete the file `system/rec_NNNN.err` with the recording's number from the card on a computer. The device then sends the recording again.

## The transcript is empty or makes no sense { #spatny-prepis }

Usually the speech is too quiet or there is noise around. Move the device closer to the speakers and watch the [microphone indicator](controls.md#mikrofon). [Play the recording in the portal](portal.md#prehravani). Also check the recording language in [`server.txt`](configuration.md#server-txt).

## A recording does not play in the portal { #prehravani }

- **Is the device asleep?** Wake it with **PWR** and load the page again.
- **Is it recording?** Wait until the recording ends and load the page again.
- **Is other audio being downloaded?** The recording's detail shows it. Wait, or choose **Stop the download**.
- **Has the page been open for a long time?** The link to the audio may have expired; load the page again.

## The display says Memory error { #chyba-pameti }

The device cannot read its saved settings. The recordings on the card are fine. Choose the clean installation on the [installation page](https://inkscriptio.cz/en/go) and then set up Wi-Fi again.

## The display says FILES IN ROOT { #soubory-v-koreni }

The card holds recordings from older firmware that did not use folders. The device neither deletes nor sends them. On a computer, back up the card first and then move them with the `sd-presun.sh` script from the firmware's source code.

## I am giving the device to someone else { #predani }

Do a **clean installation** on the [installation page](https://inkscriptio.cz/en/go), which erases the saved Wi-Fi. Remove or format the card, because it holds the recordings, the token and any custom password. In InkScriptio, [revoke the device's API key](../user/api.md).

## Nothing helped

Write to the [InkScriptio project's Issues](https://github.com/michaelkalus/InkScriptio/issues) and put "InkScriptio Go" in the title. Add the version from **MENU → Info**. Do not include passwords or tokens.

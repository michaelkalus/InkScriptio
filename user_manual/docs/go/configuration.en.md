# Files on the SD card

Everything essential can be set in the [portal](portal.md). If you would rather not use it, edit text files in the root of the SD card on a computer. Changes apply after the device restarts.

- Each line has the form `key=value`.
- Put comments on their own line starting with `#`. A comment after a value would become part of it.
- Save the files as plain UTF-8 text without a BOM.

!!! warning "The card is not encrypted"
    Anyone holding the card can read the Wi-Fi password and the token in these files.

## wifi.txt { #wifi-txt }

```ini
ssid=NetworkName
pass=NetworkPassword
```

The network in this file takes priority over the one set in the portal. After a successful connection the device remembers it and you can delete the file.

## server.txt { #server-txt }

```ini
provider=inkscriptio
url=https://transcribe.example.com
token=YourApiKey
device_id=noter-01
language=en
```

| Key | Meaning |
|---|---|
| `provider` | `inkscriptio` (default), or `openai` for another transcription server |
| `url` | Server address |
| `token` | [API key](start.md#api-klic) from InkScriptio |
| `device_id` | Device name, used at the start of recording names in InkScriptio. If you leave it out, the device uses its own, for example `go-3f9a`. Give each device a different one. |
| `language` | Language of the recordings, default `cs` (Czech). If you speak English, set `en`. The language of the display is set [elsewhere](portal.md#jazyk). |
| `tags` | Extra tags separated by commas. The tag of the [recording type](controls.md#typy) is added automatically. |
| `notify_on_completion` | `true` = InkScriptio sends an email when done (default) |
| `delete_after_transcription` | `true` = InkScriptio deletes its copy of the audio after transcribing. The default is `false`. It only sets the initial choice for `Meeting` when the list of types is first created on the card. After that, keeping the audio is set for each type in the [portal](portal.md#typy). |

## Another transcription server { #jiny-prepisovac }

You can also send recordings to your own server with an OpenAI-compatible interface (`/v1/audio/transcriptions`). [whisper.cpp](https://github.com/ggml-org/whisper.cpp) has been tried.

```ini
provider=openai
url=http://192.168.1.20:8000
allow_insecure_http=yes
model=whisper-1
language=en
```

| Key | Meaning |
|---|---|
| `url` | Without a path, `/v1/audio/transcriptions` is added. An address with a path, such as `http://192.168.1.20:8080/inference` for whisper.cpp, is used as it is. |
| `allow_insecure_http` | `yes` allows unencrypted `http://`. Recordings and the token then travel in readable form, so use it only on your own network or a VPN. |
| `token` | Optional |
| `model` | Model name on the server, default `whisper-1` |
| `transcribe_timeout_s` | How long to wait for the transcript, 30 to 3600 s, default 600 |
| `max_upload_mb` | Largest file to send in MB, `0` = no limit (default) |

Tags, the completion email and deleting audio on the server are InkScriptio features and are not used here. With a paid service, keep in mind that a repeated attempt is charged again.

## device.txt { #device-txt }

```ini
ui_language=en
orientation=left
web_portal=on
mic_gain=34.5
rec_gain_db=15
rec_max_min=120
rec_screen_s=15
idle_screen_s=60
sleep_min=10
```

| Key | Meaning |
|---|---|
| `ui_language` | Language of the display and the portal: `en` or `cs`. It takes priority over the choice in the portal. |
| `orientation` | `left` (default) or `right` |
| `web_portal` | `on` (default) or `off` |
| `web_pass` | Your own portal password. Without this line the device's password from **MENU → Portal** applies. |
| `mic_gain` | Microphone gain in dB |
| `rec_gain_db` | Recording boost in dB, `0` = off |
| `rec_max_min` | Longest recording in minutes |
| `rec_screen_s`, `idle_screen_s` | Display off while recording and when idle, in seconds |
| `sleep_min` | Sleep when idle, in minutes |

The ranges are the same as in the [portal settings](portal.md#nastaveni). A missing or invalid line means the default value.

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
| `model` | Model name on the server. Default `gpt-transcribe` for `api.openai.com`, `whisper-1` for other servers. |
| `transcribe_timeout_s` | How long to wait for the transcript, 30 to 3600 s, default 600 |
| `max_upload_mb` | Largest file to send in MB, `0` = no limit (default) |

Tags, the completion email and deleting audio on the server are InkScriptio features and are not used here. With a paid service, keep in mind that a repeated attempt is charged again.

### OpenAI { #openai }

Recordings can also go straight to OpenAI, without a server of your own. The audio then leaves your network, and OpenAI charges for transcription by the length of the audio.

1. Sign in at [platform.openai.com/api-keys](https://platform.openai.com/api-keys) and choose **Create new secret key**.
2. Copy the key right away, because it is shown only once. Create a separate key for each device.
3. Check that the account has [API credit](https://platform.openai.com/settings/organization/billing/overview). The API is billed separately from ChatGPT.
4. In the [portal](portal.md), open **Server** and choose **Another transcription service (OpenAI API)**. Enter `https://api.openai.com` as the address and the key as the token, then choose **Save and restart**.

The same settings in `server.txt`:

```ini
provider=openai
url=https://api.openai.com
token=YourOpenAIKey
model=gpt-transcribe
language=en
max_upload_mb=23
```

!!! warning "About 13 minutes at most"
    OpenAI accepts files up to 25 MB, which is about 13 minutes of a recording from the device. It rejects longer ones. With `max_upload_mb=23` the device does not send recordings longer than about 12.5 minutes at all. The recording stays on the card either way.

If you already have `model=whisper-1` in the file, change it. OpenAI [shuts that model down](https://developers.openai.com/api/docs/deprecations) on February 26, 2027.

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
click_filter=on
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
| `click_filter` | Lower button clicks in recordings: `on` (default) or `off` |

The ranges are the same as in the [portal settings](portal.md#nastaveni). A missing or invalid line means the default value.

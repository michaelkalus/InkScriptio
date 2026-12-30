# Soubory na SD kartě

Všechno podstatné nastavíte v [portálu](portal.md). Když ho nechcete používat, upravte v počítači textové soubory přímo v kořeni SD karty. Změny se projeví po restartu zařízení.

- Každý řádek má tvar `klíč=hodnota`.
- Komentáře pište na vlastní řádek začínající `#`. Komentář za hodnotou by se stal její součástí.
- Soubory ukládejte jako prostý text v UTF-8 bez BOM.

!!! warning "Karta není šifrovaná"
    Heslo k WiFi i token jsou v souborech čitelné pro každého, kdo má kartu v ruce.

## wifi.txt { #wifi-txt }

```ini
ssid=NazevSite
pass=HesloSite
```

Síť z tohoto souboru má přednost před sítí nastavenou v portálu. Po úspěšném připojení si ji zařízení zapamatuje a soubor můžete smazat.

## server.txt { #server-txt }

```ini
provider=inkscriptio
url=https://prepis.example.cz
token=VasApiKlic
device_id=noter-01
language=cs
```

| Klíč | Význam |
|---|---|
| `provider` | `inkscriptio` (výchozí), nebo `openai` pro jiný přepisovač |
| `url` | Adresa serveru |
| `token` | [API klíč](start.md#api-klic) z InkScriptia |
| `device_id` | Název zařízení, kterým začínají názvy nahrávek v InkScriptiu. Když ho nevyplníte, zařízení použije vlastní, například `go-3f9a`. Každému zařízení dejte jiný. |
| `language` | Jazyk nahrávek, výchozí `cs`. Jazyk displeje se nastavuje [jinde](portal.md#jazyk). |
| `tags` | Štítky navíc oddělené čárkou. Štítek [typu nahrávky](controls.md#typy) se přidává sám. |
| `notify_on_completion` | `true` = InkScriptio pošle po dokončení e-mail (výchozí) |
| `delete_after_transcription` | `true` = InkScriptio po přepisu smaže svou kopii zvuku. Výchozí je `false`. Platí jen jako výchozí volba typu `Meeting`, když se na kartě poprvé vytváří seznam typů. Potom se ukládání zvuku nastavuje u každého typu v [portálu](portal.md#typy). |

## Jiný přepisovač { #jiny-prepisovac }

Nahrávky můžete posílat i na vlastní server s rozhraním kompatibilním s OpenAI (`/v1/audio/transcriptions`). Vyzkoušený je [whisper.cpp](https://github.com/ggml-org/whisper.cpp).

```ini
provider=openai
url=http://192.168.1.20:8000
allow_insecure_http=yes
model=whisper-1
language=cs
```

| Klíč | Význam |
|---|---|
| `url` | Bez cesty se doplní `/v1/audio/transcriptions`. Adresa s cestou, například `http://192.168.1.20:8080/inference` pro whisper.cpp, se použije celá. |
| `allow_insecure_http` | `yes` povolí nešifrované `http://`. Nahrávky i token pak jdou sítí čitelně, proto jen ve vlastní síti nebo VPN. |
| `token` | Nepovinný |
| `model` | Název modelu na serveru, výchozí `whisper-1` |
| `transcribe_timeout_s` | Jak dlouho čekat na přepis, 30 až 3600 s, výchozí 600 |
| `max_upload_mb` | Největší odesílaný soubor v MB, `0` = bez omezení (výchozí) |

Štítky, e-mail po dokončení a mazání zvuku na serveru jsou funkce InkScriptia a tady se nepoužijí. U placené služby počítejte s tím, že opakovaný pokus se účtuje znovu.

## device.txt { #device-txt }

```ini
ui_language=cs
orientation=left
web_portal=on
mic_gain=34.5
rec_gain_db=15
rec_max_min=120
rec_screen_s=15
idle_screen_s=60
sleep_min=10
```

| Klíč | Význam |
|---|---|
| `ui_language` | Jazyk displeje a portálu: `cs`, nebo `en`. Má přednost před volbou v portálu. |
| `orientation` | `left` (výchozí), nebo `right` |
| `web_portal` | `on` (výchozí), nebo `off` |
| `web_pass` | Vlastní heslo portálu. Bez tohoto řádku platí heslo zařízení z **MENU → Portál**. |
| `mic_gain` | Zisk mikrofonu v dB |
| `rec_gain_db` | Zesílení nahrávky v dB, `0` = vypnuto |
| `rec_max_min` | Nejdelší nahrávka v minutách |
| `rec_screen_s`, `idle_screen_s` | Zhasnutí displeje při nahrávání a při nečinnosti v sekundách |
| `sleep_min` | Uspání při nečinnosti v minutách |

Rozsahy jsou stejné jako v [nastavení portálu](portal.md#nastaveni). Chybějící nebo neplatný řádek znamená výchozí hodnotu.

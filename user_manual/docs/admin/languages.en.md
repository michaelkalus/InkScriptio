# Transcription languages

Users choose the language of a recording when they start a transcription. An
administrator decides which languages are offered:
**Site Settings → Transcription Languages**. Czech and English are enabled by
default; with nothing checked, every language below is offered.

The form preselects the user's interface language when it is one of the
enabled languages.

## Not every model supports every language

The list of languages is the one of the Whisper models, the widest among the
local models. The other models support a subset. When a user picks a
combination that does not work (for example Japanese with Parakeet), the
application refuses it with a message instead of producing a bad transcript.

| Model | Languages | Language handling | Reference |
|---|---|---|---|
| faster-whisper (`tiny` … `large-v3`, `turbo`) | 100 | Uses the selected language | [Whisper language list](https://github.com/openai/whisper/blob/main/whisper/tokenizer.py), [model card](https://huggingface.co/Systran/faster-whisper-large-v3) |
| WhisperX (`whisperx-large-v3`) | 100; word-level timestamps for 40 | Uses the selected language. Languages without an alignment model get segment-level timestamps | [WhisperX](https://github.com/m-bain/whisperX) |
| NVIDIA Parakeet TDT 0.6B v3 | 25 European | Detects the language itself; the selection is only checked against the supported list | [model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) |
| Parakeet Ultra 0.6B (Moondream) | 25 European | Same as Parakeet TDT 0.6B v3 | [model card](https://huggingface.co/moondream/parakeet-ultra) |
| Phonon 2.5 (Fermion Research), macOS only | 25 European | Same as Parakeet TDT 0.6B v3 | [model card](https://huggingface.co/FermionResearch/Phonon-2.5) |
| NVIDIA Canary 1B v2 | 25 European | Uses the selected language | [model card](https://huggingface.co/nvidia/canary-1b-v2) |
| Qwen3-ASR 1.7B | 30 (plus Chinese dialects) | Uses the selected language | [model card](https://huggingface.co/Qwen/Qwen3-ASR-1.7B), [repository](https://github.com/QwenLM/Qwen3-ASR) |
| Google Cloud STT (Chirp 3) | 76 mapped to a locale | The language is sent as the locale in the table below | [supported languages](https://docs.cloud.google.com/speech-to-text/v2/docs/speech-to-text-supported-languages) |
| OpenAI Whisper API | See provider | The language code is passed to the provider | [speech to text guide](https://developers.openai.com/api/docs/guides/speech-to-text) |
| ElevenLabs Scribe v2 | See provider (90+) | The language code is passed to the provider | [speech to text](https://elevenlabs.io/docs/overview/capabilities/speech-to-text) |
| Deepgram Nova-3 | See provider | The language code is passed to the provider | [models and languages](https://developers.deepgram.com/docs/models-languages-overview) |

For the three cloud providers in the last rows InkScriptio does not keep its
own list: the request fails with the provider's error if the language is not
supported there. Provider lists change; check the linked pages.

Accuracy differs a lot between languages even within one model. "Supported"
means the model accepts the language, not that the result is good enough for
your recordings. Try a representative recording before you rely on it.

## Things to know

- **WhisperX alignment models** are downloaded from Hugging Face the first
  time a language is used (several hundred MB to about 1.2 GB per language)
  and cached under `DATA_DIR/models/pyannote`. The server needs internet
  access for that first use. If the download fails, the transcript is still
  produced, with segment-level timestamps.
- **Speaker diarization** (pyannote) does not depend on the language.
- **Live transcription** uses the Whisper models locally, so every language is
  available there; quality on short live segments varies by language.
- **Summaries** are written in the language of the transcript; the result
  depends on how well your Ollama model writes that language.
- **Interface languages** (Czech, English) are a separate setting and are not
  affected. See `TRANSLATING.md` in the repository.

## Language table

Generated from `core/languages.py`, which is the source of truth.

| Language | Code | Whisper, WhisperX | WhisperX word timestamps | Parakeet, Canary | Qwen3-ASR | Google Chirp 3 |
|---|---|---|---|---|---|---|
| Afrikaans | `af` | yes | - | - | - | `af-ZA` |
| Albanian | `sq` | yes | - | - | - | `sq-AL` |
| Amharic | `am` | yes | - | - | - | `am-ET` |
| Arabic | `ar` | yes | yes | - | yes | `ar-EG` |
| Armenian | `hy` | yes | - | - | - | `hy-AM` |
| Assamese | `as` | yes | - | - | - | `as-IN` |
| Azerbaijani | `az` | yes | - | - | - | `az-AZ` |
| Bashkir | `ba` | yes | - | - | - | - |
| Basque | `eu` | yes | yes | - | - | `eu-ES` |
| Belarusian | `be` | yes | - | - | - | - |
| Bengali | `bn` | yes | - | - | - | `bn-BD` |
| Bosnian | `bs` | yes | - | - | - | - |
| Breton | `br` | yes | - | - | - | - |
| Bulgarian | `bg` | yes | - | yes | - | `bg-BG` |
| Burmese | `my` | yes | - | - | - | `my-MM` |
| Cantonese | `yue` | yes | - | - | yes | `yue-Hant-HK` |
| Catalan | `ca` | yes | yes | - | - | `ca-ES` |
| Chinese | `zh` | yes | yes | - | yes | `cmn-Hans-CN` |
| Croatian | `hr` | yes | yes | yes | - | `hr-HR` |
| Czech | `cs` | yes | yes | yes | yes | `cs-CZ` |
| Danish | `da` | yes | yes | yes | yes | `da-DK` |
| Dutch | `nl` | yes | yes | yes | yes | `nl-NL` |
| English | `en` | yes | yes | yes | yes | `en-US` |
| Estonian | `et` | yes | - | yes | - | `et-EE` |
| Faroese | `fo` | yes | - | - | - | - |
| Filipino (Tagalog) | `tl` | yes | yes | - | yes | `fil-PH` |
| Finnish | `fi` | yes | yes | yes | yes | `fi-FI` |
| French | `fr` | yes | yes | yes | yes | `fr-FR` |
| Galician | `gl` | yes | yes | - | - | `gl-ES` |
| Georgian | `ka` | yes | yes | - | - | `ka-GE` |
| German | `de` | yes | yes | yes | yes | `de-DE` |
| Greek | `el` | yes | yes | yes | yes | `el-GR` |
| Gujarati | `gu` | yes | - | - | - | `gu-IN` |
| Haitian Creole | `ht` | yes | - | - | - | - |
| Hausa | `ha` | yes | - | - | - | `ha-NG` |
| Hawaiian | `haw` | yes | - | - | - | - |
| Hebrew | `he` | yes | yes | - | - | `iw-IL` |
| Hindi | `hi` | yes | yes | - | yes | `hi-IN` |
| Hungarian | `hu` | yes | yes | yes | yes | `hu-HU` |
| Icelandic | `is` | yes | - | - | - | `is-IS` |
| Indonesian | `id` | yes | - | - | yes | `id-ID` |
| Italian | `it` | yes | yes | yes | yes | `it-IT` |
| Japanese | `ja` | yes | yes | - | yes | `ja-JP` |
| Javanese | `jw` | yes | - | - | - | `jv-ID` |
| Kannada | `kn` | yes | - | - | - | `kn-IN` |
| Kazakh | `kk` | yes | - | - | - | `kk-KZ` |
| Khmer | `km` | yes | - | - | - | `km-KH` |
| Korean | `ko` | yes | yes | - | yes | `ko-KR` |
| Lao | `lo` | yes | - | - | - | `lo-LA` |
| Latin | `la` | yes | - | - | - | - |
| Latvian | `lv` | yes | yes | yes | - | `lv-LV` |
| Lingala | `ln` | yes | - | - | - | - |
| Lithuanian | `lt` | yes | - | yes | - | `lt-LT` |
| Luxembourgish | `lb` | yes | - | - | - | `lb-LU` |
| Macedonian | `mk` | yes | - | - | yes | `mk-MK` |
| Malagasy | `mg` | yes | - | - | - | - |
| Malay | `ms` | yes | - | - | yes | `ms-MY` |
| Malayalam | `ml` | yes | yes | - | - | `ml-IN` |
| Maltese | `mt` | yes | - | yes | - | `mt-MT` |
| Maori | `mi` | yes | - | - | - | `mi-NZ` |
| Marathi | `mr` | yes | - | - | - | `mr-IN` |
| Mongolian | `mn` | yes | - | - | - | `mn-MN` |
| Nepali | `ne` | yes | - | - | - | `ne-NP` |
| Norwegian | `no` | yes | yes | - | - | `no-NO` |
| Norwegian Nynorsk | `nn` | yes | yes | - | - | - |
| Occitan | `oc` | yes | - | - | - | - |
| Pashto | `ps` | yes | - | - | - | - |
| Persian | `fa` | yes | yes | - | yes | `fa-IR` |
| Polish | `pl` | yes | yes | yes | yes | `pl-PL` |
| Portuguese | `pt` | yes | yes | yes | yes | `pt-PT` |
| Punjabi | `pa` | yes | - | - | - | `pa-Guru-IN` |
| Romanian | `ro` | yes | yes | yes | yes | `ro-RO` |
| Russian | `ru` | yes | yes | yes | yes | `ru-RU` |
| Sanskrit | `sa` | yes | - | - | - | - |
| Serbian | `sr` | yes | - | - | - | `sr-RS` |
| Shona | `sn` | yes | - | - | - | - |
| Sindhi | `sd` | yes | - | - | - | - |
| Sinhala | `si` | yes | - | - | - | - |
| Slovak | `sk` | yes | yes | yes | - | `sk-SK` |
| Slovenian | `sl` | yes | yes | yes | - | `sl-SI` |
| Somali | `so` | yes | - | - | - | - |
| Spanish | `es` | yes | yes | yes | yes | `es-ES` |
| Sundanese | `su` | yes | - | - | - | - |
| Swahili | `sw` | yes | - | - | - | `sw-KE` |
| Swedish | `sv` | yes | yes | yes | yes | `sv-SE` |
| Tajik | `tg` | yes | - | - | - | - |
| Tamil | `ta` | yes | - | - | - | `ta-IN` |
| Tatar | `tt` | yes | - | - | - | - |
| Telugu | `te` | yes | yes | - | - | `te-IN` |
| Thai | `th` | yes | - | - | yes | `th-TH` |
| Tibetan | `bo` | yes | - | - | - | - |
| Turkish | `tr` | yes | yes | - | yes | `tr-TR` |
| Turkmen | `tk` | yes | - | - | - | - |
| Ukrainian | `uk` | yes | yes | yes | - | `uk-UA` |
| Urdu | `ur` | yes | yes | - | - | `ur-PK` |
| Uzbek | `uz` | yes | - | - | - | `uz-UZ` |
| Vietnamese | `vi` | yes | yes | - | yes | `vi-VN` |
| Welsh | `cy` | yes | - | - | - | `cy-GB` |
| Yiddish | `yi` | yes | - | - | - | - |
| Yoruba | `yo` | yes | - | - | - | `yo-NG` |

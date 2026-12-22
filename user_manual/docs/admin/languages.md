# Jazyky přepisu

Jazyk nahrávky volí uživatel, když spouští přepis. Které jazyky se nabízejí,
určuje správce v **Site Settings → Transcription Languages**. Ve výchozím stavu
je povolená čeština a angličtina; když není zaškrtnuto nic, nabízejí se všechny
jazyky z tabulky níže.

Formulář předvybere jazyk rozhraní uživatele, pokud patří mezi povolené jazyky.

## Ne každý model umí každý jazyk

Seznam jazyků odpovídá modelům Whisper, které jich z lokálních modelů umějí
nejvíc. Ostatní modely podporují jen část. Když uživatel zvolí kombinaci, která
nefunguje (například japonštinu s modelem Parakeet), aplikace ji odmítne se
zprávou, místo aby vytvořila špatný přepis.

| Model | Jazyky | Práce s jazykem | Zdroj |
|---|---|---|---|
| faster-whisper (`tiny` … `large-v3`, `turbo`) | 100 | Použije zvolený jazyk | [seznam jazyků Whisper](https://github.com/openai/whisper/blob/main/whisper/tokenizer.py), [karta modelu](https://huggingface.co/Systran/faster-whisper-large-v3) |
| WhisperX (`whisperx-large-v3`) | 100; časové značky po slovech pro 40 | Použije zvolený jazyk. Jazyky bez zarovnávacího modelu dostanou časové značky po segmentech | [WhisperX](https://github.com/m-bain/whisperX) |
| NVIDIA Parakeet TDT 0.6B v3 | 25 evropských | Jazyk rozpozná sám; volba se jen ověří proti seznamu podporovaných | [karta modelu](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) |
| Parakeet Ultra 0.6B (Moondream) | 25 evropských | Jako Parakeet TDT 0.6B v3 | [karta modelu](https://huggingface.co/moondream/parakeet-ultra) |
| Phonon 2.5 (Fermion Research), jen macOS | 25 evropských | Jako Parakeet TDT 0.6B v3 | [karta modelu](https://huggingface.co/FermionResearch/Phonon-2.5) |
| NVIDIA Canary 1B v2 | 25 evropských | Použije zvolený jazyk | [karta modelu](https://huggingface.co/nvidia/canary-1b-v2) |
| Qwen3-ASR 1.7B | 30 (a čínské dialekty) | Použije zvolený jazyk | [karta modelu](https://huggingface.co/Qwen/Qwen3-ASR-1.7B), [repozitář](https://github.com/QwenLM/Qwen3-ASR) |
| Google Cloud STT (Chirp 3) | 76 s přiřazeným locale | Jazyk se odešle jako locale z tabulky níže | [podporované jazyky](https://docs.cloud.google.com/speech-to-text/v2/docs/speech-to-text-supported-languages) |
| OpenAI Whisper API | Podle poskytovatele | Kód jazyka se předá poskytovateli | [průvodce převodem řeči na text](https://developers.openai.com/api/docs/guides/speech-to-text) |
| ElevenLabs Scribe v2 | Podle poskytovatele (90+) | Kód jazyka se předá poskytovateli | [převod řeči na text](https://elevenlabs.io/docs/overview/capabilities/speech-to-text) |
| Deepgram Nova-3 | Podle poskytovatele | Kód jazyka se předá poskytovateli | [modely a jazyky](https://developers.deepgram.com/docs/models-languages-overview) |

Pro tři cloudové poskytovatele v posledních řádcích si InkScriptio vlastní
seznam nevede: když poskytovatel jazyk nepodporuje, požadavek skončí jeho
chybou. Seznamy poskytovatelů se mění; ověřte si je na odkazovaných stránkách.

Přesnost se mezi jazyky výrazně liší i u jednoho modelu. „Podporovaný“ znamená,
že model jazyk přijme, ne že výsledek bude pro vaše nahrávky dost dobrý. Než se
na něj spolehnete, vyzkoušejte typickou nahrávku.

## Co je dobré vědět

- **Zarovnávací modely WhisperX** se stahují z Hugging Face při prvním použití
  jazyka (několik set MB až asi 1,2 GB na jazyk) a ukládají se do
  `DATA_DIR/models/pyannote`. Server k tomu prvnímu použití potřebuje přístup
  k internetu. Když stažení selže, přepis se přesto vytvoří, jen s časovými
  značkami po segmentech.
- **Diarizace mluvčích** (pyannote) na jazyce nezávisí.
- **Živý přepis** používá lokálně modely Whisper, takže jsou v něm dostupné
  všechny jazyky; kvalita na krátkých živých segmentech se podle jazyka liší.
- **Shrnutí** se píší v jazyce přepisu; výsledek závisí na tom, jak dobře váš
  model v Ollamě daný jazyk ovládá.
- **Jazyky rozhraní** (čeština, angličtina) jsou samostatné nastavení a tohle
  je neovlivňuje. Viz `TRANSLATING.md` v repozitáři.

## Tabulka jazyků

Vygenerováno z `core/languages.py`, který je zdrojem pravdy.

| Jazyk | Kód | Whisper, WhisperX | WhisperX, značky po slovech | Parakeet, Canary | Qwen3-ASR | Google Chirp 3 |
|---|---|---|---|---|---|---|
| Afrikánština | `af` | ano | - | - | - | `af-ZA` |
| Albánština | `sq` | ano | - | - | - | `sq-AL` |
| Amharština | `am` | ano | - | - | - | `am-ET` |
| Angličtina | `en` | ano | ano | ano | ano | `en-US` |
| Arabština | `ar` | ano | ano | - | ano | `ar-EG` |
| Arménština | `hy` | ano | - | - | - | `hy-AM` |
| Ásámština | `as` | ano | - | - | - | `as-IN` |
| Ázerbájdžánština | `az` | ano | - | - | - | `az-AZ` |
| Barmština | `my` | ano | - | - | - | `my-MM` |
| Baskičtina | `eu` | ano | ano | - | - | `eu-ES` |
| Baškirština | `ba` | ano | - | - | - | - |
| Bengálština | `bn` | ano | - | - | - | `bn-BD` |
| Běloruština | `be` | ano | - | - | - | - |
| Bosenština | `bs` | ano | - | - | - | - |
| Bretonština | `br` | ano | - | - | - | - |
| Bulharština | `bg` | ano | - | ano | - | `bg-BG` |
| Chorvatština | `hr` | ano | ano | ano | - | `hr-HR` |
| Čeština | `cs` | ano | ano | ano | ano | `cs-CZ` |
| Čínština | `zh` | ano | ano | - | ano | `cmn-Hans-CN` |
| Dánština | `da` | ano | ano | ano | ano | `da-DK` |
| Estonština | `et` | ano | - | ano | - | `et-EE` |
| Faerština | `fo` | ano | - | - | - | - |
| Filipínština (tagalog) | `tl` | ano | ano | - | ano | `fil-PH` |
| Finština | `fi` | ano | ano | ano | ano | `fi-FI` |
| Francouzština | `fr` | ano | ano | ano | ano | `fr-FR` |
| Galicijština | `gl` | ano | ano | - | - | `gl-ES` |
| Gruzínština | `ka` | ano | ano | - | - | `ka-GE` |
| Gudžarátština | `gu` | ano | - | - | - | `gu-IN` |
| Haitská kreolština | `ht` | ano | - | - | - | - |
| Hauština | `ha` | ano | - | - | - | `ha-NG` |
| Havajština | `haw` | ano | - | - | - | - |
| Hebrejština | `he` | ano | ano | - | - | `iw-IL` |
| Hindština | `hi` | ano | ano | - | ano | `hi-IN` |
| Indonéština | `id` | ano | - | - | ano | `id-ID` |
| Islandština | `is` | ano | - | - | - | `is-IS` |
| Italština | `it` | ano | ano | ano | ano | `it-IT` |
| Japonština | `ja` | ano | ano | - | ano | `ja-JP` |
| Javánština | `jw` | ano | - | - | - | `jv-ID` |
| Jidiš | `yi` | ano | - | - | - | - |
| Jorubština | `yo` | ano | - | - | - | `yo-NG` |
| Kannadština | `kn` | ano | - | - | - | `kn-IN` |
| Kantonština | `yue` | ano | - | - | ano | `yue-Hant-HK` |
| Katalánština | `ca` | ano | ano | - | - | `ca-ES` |
| Kazaština | `kk` | ano | - | - | - | `kk-KZ` |
| Khmerština | `km` | ano | - | - | - | `km-KH` |
| Korejština | `ko` | ano | ano | - | ano | `ko-KR` |
| Laoština | `lo` | ano | - | - | - | `lo-LA` |
| Latina | `la` | ano | - | - | - | - |
| Lingalština | `ln` | ano | - | - | - | - |
| Litevština | `lt` | ano | - | ano | - | `lt-LT` |
| Lotyština | `lv` | ano | ano | ano | - | `lv-LV` |
| Lucemburština | `lb` | ano | - | - | - | `lb-LU` |
| Maďarština | `hu` | ano | ano | ano | ano | `hu-HU` |
| Makedonština | `mk` | ano | - | - | ano | `mk-MK` |
| Malajálamština | `ml` | ano | ano | - | - | `ml-IN` |
| Malajština | `ms` | ano | - | - | ano | `ms-MY` |
| Malgaština | `mg` | ano | - | - | - | - |
| Maltština | `mt` | ano | - | ano | - | `mt-MT` |
| Maorština | `mi` | ano | - | - | - | `mi-NZ` |
| Maráthština | `mr` | ano | - | - | - | `mr-IN` |
| Mongolština | `mn` | ano | - | - | - | `mn-MN` |
| Nepálština | `ne` | ano | - | - | - | `ne-NP` |
| Němčina | `de` | ano | ano | ano | ano | `de-DE` |
| Nizozemština | `nl` | ano | ano | ano | ano | `nl-NL` |
| Norština | `no` | ano | ano | - | - | `no-NO` |
| Norština (nynorsk) | `nn` | ano | ano | - | - | - |
| Okcitánština | `oc` | ano | - | - | - | - |
| Paňdžábština | `pa` | ano | - | - | - | `pa-Guru-IN` |
| Paštština | `ps` | ano | - | - | - | - |
| Perština | `fa` | ano | ano | - | ano | `fa-IR` |
| Polština | `pl` | ano | ano | ano | ano | `pl-PL` |
| Portugalština | `pt` | ano | ano | ano | ano | `pt-PT` |
| Rumunština | `ro` | ano | ano | ano | ano | `ro-RO` |
| Ruština | `ru` | ano | ano | ano | ano | `ru-RU` |
| Řečtina | `el` | ano | ano | ano | ano | `el-GR` |
| Sanskrt | `sa` | ano | - | - | - | - |
| Sindhština | `sd` | ano | - | - | - | - |
| Sinhálština | `si` | ano | - | - | - | - |
| Slovenština | `sk` | ano | ano | ano | - | `sk-SK` |
| Slovinština | `sl` | ano | ano | ano | - | `sl-SI` |
| Somálština | `so` | ano | - | - | - | - |
| Srbština | `sr` | ano | - | - | - | `sr-RS` |
| Sundština | `su` | ano | - | - | - | - |
| Svahilština | `sw` | ano | - | - | - | `sw-KE` |
| Šonština | `sn` | ano | - | - | - | - |
| Španělština | `es` | ano | ano | ano | ano | `es-ES` |
| Švédština | `sv` | ano | ano | ano | ano | `sv-SE` |
| Tamilština | `ta` | ano | - | - | - | `ta-IN` |
| Tatarština | `tt` | ano | - | - | - | - |
| Tádžičtina | `tg` | ano | - | - | - | - |
| Telugština | `te` | ano | ano | - | - | `te-IN` |
| Thajština | `th` | ano | - | - | ano | `th-TH` |
| Tibetština | `bo` | ano | - | - | - | - |
| Turečtina | `tr` | ano | ano | - | ano | `tr-TR` |
| Turkmenština | `tk` | ano | - | - | - | - |
| Ukrajinština | `uk` | ano | ano | ano | - | `uk-UA` |
| Urdština | `ur` | ano | ano | - | - | `ur-PK` |
| Uzbečtina | `uz` | ano | - | - | - | `uz-UZ` |
| Velština | `cy` | ano | - | - | - | `cy-GB` |
| Vietnamština | `vi` | ano | ano | - | ano | `vi-VN` |

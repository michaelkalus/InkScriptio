# Dataset card: synthetic Czech meeting (meeting_v2)

## Summary

This is a **synthetic** recording of a 58-minute Czech business meeting, made to test speech recognition models. It is for evaluation only. All voices are machine generated, and every person, company and number in it is invented.

- Content: the steering committee of a fictional company, "Skladnik s.r.o.", reviews a warehouse system project. The topics are project status, budget and invoices, warehouse operations, integration with the German parent company, training, workplace safety, GDPR, risks and action items.
- Length: 3,465.5 s, 16 kHz mono.
- Speakers: 6 (S1-S6).
- Clips: 442 lines plus 90 short listener reactions ("jo", "presne", "hm, ano"), 532 clips in total.
- Reference: 7,470 words after normalisation.
- Overlapped speech: 144 s (4.2 %).
- Variants: one clean mix and 5 degraded versions on the same timeline, so one reference serves all of them.

## Voices

Each TTS source voices two speakers, so the error can be reported per source.

| Speaker | Role and style | Source | Voice |
|---|---|---|---|
| S1 | Chair; calm, standard Czech | Google Cloud TTS, Chirp 3 HD | `cs-CZ-Chirp3-HD-Aoede` |
| S2 | IT supplier; fast, English loan words | ElevenLabs `eleven_v4` | Library voice "Karel - Czech Broadcast Reporter" (`wNYzYiprejHCPi4voSeA`) |
| S3 | Finance; numbers, amounts, dates | Google Cloud TTS, Chirp 3 HD | `cs-CZ-Chirp3-HD-Leda` |
| S4 | Warehouse lead; colloquial Czech, interrupts | ElevenLabs `eleven_v4` | Library voice "HoMar - Friendly" (`1wQPdhjeIgkiT1YTFpF4`) |
| S5 | Parent company; Czech with a German accent, slower | ZONOS3-Mini (Zyphra, Apache-2.0), run through MLX | Built-in voice `wolfgang` |
| S6 | HR and legal; quiet, formal | ZONOS3-Mini | `voices/S6_blend.npy`, a mix of three embeddings (not a clone of a real person) |

The voices were generated in December 2026. Each line has a fixed seed, `crc32(line id)`, so a rerun with the same service version produces the same output. Hosted services can change their models, so a rerun may still differ slightly. `manifest.tsv` holds the SHA-256 of every clip used.

Quality check by round trip: each clip was transcribed again with Whisper large-v3-turbo, with Czech forced (`scripts/roundtrip_whisper.py`). The word error per source was:

| Source | WER |
|---|---|
| ElevenLabs `eleven_v4` (used) | 8.8 % |
| ElevenLabs `eleven_multilingual_v2` | 9.1 % |
| ElevenLabs `eleven_v3` | 13.6 % (rejected: short lines turned into nonsense that changed with the seed) |
| Google Chirp 3 HD | 12.4 % |
| ZONOS3-Mini | 11.3 % |

Most of the remaining error is numbers, which Whisper writes as digits. Clips that failed the check were generated again with a different seed. The `RETAKE` tables in the scripts list them.

## How the reference was made

1. `script.tsv` is the text sent to the TTS voices.
2. Every clip was listened to by a person, who compared it with the text. Where the voice said something else, the reference was changed to match what was heard: 5 lines in total. One mispronunciation was kept as in the script (5b-004). `reference.tsv` records the status and a note for each line.
3. `scripts/assemble.py` places the clips on a timeline and writes the outputs in `reference/`. The placement uses seed 42, a per-speaker level from -4 to +2 dB, turn overlaps, and reactions placed inside other speakers' lines. The outputs are:
   - `segments.json`: every clip with start, end, text, speaker, source and the voiced intervals.
   - `ref.txt`: the reference text in time order.
   - `rttm`: who speaks when, taken from the voiced intervals.
   - `uem`: the scored region.
4. `scripts/degrade.py` renders the variants with seed 2026:

| Variant | What it simulates |
|---|---|
| `room` | Room 7 x 5 x 3 m, RT60 0.5 s, one table microphone, a fixed seat per speaker (image method, pyroomacoustics) |
| `room_snr15`, `room_snr5` | `room` plus office noise at 15 dB and 5 dB SNR |
| `phone` | Narrow band, G.711 |
| `teams` | Opus at a low bitrate with Gilbert-Elliott packet loss (1.9 % of frames lost) and noise at 20 dB |

`reference/meeting_v2.variants.json` holds the exact parameters, the measured SNR and the alignment lag.

## Audio files and checksums

The audio is not stored in git (about 650 MB as WAV). Download it from Hugging Face: [huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench](https://huggingface.co/datasets/InkScriptio/czech-meeting-asr-bench). You can also rebuild it from the clips, as described below. Check every file against its SHA-256:

| File | SHA-256 |
|---|---|
| `meeting_v2.wav` (clean) | `7d3b4cbebb8e5f494d9675a8e0a206f8bd96cb1e303ed1673f443abe4a39f47a` |
| `meeting_v2.room.wav` | `b8423bc85ca7662567f5438b3ac25d7d72fdcdeb260b1a0f45aad1ae08437282` |
| `meeting_v2.room_snr15.wav` | `7f9bda5b0aace035af47cd0ca8b4d3b917bcf8cc1e34f53e14dff1303831f2ff` |
| `meeting_v2.room_snr5.wav` | `645131b802f353655ed5cc4b91076bbcfe7d1e719bd8bfaca2ef1c3f9bfecfa0` |
| `meeting_v2.phone.wav` | `3cca022555f09fa11d12f84c95eb6c82086709ce52f51ff507288a8b592571d6` |
| `meeting_v2.teams.wav` | `f5652470f6083ab6b6d1fe5dabcf5a69a2ad71e55d663d6b8ca1a488bb4476a3` |

## Rebuild the audio from the clips

```sh
python3 -I scripts/assemble.py script.tsv out/meeting_v2.wav --bc backchannels.tsv --ref reference.tsv \
    out/google out/elevenlabs out/zonos
python3 -I scripts/degrade.py out/meeting_v2.segments.json out/variants
python3 -I scripts/manifest.py verify manifest.tsv script.tsv backchannels.tsv -- out/google out/elevenlabs out/zonos
```

To generate the clips again you need your own TTS accounts:

- `scripts/google_tts.py`: Google Cloud.
- `scripts/elevenlabs_tts.py`: ElevenLabs. The API key goes in `ELEVENLABS_API_KEY`.
- `scripts/zonos_tts.py`: Apple silicon with MLX.

ZONOS reactions need one more step: `scripts/cut_first_burst.py` keeps the first burst of speech, because the model tends to add noise after a pause.

## Known limits

- Synthetic voices are cleaner and more regular than real people. The absolute error is lower than on a real meeting; the ranking of models is what this set is for.
- Short reactions are almost never transcribed by any model, so their WER is above 90 %. The `lines` column of the scorer leaves them out.
- One of the TTS providers also sells speech recognition. To check whether that biases its own model, compare results per source with the `eleven` / `google` / `zonos` columns.

## Licence and use

**Our part.** We wrote the script, the reference, the timeline files and the manifest. They are licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Attribution: "InkScriptio synthetic Czech meeting benchmark (meeting_v2)", with a link to this repository.

**Additional permission.** We grant the following in addition to CC BY-NC 4.0: anyone, including companies, may use the dataset to evaluate any speech recognition or diarization model, commercial models included, and may publish the results with attribution.

**The audio was made by third parties.** Each clip was generated with one of the providers below, and that provider's terms apply on top of our licence. `manifest.tsv` (column `source`) and `reference/meeting_v2.segments.json` (field `file`) show which provider made each clip.

| Source | Speakers | Terms (as of December 2026) |
|---|---|---|
| ElevenLabs `eleven_v4` | S2, S4 | [ElevenLabs Terms of Service](https://elevenlabs.io/terms-of-use): output must not be used to research or develop products or models that compete with ElevenLabs. |
| Google Cloud Text-to-Speech, Chirp 3 HD | S1, S3 | [Google Cloud terms](https://cloud.google.com/terms/service-terms): generated audio must not be used to train or improve a competing speech synthesis system. |
| ZONOS3-Mini (Zyphra) | S5, S6 | Model under Apache-2.0. No restriction on output. |

| Use | Allowed? |
|---|---|
| Measure any model, commercial models included, in a company too | Yes |
| Publish results (papers, comparisons, product pages) | Yes, with attribution |
| Share the dataset, changed or not (new variants, a corrected reference) | Yes, non-commercially, with attribution, under CC BY-NC 4.0 |
| Train or fine-tune any model on it, or select checkpoints or settings with it | **No**: the ElevenLabs terms and the purpose of the set rule it out |
| Use it to build or improve a speech synthesis or voice cloning system | **No** (provider terms) |
| Sell the dataset or include it in a paid product | **No** (NC) |
| Present the voices as real people | **No** |

The audio is labelled as synthetic in this card and in the dataset metadata. Keep that label when you share it.

This summary is not legal advice. The licence text and the providers' current terms decide.

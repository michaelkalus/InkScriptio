# Live recording <span style="font-size: 0.6em; vertical-align: middle; background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; border-radius: 4px; padding: 2px 8px; font-weight: 600;">Beta</span>

!!! warning "Feature in development"
    Live recording is currently in beta and may not always behave as expected. The feature is being actively tested and improved. If you run into a problem, contact your system administrator.

!!! warning "Consent to recording"
    Before recording a meeting, always inform all participants and obtain their consent. In the Czech Republic, recording without the participants' knowledge is against the law (§ 86 of the Civil Code).

InkScriptio can record audio straight from your microphone in the browser. There are two modes:

- **Record Only** — the application captures and saves the recording; you start the transcription manually afterwards.
- **Live Transcription** — the text appears continuously in real time while you record.

![Live recording](../assets/screenshots/record.png)

## How to start recording

1. Click **Record** (microphone icon) in the top bar (on a phone in the ☰ menu).
2. Allow the browser to access your microphone.
3. Choose the **mode**: Record Only or Live Transcription.
4. If you choose Live Transcription, select the language and model (we recommend **Whisper Large v3** — it runs locally and is the most accurate).
5. To also capture the voices of other participants in an online meeting, or the sound of a video being played, tick **Capture meeting / system audio** (see [Capturing meeting audio](#capturing-meeting-audio) below).
6. Click the red **Start Recording** button.

!!! info "Models available for live transcription"
    Live transcription is supported only by Whisper Large v3, Whisper Large v3 Turbo and the cloud model Deepgram Nova-3. WhisperX uses the same model as Large v3 live, so the menu has a single entry, **Whisper Large v3**. Qwen3-ASR and Parakeet do not support live transcription.

## Capturing meeting audio

By default the browser records **only your microphone**. The voices of other participants in an online meeting and the sound of a video being played do not make it into the recording (or the live transcription) on their own — played-back sound goes to the speakers, which the browser cannot access for security reasons.

To capture the meeting audio as well, tick the **Capture meeting / system audio** option before you start. After you click Start Recording, the browser shows a second dialog for screen sharing — the selected audio is then mixed with your microphone into a single recording automatically.

!!! warning "This is a fundamental browser limitation"
    What can be captured is decided by the operating system and the browser, not by the application. It is not a bug in InkScriptio — every web application has the same limitation.

### What works on which platform

| Scenario | Windows (Chrome/Edge) | macOS (Chrome/Edge) | Safari |
|---|---|---|---|
| Meeting running in a **browser tab** (Teams/Meet on the web) | ✅ yes | ✅ yes | ❌ no |
| **Native** Teams / Zoom **application** | ✅ yes (share system audio) | ❌ **not possible** | ❌ no |
| Audio of the whole screen | ✅ yes | ❌ no | ❌ no |

**Steps by system:**

- **Windows** — in the sharing dialog pick a window or your whole screen and enable **"Share system audio"**.
- **macOS** — in the dialog pick the specific **browser tab** with the meeting and enable **"Share tab audio"**. macOS does not let applications listen to the audio of other programs, so neither a native Teams/Zoom application nor the whole screen can be captured here.
- **Safari** — does not support capturing system audio. Use Chrome or Edge.

!!! tip "Native Teams/Zoom on macOS"
    If you hold the meeting in a native application on a Mac, run it in the **web version in a browser tab** instead. A full solution for native applications (a standalone desktop application) is planned.

!!! info "Cancelling, or a source without audio"
    If you close the sharing dialog or pick a source without an audio track, the recording is not interrupted — it continues with the microphone only and a notice is shown.

## Working while recording

- **Following the text**: As you speak, the text gradually appears on screen.
- **Flags**: When you hear something important, click the flag icon. This marks the sentence spoken at that moment so you can find it quickly later. When the final transcription is made again from the complete recording (for example after a lost connection), the flags are not carried over yet.
- **Pause**: You can pause the recording temporarily and then resume it.
- **Lost connection**: Recording continues in the browser and the live text starts again once the connection is back. The text from the time of the outage is missing on screen, so the final transcription is made from the complete recording and takes a little longer.

!!! note "When the organization no longer allows live transcription"
    While you record, the application keeps checking that the organization's settings still allow the chosen method (for example when the administrator turns on secure mode or switches the model off). If not, live transcription ends at once and recording continues locally in the browser. The check runs about every 10 seconds, so a change of the settings takes effect within that time at the latest (at once when you pause, resume or stop). When you finish, the whole recording is transcribed by a method the settings allow; the partial live text is not used.

## Finishing the recording

When you are done, click the **Stop** button. The application saves the recording and starts the final processing in the background:

- **Speaker identification** (diarisation) runs asynchronously after you stop. In the transcription detail you will see an *"Assigning speakers..."* indicator, which disappears once it is finished — usually within a few minutes.
- The resulting transcription is available immediately; speaker names are filled in automatically.

!!! tip "Backing up the recording"
    While recording, you can download the audio file to your computer as a local backup.

!!! warning "Longest recording when signed in through SSO: 8 hours"
    If you sign in through single sign-on (SSO), a recording must be saved within about 8 hours of opening the recording page (your administrator can change this time); time the page is open without recording counts too. The recording page does not renew your sign-in, and after that time the application ends it. A longer recording is not saved when you stop; the page offers it for download, so you can upload it as a file after signing in again. Split longer meetings into several recordings.

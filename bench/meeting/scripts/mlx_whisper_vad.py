# Whisper on Apple silicon the way InkScriptio runs it (core/apple_silicon.py, no Django needed):
# Silero speech detection, regions merged into windows of at most 30 s, each window decoded on its
# own with mlx-whisper (condition_on_previous_text=False). Decoding the whole file in one pass
# skips passages (310 missing words on Krysar).
# Usage: python -I mlx_whisper_vad.py audio out.txt [mlx repo] [language]
import sys, subprocess, numpy as np, torch, mlx_whisper
from silero_vad import get_speech_timestamps, load_silero_vad

SR, WINDOW = 16000, 30.0
audio_path, out = sys.argv[1], sys.argv[2]
repo = sys.argv[3] if len(sys.argv) > 3 else "mlx-community/whisper-large-v3-turbo"
language = sys.argv[4] if len(sys.argv) > 4 else "cs"

pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", audio_path, "-f", "s16le",
                      "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
stamps = get_speech_timestamps(torch.from_numpy(audio), load_silero_vad(), sampling_rate=SR,
                               max_speech_duration_s=WINDOW)
windows = []
for s in stamps:
    start, end = s["start"] / SR, s["end"] / SR
    if windows and end - windows[-1][0] <= WINDOW:
        windows[-1][1] = end
    else:
        windows.append([start, end])
texts = []
for start, end in windows:
    r = mlx_whisper.transcribe(audio[int(start * SR):int(end * SR)], path_or_hf_repo=repo, language=language,
                               verbose=None, condition_on_previous_text=False)
    texts += [s["text"].strip() for s in r.get("segments", []) if s.get("text", "").strip()]
open(out, "w", encoding="utf-8").write(" ".join(texts) + "\n")
print(f"{len(windows)} windows", file=sys.stderr)

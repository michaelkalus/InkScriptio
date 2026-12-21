# Time InkScriptio's production pyannote diarization (core.tasks.run_diarization_only) on one device.
# Run inside the celery-local container. Device comes from WHISPER_DEVICE (set with docker exec -e).
# Usage: python diar_bench.py out.rttm audio
import os, sys, time, resource
sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "inkscriptio.settings")
import django
django.setup()
import torch
from core import tasks

out, audio = sys.argv[1], sys.argv[2]
stem = os.path.basename(audio).rsplit(".", 1)[0]
t = time.time()
df = tasks.run_diarization_only(audio)
sec = round(time.time() - t, 1)
with open(out, "w") as f:
    for r in df.itertuples():
        f.write(f"SPEAKER {stem} 1 {r.start:.3f} {r.end - r.start:.3f} <NA> <NA> {r.speaker} <NA> <NA>\n")
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
nspk = df["speaker"].nunique() if len(df) else 0
print(f"RESULT diar {stem} device={tasks.WHISPER_DEVICE} threads={torch.get_num_threads()} "
      f"{sec}s segments={len(df)} speakers={nspk} maxrss={rss}MiB", flush=True)

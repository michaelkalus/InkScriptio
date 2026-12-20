# Run InkScriptio's production transcription functions on benchmark audio, inside the celery-local
# container (same code, chunking and diarization as a real job; no database rows are written).
# Usage (in the container): python run_server.py outdir model[,model...] audio1 [audio2 ...]
#   models: turbo, whisperx-large-v3, parakeet-v3, parakeet-ultra, canary-1b-v2, qwen3-asr
# Writes outdir/<audio stem>/<model>.json: text, segments (with speakers), seconds, peak VRAM, settings.
import os, sys, json, time, gc
sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "inkscriptio.settings")
import django
django.setup()
import torch
from core import tasks

outdir, models, audios = sys.argv[1], sys.argv[2].split(","), sys.argv[3:]


class FakeTranscription:
    """Stands in for a Transcription row: the chunked paths only set attributes and save them."""
    def __init__(self, language="cs"):
        self.id = "bench"; self.language = language; self.status = "processing"
        self.is_chunked = False; self.diarization_result = []; self.total_chunks = 0
        self.chunk_results = []; self.failed_chunks = []; self.completed_chunks = 0
        self.processing_notes = {}
    def save(self, *a, **k): pass
    def refresh_from_db(self, *a, **k): pass
    def update_step(self, *a, **k): pass


def _store_chunk_result(t, index, start, segments, end=None):
    """In-memory stand-in for tasks._store_chunk_result (that one locks the database row)."""
    from core.utils import chunk_result_entry, is_indexed_chunk_result
    t.chunk_results = [x for x in (t.chunk_results or [])
                       if not (is_indexed_chunk_result(x) and x["index"] == index)]
    t.chunk_results.append(chunk_result_entry(index, start, segments, end))


def _record_failed_chunk(t, info):
    t.failed_chunks = [e for e in (t.failed_chunks or []) if e.get("index") != info["index"]] + [dict(info)]


tasks._store_chunk_result = _store_chunk_result
tasks._record_failed_chunk = _record_failed_chunk


def turbo(path):
    model = tasks.get_whisper_model("turbo")
    segments, info = model.transcribe(path, language="cs", beam_size=5)
    segs = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segments]
    return " ".join(s["text"] for s in segs), segs


def ultra(path):
    return tasks._transcribe_nemo(path, label="ParakeetUltra", models_dir=tasks.PARAKEET_MODELS_DIR,
                                  model_subdir="parakeet-ultra", nemo_filename="parakeet-ultra.nemo",
                                  hf_model_id="nvidia/parakeet-tdt-0.6b-v3", transcribe_kwargs={"timestamps": True},
                                  attention_switching=True)


RUN = {
    "turbo": (turbo, "faster-whisper large-v3-turbo, beam 5, language cs (production 'turbo' path)"),
    "whisperx-large-v3": (lambda p: tasks.transcribe_whisperx_chunked(FakeTranscription(), p),
                          "transcribe_whisperx_chunked, production chunk settings, diarization"),
    "parakeet-v3": (lambda p: tasks.transcribe_parakeet(p, "cs"), "transcribe_parakeet (NeMo), diarization"),
    "parakeet-ultra": (ultra, "_transcribe_nemo with parakeet-ultra.nemo, same settings as v3"),
    "canary-1b-v2": (lambda p: tasks.transcribe_canary(p, "cs"), "transcribe_canary (NeMo), cs->cs, diarization"),
    "qwen3-asr": (lambda p: tasks.transcribe_qwen3_chunked(FakeTranscription(), p), "transcribe_qwen3_chunked"),
}

for m in models:
    fn, settings = RUN[m]
    for audio in audios:
        stem = os.path.basename(audio).rsplit(".", 1)[0]
        out = os.path.join(outdir, stem, m + ".json")
        if os.path.exists(out):
            if json.load(open(out, encoding="utf-8")).get("error") is None:
                continue                            # done; failed runs are repeated
        os.makedirs(os.path.dirname(out), exist_ok=True)
        torch.cuda.reset_peak_memory_stats()
        t = time.time()
        try:
            text, segs = fn(audio)
            err = None
        except Exception as e:                      # keep going with the other runs
            text, segs, err = "", [], f"{type(e).__name__}: {e}"[:500]
        sec = round(time.time() - t, 1)
        peak = round(torch.cuda.max_memory_allocated() / 2 ** 20)
        json.dump({"model": m, "audio": stem, "seconds": sec, "peak_vram_mib": peak, "settings": settings,
                   "error": err, "text": text, "segments": segs}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"RESULT {stem} {m} {sec}s peak={peak}MiB chars={len(text)} err={err}", flush=True)
        tasks._model_cache.clear(); gc.collect(); torch.cuda.empty_cache()
print("DONE", flush=True)

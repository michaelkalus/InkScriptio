# FLEURS cs_cz test: write hypotheses of Whisper-family models to JSONL (scoring is separate,
# see score_fleurs.py). Needs a CUDA GPU.
# Usage:
#   python fleurs_eval.py TSV WAVDIR OUTDIR JOB [JOB ...]
# JOB is NAME=KIND:MODEL[:LANG]
#   KIND hf   transformers generate, greedy, settings of the BuzzASR evaluation script
#             (no_repeat_ngram_size=3, repetition_penalty=1.2, max_new_tokens=256)
#   KIND ct2  faster-whisper, beam 5, Czech, condition_on_previous_text=False
#   MODEL     Hugging Face id or local path (ct2: a CTranslate2 model directory)
# Example:
#   python fleurs_eval.py test.tsv test out buzz-ct2-beam5=ct2:/models/buzz-ct2 \
#       large-v3-hf-greedy=hf:openai/whisper-large-v3:czech
import csv, json, os, sys, time
import soundfile as sf, torch

tsv, wavdir, out = sys.argv[1:4]
jobs = sys.argv[4:]
if not jobs:
    sys.exit(__doc__ or "usage: fleurs_eval.py TSV WAVDIR OUTDIR NAME=KIND:MODEL[:LANG] ...")
os.makedirs(out, exist_ok=True)
# FLEURS tsv columns: id, file_name, raw_transcription, transcription, phonemes, num_samples, gender
rows = list(csv.reader(open(tsv, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
items = [(r[1], r[2], r[3]) for r in rows]
print("utterances", len(items), flush=True)


def load(fn):
    a, sr = sf.read(os.path.join(wavdir, fn), dtype="float32")
    assert sr == 16000, fn
    return a if a.ndim == 1 else a.mean(1)


GEN = dict(num_beams=1, no_repeat_ngram_size=3, repetition_penalty=1.2, max_new_tokens=256)


def run_hf(model_id, lang):
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    proc = WhisperProcessor.from_pretrained(model_id)
    m = WhisperForConditionalGeneration.from_pretrained(model_id, torch_dtype=torch.float16).to("cuda").eval()
    gen = dict(GEN)
    if lang:
        gen.update(language=lang, task="transcribe")
    res = []
    with torch.no_grad():
        for fn, _, _ in items:
            f = proc(load(fn), sampling_rate=16000, return_tensors="pt").input_features.to("cuda").half()
            res.append(proc.batch_decode(m.generate(f, **gen), skip_special_tokens=True)[0])
    del m
    return res


def run_ct2(path, _lang):
    from faster_whisper import WhisperModel
    m = WhisperModel(path, device="cuda", compute_type="float16")
    res = []
    for fn, _, _ in items:
        segs, _ = m.transcribe(load(fn), language="cs", beam_size=5, condition_on_previous_text=False)
        res.append(" ".join(s.text.strip() for s in segs))
    del m
    return res


for job in jobs:
    name, spec = job.split("=", 1)
    kind, rest = spec.split(":", 1)
    model, _, lang = rest.partition(":") if kind == "hf" else (rest, "", "")
    t = time.time()
    hyp = {"hf": run_hf, "ct2": run_ct2}[kind](model, lang or None)
    torch.cuda.empty_cache()
    with open(os.path.join(out, name + ".jsonl"), "w", encoding="utf-8") as fh:
        for (fn, raw, norm), h in zip(items, hyp):
            fh.write(json.dumps({"file": fn, "raw": raw, "ref": norm, "hyp": h}, ensure_ascii=False) + "\n")
    print(f"RESULT {name} {time.time() - t:.0f}s", flush=True)

# Run the Mac (Apple silicon) models on the meeting and its variants.
# Usage: run_mac.py outroot audio1.wav [audio2.wav ...]
# Writes outroot/<audio stem>/<model>.txt and outroot/runs.jsonl (model, audio, seconds, settings).
# Models: whisper-turbo-mlx (mlx-whisper on Silero speech windows, as the InkScriptio macOS worker;
# one pass over the whole file skipped passages and, with the default decoding, looped), phonon25-mlx, phonon25-cpu,
# parakeet-v3-mlx (parakeet-mlx, 120 s chunks as on Krysar). Already existing outputs are skipped.
import sys, os, json, time, subprocess, tempfile

# One virtualenv per tool (their dependencies clash): $BENCH_VENVS/{venv-mlxw,venv-fermion,venv-pmlx}.
B = os.environ.get("BENCH_VENVS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "venvs")
HERE = os.path.dirname(os.path.abspath(__file__))
outroot, audios = sys.argv[1], sys.argv[2:]

def whisper(audio, out):
    # Same decoding as the InkScriptio macOS worker: Silero windows of at most 30 s (mlx_whisper_vad.py)
    subprocess.run([f"{B}/venv-mlxw/bin/python", "-I", os.path.join(HERE, "mlx_whisper_vad.py"), audio, out,
                    "mlx-community/whisper-large-v3-turbo", "cs"], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def phonon(device):
    def run(audio, out):
        r = subprocess.run([f"{B}/venv-fermion/bin/fermion", "transcribe", "--json", "phonon-2.5", audio],
                           capture_output=True, text=True, check=True, env={**os.environ, "FERMION_DEVICE": device})
        j = json.loads(r.stdout)
        open(out, "w", encoding="utf-8").write(j["text"].strip() + "\n")
        json.dump(j, open(out.replace(".txt", ".json"), "w", encoding="utf-8"), ensure_ascii=False)
    return run

def parakeet(audio, out):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([f"{B}/venv-pmlx/bin/parakeet-mlx", audio, "--chunk-duration", "120",
                        "--output-format", "txt", "--output-dir", d], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        txt = [f for f in os.listdir(d) if f.endswith(".txt")][0]
        open(out, "w", encoding="utf-8").write(open(os.path.join(d, txt), encoding="utf-8").read())

MODELS = {
    "whisper-turbo-mlx": (whisper, "mlx-community/whisper-large-v3-turbo, language=cs, Silero windows <= 30 s, condition_on_previous_text=False"),
    "phonon25-mlx": (phonon("mlx"), "fermion-research 0.2.22 + mlx-audio 0.4.6, FERMION_DEVICE=mlx"),
    "phonon25-cpu": (phonon("cpu"), "fermion-research 0.2.22, FERMION_DEVICE=cpu"),
    "parakeet-v3-mlx": (parakeet, "parakeet-mlx, parakeet-tdt-0.6b-v3, chunk 120 s"),
}
log = open(os.path.join(outroot, "runs.jsonl"), "a")
for audio in audios:
    stem = os.path.basename(audio).rsplit(".", 1)[0]
    d = os.path.join(outroot, stem); os.makedirs(d, exist_ok=True)
    for m, (fn, settings) in MODELS.items():
        out = os.path.join(d, m + ".txt")
        if os.path.exists(out):
            continue
        t = time.time()
        fn(audio, out)
        sec = round(time.time() - t, 1)
        log.write(json.dumps({"model": m, "audio": audio, "seconds": sec, "settings": settings}) + "\n"); log.flush()
        print(stem, m, sec, "s", flush=True)

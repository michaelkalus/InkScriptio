# Render degraded variants of the assembled meeting. The timeline is kept, so the reference, RTTM
# and UEM of the clean meeting apply to every variant. Everything is synthetic and seeded.
# Usage: degrade.py out/meeting_v2.segments.json outdir [variant ...]
#   variants: room, room_snr15, room_snr5, phone, teams (default: all)
# Writes outdir/<name>.<variant>.wav and outdir/<name>.variants.json (parameters, measured SNR,
# alignment lag against the clean mix, peak scale, sha256).
import sys, os, json, hashlib, subprocess, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cliplib import SR, load, prepare
import pyroomacoustics as pra
from scipy import signal

seg_path, outdir = sys.argv[1], sys.argv[2]
wanted = sys.argv[3:] or ["room", "room_snr15", "room_snr5", "phone", "teams"]
os.makedirs(outdir, exist_ok=True)
data = json.load(open(seg_path, encoding="utf-8"))
meta, clips = data["meta"], data["clips"]
N = int(round(meta["duration"] * SR))
name = os.path.basename(seg_path).replace(".segments.json", "")
SEED = 2026

# ---------- per-speaker stems (same placement and gain as assemble.py) ----------
def stems():
    out = {}
    for c in clips:
        a, _ = prepare(load(c["file"]))
        a = a * 10 ** (c["gain_db"] / 20)
        s = int(round(c["start"] * SR))
        st = out.setdefault(c["speaker"], np.zeros(N, dtype=np.float32))
        st[s:s + len(a)] += a[:max(0, N - s)]
    return out

def voiced_mask():
    m = np.zeros(N, dtype=bool)
    for c in clips:
        for s, e in c["voiced"]:
            m[int(s * SR):int(e * SR)] = True
    return m

# ---------- room: one microphone in the middle of a table, each speaker at its own seat ----------
ROOM = {"dim": [7.0, 5.0, 3.0], "rt60": 0.5, "mic": [3.5, 2.5, 0.8]}
SEATS = {"S1": [2.2, 2.5, 1.2], "S2": [3.0, 1.4, 1.2], "S3": [4.2, 1.5, 1.2],
         "S4": [5.3, 2.4, 1.2], "S5": [4.4, 3.7, 1.2], "S6": [2.9, 3.8, 1.2]}

def rirs():
    absorption, max_order = pra.inverse_sabine(ROOM["rt60"], ROOM["dim"])
    out = {}
    for sp, pos in SEATS.items():
        room = pra.ShoeBox(ROOM["dim"], fs=SR, materials=pra.Material(absorption), max_order=max_order)
        room.add_source(pos)
        room.add_microphone(ROOM["mic"])
        room.compute_rir()
        h = np.array(room.rir[0][0], dtype=np.float64)
        d = int(np.argmax(np.abs(h)))
        h = h[max(0, d - 16):]                     # remove propagation delay: keep the timeline
        out[sp] = (h / np.abs(h).max()).astype(np.float32)   # direct path = 1, gain_db stays the level
    return out

def room_mix(st, hs):
    mix = np.zeros(N, dtype=np.float32)
    for sp, x in st.items():
        mix += signal.oaconvolve(x, hs[sp])[:N].astype(np.float32)
    return mix

# ---------- noise: ventilation (pink, low-passed), mains hum, keyboard clicks ----------
def noise(seed):
    rng = np.random.default_rng(seed)
    w = rng.standard_normal(N)
    f = np.fft.rfftfreq(N, 1 / SR)
    spec = np.fft.rfft(w) / np.sqrt(np.maximum(f, 20.0))          # pink
    spec *= 1 / (1 + (f / 1500.0) ** 4)                             # ventilation is dull
    vent = np.fft.irfft(spec, n=N)
    vent /= vent.std()
    t = np.arange(N) / SR
    hum = sum(a * np.sin(2 * np.pi * 50 * k * t + rng.uniform(0, 6.28)) for k, a in ((1, 0.3), (2, 0.15), (3, 0.08)))
    clicks = np.zeros(N)
    n_clicks = int(meta["duration"] * 0.6)                          # typing in bursts, ~0.6 clicks/s on average
    burst_starts = rng.uniform(0, meta["duration"], n_clicks // 8)
    for b in burst_starts:
        for k in range(8):
            p = int((b + k * rng.uniform(0.08, 0.25)) * SR)
            if p + 160 < N:
                env = np.exp(-np.arange(160) / 25.0)
                clicks[p:p + 160] += rng.standard_normal(160) * env * rng.uniform(1.5, 3.0)
    clicks = signal.sosfilt(signal.butter(2, 1000, "highpass", fs=SR, output="sos"), clicks)
    n = vent + hum + clicks
    return (n / n.std()).astype(np.float32)

def add_noise(x, snr_db, seed, mask):
    ps = float(np.mean(x[mask] ** 2))
    n = noise(seed) * np.sqrt(ps / 10 ** (snr_db / 10))
    y = x + n
    measured = 10 * np.log10(ps / float(np.mean(n[mask] ** 2)))
    return y, round(measured, 2)

# ---------- channels ----------
def ffmpeg(x, args_out, args_in=()):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                          *args_out, "-f", "f32le", "-ar", str(SR), "-ac", "1", "-"],
                         input=x.astype(np.float32).tobytes(), capture_output=True, check=True).stdout
    y = np.frombuffer(raw, dtype=np.float32)
    return np.pad(y, (0, max(0, N - len(y))))[:N]

def codec_roundtrip(x, enc):
    """Encode to a temporary file with the given codec args and decode back to 16 kHz float."""
    tmp = os.path.join(outdir, f".tmp_{os.getpid()}.mka")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    *enc, tmp], input=x.astype(np.float32).tobytes(), check=True)
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", tmp, "-f", "f32le", "-ar", str(SR), "-ac", "1", "-"],
                         capture_output=True, check=True).stdout
    os.remove(tmp)
    y = np.frombuffer(raw, dtype=np.float32)
    return np.pad(y, (0, max(0, N - len(y))))[:N]

def phone(x):
    y = ffmpeg(x, ["-af", "highpass=f=300:poles=2,lowpass=f=3400:poles=2"])
    return codec_roundtrip(y, ["-ar", "8000", "-c:a", "pcm_mulaw"])

def packet_loss(x, seed, p_gb=0.01, p_bg=0.5, frame=0.02):
    """Gilbert-Elliott losses on 20 ms frames (mean burst 40 ms, ~2 % frames lost), 2 ms fades, no concealment."""
    rng = np.random.default_rng(seed)
    n = int(frame * SR); fade = int(0.002 * SR)
    y, bad, lost = x.copy(), False, 0
    for i in range(0, N - n, n):
        bad = (rng.random() < p_gb) if not bad else (rng.random() >= p_bg)
        if bad:
            lost += 1
            y[i:i + n] = 0
            y[max(0, i - fade):i] *= np.linspace(1, 0, min(fade, i))
            y[i + n:i + n + fade] *= np.linspace(0, 1, len(y[i + n:i + n + fade]))
    return y, round(100 * lost / (N // n), 2)

def lag(ref, y, seconds=60):
    """Samples by which y lags ref, from cross-correlation of a speech-rich minute."""
    a, b = ref[SR * 60: SR * (60 + seconds)], y[SR * 60: SR * (60 + seconds)]
    c = signal.correlate(b, a, mode="full", method="fft")
    return int(np.argmax(np.abs(c)) - (len(a) - 1))

# ---------- render ----------
st = stems()
clean = sum(st.values())
mask = voiced_mask()
need_room = any(v.startswith("room") or v == "teams" for v in wanted)
hs = rirs() if need_room else None
room = room_mix(st, hs) if need_room else None
report = {"source": seg_path, "seed": SEED, "room": ROOM, "seats": SEATS, "variants": {}}
for v in wanted:
    info = {}
    if v == "room":
        y = room.copy()
    elif v.startswith("room_snr"):
        snr = int(v.replace("room_snr", ""))
        y, info["snr_measured_db"] = add_noise(room, snr, SEED + snr, mask)
        info["snr_target_db"] = snr
    elif v == "phone":
        y = phone(clean)
        info["channel"] = "300-3400 Hz, 8 kHz, G.711 mu-law"
    elif v == "teams":
        y, info["snr_measured_db"] = add_noise(room, 20, SEED + 20, mask)
        y = codec_roundtrip(y, ["-c:a", "libopus", "-b:a", "16k", "-application", "voip"])
        y, info["frames_lost_pct"] = packet_loss(y, SEED + 99)
        info.update({"snr_target_db": 20, "codec": "Opus 16 kb/s voip", "loss": "Gilbert-Elliott 20 ms frames"})
    else:
        sys.exit(f"unknown variant {v}")
    info["lag_samples"] = lag(clean, y)
    peak = float(np.abs(y).max())
    scale = min(1.0, 0.95 / peak) if peak > 0 else 1.0
    y = y * scale
    info["peak_scale"] = round(scale, 4)
    path = os.path.join(outdir, f"{name}.{v}.wav")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    "-c:a", "pcm_s16le", path], input=y.astype(np.float32).tobytes(), check=True)
    info["sha256"] = hashlib.sha256(open(path, "rb").read()).hexdigest()
    report["variants"][v] = info
    print(v, info, flush=True)
json.dump(report, open(os.path.join(outdir, f"{name}.variants.json"), "w"), indent=1)

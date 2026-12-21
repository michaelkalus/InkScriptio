# Shared clip handling for assemble.py and degrade.py: load any audio as 16 kHz mono float,
# trim silence with a relative threshold, scale voiced RMS to a target level, return voiced intervals.
import sys, subprocess, numpy as np
SR = 16000
TARGET_RMS_DB = -22.0          # speech level of a speaker at 0 dB gain (RMS over voiced frames)

def load(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(SR),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768

def frame_db(a, n=160):
    m = len(a) // n
    e = np.sqrt(np.mean(a[:m * n].reshape(m, n) ** 2, axis=1) + 1e-12)
    return 20 * np.log10(e)

def prepare(a):
    """Trim silence (relative threshold), scale voiced RMS to TARGET_RMS_DB, return clip + voiced intervals."""
    db = frame_db(a)
    if len(db) == 0 or db.max() < -70:
        sys.exit("empty clip")
    voiced = db > db.max() - 40
    idx = np.where(voiced)[0]
    s, e = max(0, idx[0] - 5), min(len(db), idx[-1] + 10)       # 50 ms before, 100 ms after
    a = a[s * 160: e * 160]
    voiced = voiced[s:e]
    rms_db = 10 * np.log10(np.mean(10 ** (frame_db(a)[voiced] / 10)))
    a = a * 10 ** ((TARGET_RMS_DB - rms_db) / 20)
    # voiced intervals in seconds; gaps shorter than 0.3 s are bridged
    iv, start, last, quiet = [], None, 0, 0
    for i, v in enumerate(voiced):
        if v:
            if start is None:
                start = i
            last, quiet = i, 0
        elif start is not None:
            quiet += 1
            if quiet >= 30:
                iv.append((start / 100, (last + 1) / 100)); start = None
    if start is not None:
        iv.append((start / 100, (last + 1) / 100))
    return a, iv


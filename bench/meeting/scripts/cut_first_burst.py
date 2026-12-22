# Keep only the first speech burst of short reaction clips (ZONOS tends to append junk after a pause).
# A burst ends at the first silence of >= GAP seconds (frame energy below -35 dB of the clip peak).
# Usage: cut_first_burst.py in.wav out.wav
import sys, numpy as np, soundfile as sf
GAP, FRAME = 0.12, 0.01
a, sr = sf.read(sys.argv[1], dtype="float32")
if a.ndim > 1:
    a = a.mean(axis=1)
n = int(FRAME * sr)
e = np.array([np.sqrt(np.mean(a[i:i + n] ** 2)) for i in range(0, len(a) - n, n)])
thr = e.max() * 10 ** (-35 / 20)
voiced = e > thr
start = int(np.argmax(voiced))
end, quiet = start, 0
for i in range(start, len(voiced)):
    if voiced[i]:
        end, quiet = i, 0
    else:
        quiet += 1
        if quiet * FRAME >= GAP:
            break
cut = a[max(0, (start - 3) * n): (end + 4) * n]
sf.write(sys.argv[2], cut, sr)
print(f"{sys.argv[1]}: {len(a)/sr:.2f}s -> {len(cut)/sr:.2f}s")

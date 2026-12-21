#!/bin/sh
# Phonon 2.5 on the CPU of a Linux x86-64 host (no GPU used). Measures wall time and peak RSS.
# Usage: run_phonon_cpu.sh venvdir outdir audio1 [audio2 ...]
set -e
VENV=$1; OUT=$2; shift 2
if [ ! -x "$VENV/bin/fermion" ]; then
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q --upgrade pip
    "$VENV/bin/pip" install -q torch --index-url https://download.pytorch.org/whl/cpu
    "$VENV/bin/pip" install -q fermion-research==0.2.22
fi
for a in "$@"; do
    stem=$(basename "$a"); stem=${stem%.*}
    mkdir -p "$OUT/$stem"
    [ -f "$OUT/$stem/phonon25-cpu.json" ] && continue
    FERMION_DEVICE=cpu /usr/bin/time -v -o "$OUT/$stem/phonon25-cpu.time" \
        "$VENV/bin/fermion" transcribe --json phonon-2.5 "$a" > "$OUT/$stem/phonon25-cpu.json"
    w=$(grep "Elapsed (wall clock)" "$OUT/$stem/phonon25-cpu.time" | awk '{print $NF}')
    r=$(grep "Maximum resident" "$OUT/$stem/phonon25-cpu.time" | awk '{print $NF}')
    echo "RESULT $stem phonon25-cpu wall=$w maxrss_kb=$r"
done
echo DONE

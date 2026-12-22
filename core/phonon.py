"""
Phonon 2.5 (Fermion Research, CC-BY-4.0, based on NVIDIA Parakeet TDT 0.6B v3).

Runs as a subprocess in its own virtual environment (PHONON_VENV): the runtime
(fermion-research) needs transformers 5 and with it huggingface-hub 1.3 or newer,
while pyannote.audio 3.4 in the worker needs huggingface-hub 0.x. The process
also returns all its memory when it ends and can be killed when a job is cancelled.

scripts/setup_phonon.sh creates the environment and downloads the model to
PHONON_MODELS_DIR. A job never downloads anything. The model is offered once it
is installed; the web container sees the same directory (docker-compose.macos.yml).

FERMION_DEVICE picks the engine. The default is cpu: measured on an M2 Pro with 16 GB,
10 minutes of audio took 9 s and 1.3 GB on the CPU, 15 s and 10.6 GB on MLX, whose
memory grows with the length of the recording (2 hours on the CPU: 1.6 GB).

Nothing here imports the runtime, so the module is safe in the web process.
Offered only on a macOS worker for now (core/apple_silicon.py).
"""
import json
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

MODEL_KEY = 'phonon-2.5'
# Where the pinned runtime (requirements-phonon.txt) unpacks the model, and its files
MODEL_SUBDIR = os.path.join('speech', 'FermionResearch__Phonon-2.5')
MODEL_NAME = 'model_phonon25_f25x1_48k_int6'
MODEL_FILES = ('config.json', 'packed_manifest.json', 'model.fermion')

DEVICES = ('cpu', 'mlx')
# How often a running job looks whether it was cancelled
POLL_SECONDS = 2.0
# A stalled process must not block the only local worker: it is killed after twice
# the length of the recording (it normally needs a tenth of it), at least this long
MIN_TIMEOUT_SECONDS = 1800
WAV_BYTES_PER_SECOND = 32000  # 16 kHz, mono, 16 bit

# The runtime is third-party code: it gets these variables only, not the
# passwords and API keys of the worker.
_PASSED_ENV = ('PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'LC_CTYPE', 'FERMION_CPU_THREADS')


class PhononError(Exception):
    """Phonon is not installed or failed; the message is shown to the user."""


def executable() -> Path:
    return Path(settings.PHONON_VENV) / 'bin' / 'fermion'


def model_dir() -> Path:
    return Path(settings.PHONON_MODELS_DIR).absolute() / MODEL_SUBDIR / MODEL_NAME


def is_model_installed() -> bool:
    return all((model_dir() / name).is_file() for name in MODEL_FILES)


def is_runtime_installed() -> bool:
    return os.access(executable(), os.X_OK)


def _device() -> str:
    device = settings.PHONON_DEVICE
    if device not in DEVICES:
        raise PhononError(f"FERMION_DEVICE must be one of: {', '.join(DEVICES)}.")
    return device


def _environment(device: str) -> dict:
    env = {key: os.environ[key] for key in _PASSED_ENV if key in os.environ}
    env.update({
        'FERMION_DEVICE': device,
        'FERMION_CACHE_DIR': str(settings.PHONON_MODELS_DIR),
        'HF_HUB_OFFLINE': '1',
        'HF_HUB_DISABLE_TELEMETRY': '1',
        'PYTHONIOENCODING': 'utf-8',
    })
    return env


def _run(command, env, workdir, check_cancel, timeout) -> str:
    """
    Run the command and return its standard output. Output goes to files, a pipe
    could fill up while we wait. check_cancel raises to stop the job; the process
    is killed on any exception.
    """
    if check_cancel:
        check_cancel()
    deadline = time.monotonic() + timeout
    out_path, err_path = Path(workdir) / 'out.json', Path(workdir) / 'err.txt'
    with open(out_path, 'wb') as out, open(err_path, 'wb') as err:
        process = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err)
        try:
            while True:
                try:
                    code = process.wait(timeout=POLL_SECONDS)
                    break
                except subprocess.TimeoutExpired:
                    if check_cancel:
                        check_cancel()
                    if time.monotonic() > deadline:
                        raise PhononError("Phonon did not finish in time and was stopped.")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    if code != 0:
        logger.error("Phonon failed (exit code %s): %s", code,
                     err_path.read_text(encoding='utf-8', errors='replace')[-2000:])
        raise PhononError(f"Phonon failed (exit code {code}). See the worker log.")
    return out_path.read_text(encoding='utf-8')


def _words(result: dict) -> list:
    """Timed words in the shape core.tasks._words_to_segments() takes."""
    return [
        {'word': word['text'], 'start': float(word['start']), 'end': float(word['end'])}
        for word in result.get('words') or []
        if word['text'].strip()
    ]


def transcribe(audio_path: str, check_cancel=None) -> list:
    """
    Transcribe a file, segments [{start, end, text, speaker: None}]. The model
    detects the language itself and takes long recordings whole.
    """
    from core.tasks import _words_to_segments, extract_audio_from_video

    device = _device()
    if not is_runtime_installed() or not is_model_installed():
        raise PhononError("Phonon 2.5 is not installed on the worker. Run scripts/setup_phonon.sh.")

    with tempfile.TemporaryDirectory(prefix='phonon-') as workdir:
        # The runtime does not read m4a, aac or webm
        wav_path = os.path.join(workdir, 'audio.wav')
        if not extract_audio_from_video(audio_path, wav_path):
            raise PhononError("The recording could not be converted for Phonon.")
        size = os.path.getsize(wav_path) if os.path.exists(wav_path) else 0
        timeout = max(MIN_TIMEOUT_SECONDS, 2 * size / WAV_BYTES_PER_SECOND)
        logger.info("Phonon: transcribing on %s", device)
        output = _run(
            [str(executable()), 'transcribe', '--json', str(model_dir()), wav_path],
            _environment(device), workdir, check_cancel, timeout)

    try:
        result = json.loads(output)
        words, text = _words(result), result['text'].strip()
        duration = float(result.get('duration_seconds') or 0.0)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise PhononError("Phonon returned an unexpected result.") from exc
    logger.info("Phonon: %s words from %.0f s of audio in %s s",
                len(words), duration, result.get('decode_seconds'))
    return _words_to_segments(words, text, duration)

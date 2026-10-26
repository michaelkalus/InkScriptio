"""
Optional shared GPU lock for hosts where InkScriptio shares the GPU with other projects.

Protocol (see docs/superpowers/specs/2026-10-26-gpu-lock-design.md):
- Before local ASR, diarization or an Ollama summary the worker writes
  <GPU_LOCK_DIR>/gpu.lock (JSON: owner, task, pid, created_at) atomically.
- It then evicts every model from the shared Ollama server (keep_alive: 0) and
  waits until /api/ps is empty, at most GPU_LOCK_UNLOAD_TIMEOUT seconds.
- After the task the lock is removed (always, in finally).
- Other projects poll the file and back off while it exists; they treat a file
  older than GPU_LOCK_STALE_SECONDS as forgotten.

Everything is a no-op unless settings.GPU_LOCK_DIR is set. Lock helpers never
raise: a failing unload or an unwritable directory is logged and the task runs
without the lock.
"""
import functools
import json
import logging
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import requests
from django.conf import settings

logger = logging.getLogger('core.gpu_lock')

LOCK_NAME = 'gpu.lock'
OWNER = 'inkscriptio'
HTTP_TIMEOUT = 10

# token of the lock this worker wrote last; release() leaves a lock rewritten by
# another worker (celery-local and celery-summary are separate holders)
_token = None


def enabled():
    return bool(getattr(settings, 'GPU_LOCK_DIR', ''))


def _lock_path():
    return os.path.join(settings.GPU_LOCK_DIR, LOCK_NAME)


def ollama_api_base(url):
    """Native Ollama API base: strip a trailing slash and the OpenAI-compatible /v1 suffix."""
    base = (url or '').rstrip('/')
    if base.endswith('/v1'):
        base = base[:-3]
    return base.rstrip('/')


def _default_ollama_url():
    from core.models import SiteSettings
    return SiteSettings.get().ollama_base_url


def _loaded_models(base_url, http):
    resp = http.get(f'{base_url}/api/ps', timeout=HTTP_TIMEOUT)
    if resp.status_code != 200:
        raise requests.RequestException(f'HTTP {resp.status_code} from /api/ps')
    return [m.get('name') or m.get('model') for m in (resp.json().get('models') or [])]


def unload_ollama_models(base_url, timeout, poll_seconds=2.0, http=requests, sleep=time.sleep):
    """Evict every loaded model from Ollama. True when /api/ps is empty before the timeout."""
    try:
        for name in _loaded_models(base_url, http):
            if not name:
                continue
            http.post(f'{base_url}/api/generate', json={'model': name, 'keep_alive': 0},
                      timeout=HTTP_TIMEOUT)
            logger.info('gpu lock: asked Ollama to unload %s', name)
        waited = 0.0
        while _loaded_models(base_url, http):
            if waited >= timeout:
                logger.warning('gpu lock: Ollama still has models loaded after %ss, continuing',
                               timeout)
                return False
            sleep(poll_seconds)
            waited += poll_seconds
        return True
    except (requests.RequestException, ValueError, OSError) as exc:
        logger.warning('gpu lock: could not unload Ollama models at %s: %s', base_url, exc)
        return False


def _existing_lock():
    try:
        with open(_lock_path(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return None


def acquire(task, ollama_url=None):
    """Write the lock and evict Ollama models. False when disabled or the dir is unwritable."""
    global _token
    if not enabled():
        return False
    path = _lock_path()
    token = uuid.uuid4().hex
    try:
        os.makedirs(settings.GPU_LOCK_DIR, exist_ok=True)
        previous = _existing_lock()
        if previous is not None and previous.get('owner') not in (None, OWNER):
            logger.warning('gpu lock: overwriting lock held by %s (%s)',
                           previous.get('owner'), previous.get('task'))
        body = {
            'owner': OWNER,
            'task': task,
            'pid': os.getpid(),
            'token': token,
            'created_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        }
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(body, f)
        os.replace(tmp, path)
    except OSError as exc:
        logger.warning('gpu lock: cannot write %s (%s), running without lock', path, exc)
        return False
    _token = token
    logger.info('gpu lock: acquired for %s (%s)', task, path)
    if getattr(settings, 'GPU_LOCK_UNLOAD_OLLAMA', True):
        # the lock is already written: whatever fails here must not leak it or fail the task
        try:
            base = ollama_api_base(ollama_url or _default_ollama_url())
            unload_ollama_models(base, getattr(settings, 'GPU_LOCK_UNLOAD_TIMEOUT', 60))
        except Exception as exc:  # noqa: BLE001 - DB or settings failure resolving the URL
            logger.warning('gpu lock: skipping Ollama unload (%s)', exc)
    return True


def release():
    """Remove the lock unless another worker rewrote it meanwhile (then it is theirs)."""
    if not enabled():
        return
    current = _existing_lock()
    if current and current.get('token') and current.get('token') != _token:
        logger.info('gpu lock: left in place, now held by %s (pid %s)',
                    current.get('task'), current.get('pid'))
        return
    try:
        os.remove(_lock_path())
        logger.info('gpu lock: released')
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning('gpu lock: cannot remove lock: %s', exc)


@contextmanager
def held(task, ollama_url=None, enabled=True):
    """Hold the GPU lock for the duration of the block (no-op when disabled)."""
    acquired = enabled and acquire(task, ollama_url=ollama_url)
    try:
        yield acquired
    finally:
        if acquired:
            release()


def holding(task):
    """Decorator form of held(task); tags the wrapper with gpu_lock_task."""
    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with held(task):
                return fn(*args, **kwargs)
        wrapper.gpu_lock_task = task
        return wrapper
    return decorate

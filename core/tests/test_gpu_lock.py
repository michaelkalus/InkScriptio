"""
Tests for the optional shared GPU lock (core/gpu_lock.py).

Before local ASR, diarization or an Ollama summary the worker writes
<GPU_LOCK_DIR>/gpu.lock, evicts every model from the shared Ollama server and
removes the lock afterwards. Other GPU projects on the same host honour the file.
"""
import json
import os
import shutil
import tempfile
from unittest import mock

import requests
from django.test import SimpleTestCase

from core import gpu_lock


class FakeHttp:
    """Scripted /api/ps responses; records /api/generate posts."""

    def __init__(self, ps_responses, fail=False):
        self.ps = list(ps_responses)
        self.posts = []
        self.fail = fail

    def get(self, url, timeout):
        if self.fail:
            raise requests.ConnectionError('down')
        body = self.ps.pop(0) if len(self.ps) > 1 else self.ps[0]
        return mock.Mock(status_code=200, json=lambda: {'models': [{'name': m} for m in body]})

    def post(self, url, json, timeout):
        self.posts.append((url, json))
        return mock.Mock(status_code=200)


class UnloadTests(SimpleTestCase):
    def test_unloads_each_model_and_waits_until_empty(self):
        http = FakeHttp([['gemma3:12b', 'qwen3-8b-24k'], ['gemma3:12b'], []])
        ok = gpu_lock.unload_ollama_models('http://ollama:11434', 60, http=http, sleep=lambda s: None)
        self.assertTrue(ok)
        self.assertEqual([j for _, j in http.posts],
                         [{'model': 'gemma3:12b', 'keep_alive': 0},
                          {'model': 'qwen3-8b-24k', 'keep_alive': 0}])
        self.assertTrue(all(u == 'http://ollama:11434/api/generate' for u, _ in http.posts))

    def test_timeout_returns_false(self):
        http = FakeHttp([['gemma3:12b']])
        ok = gpu_lock.unload_ollama_models('http://ollama:11434', 6, poll_seconds=2,
                                           http=http, sleep=lambda s: None)
        self.assertFalse(ok)

    def test_ollama_down_returns_false_without_raising(self):
        self.assertFalse(gpu_lock.unload_ollama_models('http://x', 60, http=FakeHttp([[]], fail=True)))

    def test_ollama_api_base(self):
        self.assertEqual(gpu_lock.ollama_api_base('http://h:11434/v1/'), 'http://h:11434')
        self.assertEqual(gpu_lock.ollama_api_base('http://h:11434/v1'), 'http://h:11434')
        self.assertEqual(gpu_lock.ollama_api_base('http://h:11434'), 'http://h:11434')


class AcquireReleaseTests(SimpleTestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.lock = os.path.join(self.d, gpu_lock.LOCK_NAME)
        p = mock.patch.object(gpu_lock, '_default_ollama_url', return_value='http://ollama:11434/v1')
        p.start()
        self.addCleanup(p.stop)
        s = self.settings(GPU_LOCK_DIR=self.d, GPU_LOCK_UNLOAD_OLLAMA=False,
                          GPU_LOCK_STALE_SECONDS=7200, GPU_LOCK_UNLOAD_TIMEOUT=60)
        s.enable()
        self.addCleanup(s.disable)

    def test_disabled_without_dir(self):
        with self.settings(GPU_LOCK_DIR=''):
            self.assertFalse(gpu_lock.enabled())
            self.assertFalse(gpu_lock.acquire('transcribe'))
        self.assertFalse(os.path.exists(self.lock))

    def test_acquire_writes_json_and_release_removes(self):
        self.assertTrue(gpu_lock.acquire('transcribe'))
        with open(self.lock) as f:
            data = json.load(f)
        self.assertEqual((data['owner'], data['task'], data['pid']),
                         ('inkscriptio', 'transcribe', os.getpid()))
        self.assertTrue(data['created_at'].endswith('Z'))
        gpu_lock.release()
        self.assertFalse(os.path.exists(self.lock))
        gpu_lock.release()  # idempotent

    def test_overwrites_foreign_lock_with_warning(self):
        with open(self.lock, 'w') as f:
            f.write('{"owner": "comfy", "task": "render"}')
        with self.assertLogs('core.gpu_lock', 'WARNING'):
            gpu_lock.acquire('transcribe')
        with open(self.lock) as f:
            self.assertEqual(json.load(f)['owner'], 'inkscriptio')

    def test_missing_dir_is_created(self):
        sub = os.path.join(self.d, 'sub')
        with self.settings(GPU_LOCK_DIR=sub):
            self.assertTrue(gpu_lock.acquire('transcribe'))
        self.assertTrue(os.path.exists(os.path.join(sub, gpu_lock.LOCK_NAME)))

    def test_unload_called_with_native_base(self):
        with self.settings(GPU_LOCK_UNLOAD_OLLAMA=True), \
                mock.patch.object(gpu_lock, 'unload_ollama_models', return_value=True) as unload:
            gpu_lock.acquire('transcribe')
        unload.assert_called_once_with('http://ollama:11434', 60)

    def test_unload_skipped_when_disabled(self):
        with mock.patch.object(gpu_lock, 'unload_ollama_models') as unload:
            gpu_lock.acquire('transcribe')
        unload.assert_not_called()

    def test_held_releases_on_exception(self):
        with self.assertRaises(RuntimeError):
            with gpu_lock.held('transcribe'):
                self.assertTrue(os.path.exists(self.lock))
                raise RuntimeError('boom')
        self.assertFalse(os.path.exists(self.lock))

    def test_held_can_be_disabled_per_call(self):
        with gpu_lock.held('summary', enabled=False):
            self.assertFalse(os.path.exists(self.lock))

    def test_holding_decorator_wraps_and_tags(self):
        @gpu_lock.holding('diarization')
        def work(x):
            self.assertTrue(os.path.exists(self.lock))
            return x * 2

        self.assertEqual(work(21), 42)
        self.assertFalse(os.path.exists(self.lock))
        self.assertEqual(work.gpu_lock_task, 'diarization')
        self.assertEqual(work.__name__, 'work')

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
from django.test import SimpleTestCase, TestCase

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

    def test_lock_not_leaked_when_ollama_url_lookup_fails(self):
        with self.settings(GPU_LOCK_UNLOAD_OLLAMA=True), \
                mock.patch.object(gpu_lock, '_default_ollama_url', side_effect=RuntimeError('db down')), \
                self.assertLogs('core.gpu_lock', 'WARNING'):
            with gpu_lock.held('transcribe') as acquired:
                self.assertTrue(acquired)
                self.assertTrue(os.path.exists(self.lock))
        self.assertFalse(os.path.exists(self.lock))

    def test_release_leaves_lock_rewritten_by_another_worker(self):
        gpu_lock.acquire('summary')
        with open(self.lock, 'w') as f:
            f.write('{"owner": "inkscriptio", "task": "transcribe", "pid": 1, "token": "other"}')
        gpu_lock.release()
        self.assertTrue(os.path.exists(self.lock))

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


class TaskWiringTests(SimpleTestCase):
    """The local_queue GPU tasks hold the lock around their whole body."""

    def test_transcribe_local_task_holds_lock(self):
        from core import tasks
        order = []
        with mock.patch.object(gpu_lock, 'acquire',
                               side_effect=lambda task, ollama_url=None: order.append(('acquire', task)) or True), \
                mock.patch.object(gpu_lock, 'release', side_effect=lambda: order.append('release')), \
                mock.patch.object(tasks, 'transcribe_audio_logic',
                                  side_effect=lambda *a, **k: order.append('work')):
            tasks.transcribe_local_task.run('tid')
        self.assertEqual(order, [('acquire', 'transcribe'), 'work', 'release'])

    def test_lock_released_when_task_raises(self):
        from core import tasks
        with mock.patch.object(gpu_lock, 'acquire', return_value=True), \
                mock.patch.object(gpu_lock, 'release') as rel, \
                mock.patch.object(tasks, 'transcribe_audio_logic', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                tasks.transcribe_local_task.run('tid')
        rel.assert_called_once()

    def test_diarization_and_chunk_retry_are_wrapped(self):
        from core import tasks
        self.assertEqual(getattr(tasks.post_process_live_recording.run, 'gpu_lock_task', None),
                         'diarization')
        self.assertEqual(getattr(tasks.retry_single_chunk.run, 'gpu_lock_task', None), 'chunk-retry')


class SummaryLockTests(TestCase):
    """The Ollama summary branch holds the lock unless GPU_LOCK_SUMMARY is off."""

    def setUp(self):
        from django.contrib.auth.models import User
        from core.models import MediaFile, Transcription, SummaryTemplate
        self.user = User.objects.create_user('gpuuser', 'gpu@example.com', 'password')
        media = MediaFile.objects.create(owner=self.user, file='t.mp3', original_filename='t.mp3',
                                         mime_type='audio/mpeg', file_size=1, duration_seconds=1)
        self.transcription = Transcription.objects.create(
            media_file=media, owner=self.user, status=Transcription.Status.COMPLETED,
            text='Some text to summarize.')
        self.template = SummaryTemplate.objects.create(name='T', prompt='Summarize.', is_global=True)

    def _run(self):
        from core.tasks import generate_summary_task
        with mock.patch('core.ollama_utils.generate_summary_with_ollama',
                        return_value={'text': 's', 'model': 'qwen3-8b-24k', 'tokens': 1,
                                      'generation_time': 0.1}), \
                mock.patch('core.models.SiteSettings.get',
                           return_value=mock.MagicMock(ollama_base_url='http://ollama:11434/v1',
                                                       ollama_model='qwen3-8b-24k',
                                                       ollama_model_large='')), \
                mock.patch.object(gpu_lock, 'acquire', return_value=True) as acquire, \
                mock.patch.object(gpu_lock, 'release') as release:
            generate_summary_task(transcription_id=str(self.transcription.id),
                                  template_id=str(self.template.id), provider='ollama')
        return acquire, release

    def test_summary_holds_lock_with_site_ollama_url(self):
        with self.settings(GPU_LOCK_SUMMARY=True):
            acquire, release = self._run()
        acquire.assert_called_once_with('summary', ollama_url='http://ollama:11434/v1')
        release.assert_called_once()

    def test_summary_lock_can_be_disabled(self):
        with self.settings(GPU_LOCK_SUMMARY=False):
            acquire, _ = self._run()
        acquire.assert_not_called()

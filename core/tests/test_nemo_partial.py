"""
Parakeet / Canary: a chunk for which the NeMo model returns no output at all is
recorded as a failed chunk (partial transcription), not silently skipped.

NeMo is faked via the fixture in test_parakeet.py. The pipeline is shared by
Parakeet and Canary (_transcribe_nemo), so the end-to-end task test uses
Parakeet and Canary gets one unit test.
"""
from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core import tasks
from core.models import MediaFile, Transcription
from core.tests.test_parakeet import ParakeetTestBase, _FakeHypothesis

CHUNKS = [
    ("/tmp/chunk_000.wav", 0, 610),
    ("/tmp/chunk_001.wav", 600, 1210),
    ("/tmp/chunk_002.wav", 1200, 1500),
]


def _chunk_transcriber(empty_index=None, silent_index=None):
    """Fake asr_model.transcribe: one word per chunk, 8 s after the chunk start
    (outside the overlap cut). empty_index returns no output at all,
    silent_index returns a hypothesis with empty text and no words."""
    def transcribe(paths, **kwargs):
        idx = [c[0] for c in CHUNKS].index(paths[0])
        if idx == empty_index:
            return []
        if idx == silent_index:
            return [_FakeHypothesis("", [])]
        word = f"part{idx}."
        return [_FakeHypothesis(word, [{"word": word, "start": 8.0, "end": 8.5}])]
    return transcribe


class _ChunkedNemoMixin:
    chunk_config = (10, 10)
    duration = 1500.0

    def setUp(self):
        ParakeetTestBase.setUp(self)
        p = mock.patch("core.utils.split_audio", return_value=CHUNKS)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(tasks, "CANARY_MODELS_DIR", "")
        p.start()
        self.addCleanup(p.stop)


class NemoChunkReportTest(_ChunkedNemoMixin, SimpleTestCase):
    def test_chunk_without_output_is_reported(self):
        self.model.transcribe.side_effect = _chunk_transcriber(empty_index=1)
        report = {}
        full_text, _ = tasks.transcribe_parakeet("/media/long.m4a", "cs", chunk_report=report)
        self.assertEqual(full_text, "part0. part2.")
        self.assertEqual(report["total"], 3)
        self.assertEqual(len(report["failed"]), 1)
        entry = report["failed"][0]
        self.assertEqual(entry["index"], 1)
        self.assertEqual(entry["start"], 600)
        self.assertEqual(entry["end"], 1210)
        self.assertEqual(entry["error"], tasks.NEMO_EMPTY_CHUNK_ERROR)
        self.assertIs(entry["retryable"], False)

    def test_canary_shares_the_reporting(self):
        self.model.transcribe.side_effect = _chunk_transcriber(empty_index=2)
        report = {}
        # Canary decodes speech windows; one window per chunk, named like the chunk
        with mock.patch.object(tasks, "_speech_window_files",
                               side_effect=lambda wav, *a: [(wav, 0.0, 10.0)]):
            full_text, _ = tasks.transcribe_canary("/media/long.m4a", "cs", chunk_report=report)
        self.assertEqual(full_text, "part0. part1.")
        self.assertEqual(report["total"], 3)
        self.assertEqual([c["index"] for c in report["failed"]], [2])

    def test_silent_chunk_is_not_a_failure(self):
        self.model.transcribe.side_effect = _chunk_transcriber(silent_index=1)
        report = {}
        full_text, _ = tasks.transcribe_parakeet("/media/long.m4a", "cs", chunk_report=report)
        self.assertEqual(full_text, "part0. part2.")
        self.assertEqual(report["total"], 3)
        self.assertEqual(report["failed"], [])

    def test_report_is_optional(self):
        self.model.transcribe.side_effect = _chunk_transcriber(empty_index=1)
        full_text, _ = tasks.transcribe_parakeet("/media/long.m4a", "cs")
        self.assertEqual(full_text, "part0. part2.")


class _TaskMixin:
    def make_transcription(self, model=Transcription.WhisperModel.PARAKEET):
        self.user = User.objects.create_user("nemo", "nemo@example.com", "pw")
        media = MediaFile.objects.create(
            owner=self.user, file="long.mp3", original_filename="long.mp3",
            mime_type="audio/mpeg", file_size=10, duration_seconds=1500)
        return Transcription.objects.create(
            owner=self.user, media_file=media, whisper_model=model)

    def run_task(self, transcription):
        task_self = mock.MagicMock()
        task_self.request.id = "task-1"
        with mock.patch("core.utils.is_whisper_model_available", return_value=True), \
                mock.patch("core.automations.engine.evaluate_triggers"):
            tasks.transcribe_audio_logic(task_self, str(transcription.id))
        transcription.refresh_from_db()
        return transcription


class NemoPartialTaskTest(_ChunkedNemoMixin, _TaskMixin, TestCase):
    def test_middle_chunk_without_output_gives_partial_transcription(self):
        self.model.transcribe.side_effect = _chunk_transcriber(empty_index=1)
        t = self.run_task(self.make_transcription())
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.total_chunks, 3)
        self.assertEqual(len(t.failed_chunks), 1)
        self.assertEqual(t.failed_chunks[0]["index"], 1)
        self.assertEqual(t.failed_chunks[0]["start"], 600)
        self.assertEqual(t.failed_chunks[0]["end"], 1210)
        self.assertIs(t.failed_chunks[0]["retryable"], False)
        self.assertIn("part0.", t.text)
        self.assertIn("part2.", t.text)
        self.assertEqual(t.incomplete_chunk_counts(), (1, 3))

    def test_silent_chunk_is_not_recorded(self):
        self.model.transcribe.side_effect = _chunk_transcriber(silent_index=1)
        t = self.run_task(self.make_transcription())
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.failed_chunks, [])
        self.assertIsNone(t.incomplete_chunk_counts())

    def test_all_chunks_without_output_keeps_empty_completed_result(self):
        self.model.transcribe.side_effect = lambda paths, **kw: []
        t = self.run_task(self.make_transcription())
        # Same as before this change: an empty result completes with empty text.
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.text, "")
        self.assertEqual(len(t.failed_chunks), 3)


class NemoSingleChunkTaskTest(_TaskMixin, TestCase):
    duration = 120.0
    chunk_config = (10, 5)

    def setUp(self):
        ParakeetTestBase.setUp(self)

    def test_single_chunk_records_nothing(self):
        t = self.run_task(self.make_transcription())
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.failed_chunks, [])
        self.assertIsNone(t.total_chunks)
        self.assertFalse(t.is_chunked)

    def test_single_chunk_without_output_records_nothing(self):
        self.model.transcribe.return_value = []
        t = self.run_task(self.make_transcription())
        self.assertEqual(t.status, Transcription.Status.COMPLETED)
        self.assertEqual(t.failed_chunks, [])
        self.assertIsNone(t.total_chunks)


class IncompleteChunkCountsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("counts", "c@example.com", "pw")

    def make(self, **kwargs):
        return Transcription.objects.create(owner=self.user, **kwargs)

    def test_complete_transcription(self):
        self.assertIsNone(self.make().incomplete_chunk_counts())
        self.assertIsNone(self.make(is_chunked=True, total_chunks=3).incomplete_chunk_counts())

    def test_whisperx_chunked_with_failures(self):
        t = self.make(is_chunked=True, total_chunks=4,
                      failed_chunks=[{"index": 1}, {"index": 3}])
        self.assertEqual(t.incomplete_chunk_counts(), (2, 4))

    def test_nemo_failures_without_is_chunked(self):
        t = self.make(total_chunks=3, failed_chunks=[{"index": 1, "retryable": False}])
        self.assertEqual(t.incomplete_chunk_counts(), (1, 3))


class NonRetryableChunkViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("viewer", "v@example.com", "pw")
        self.client.force_login(self.user)
        media = MediaFile.objects.create(
            owner=self.user, file="partial.mp3", original_filename="partial.mp3",
            mime_type="audio/mpeg", file_size=10, duration_seconds=5)
        self.t = Transcription.objects.create(
            owner=self.user, media_file=media, whisper_model=Transcription.WhisperModel.PARAKEET,
            status=Transcription.Status.COMPLETED, text="part0. part2.",
            segments=[{"start": 8.0, "end": 8.5, "text": "part0."}],
            total_chunks=3,
            failed_chunks=[{"index": 1, "start": 600, "end": 1210,
                            "error": tasks.NEMO_EMPTY_CHUNK_ERROR, "retryable": False}])

    def retry_url(self, index):
        return reverse("core:retry_failed_chunk", kwargs={"pk": self.t.pk, "chunk_index": index})

    def test_detail_shows_partial_warning_without_retry_button(self):
        response = self.client.get(reverse("core:transcription_detail", kwargs={"pk": self.t.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Partial Transcription (1 chunks failed)")
        self.assertContains(response, "Missing: 600s - 1210s")
        self.assertNotContains(response, self.retry_url(1))

    def test_detail_keeps_retry_button_for_old_entries(self):
        self.t.failed_chunks = [{"index": 1, "start": 600, "end": 1210, "error": "boom"}]
        self.t.whisper_model = Transcription.WhisperModel.WHISPERX
        self.t.save(update_fields=["failed_chunks", "whisper_model"])
        response = self.client.get(reverse("core:transcription_detail", kwargs={"pk": self.t.pk}))
        self.assertContains(response, self.retry_url(1))

    @mock.patch("core.tasks.retry_single_chunk.delay")
    def test_retry_view_rejects_non_retryable_chunk(self, mock_delay):
        response = self.client.post(self.retry_url(1), follow=True)
        mock_delay.assert_not_called()
        self.t.refresh_from_db()
        self.assertEqual(len(self.t.failed_chunks), 1)
        messages = [str(m) for m in response.context["messages"]]
        self.assertTrue(any("cannot be retried" in m for m in messages), messages)

    @mock.patch("core.tasks.retry_single_chunk.delay")
    def test_retry_view_still_retries_old_entries(self, mock_delay):
        self.t.failed_chunks = [{"index": 1, "start": 600, "end": 1210, "error": "boom"}]
        self.t.whisper_model = Transcription.WhisperModel.WHISPERX
        self.t.save(update_fields=["failed_chunks", "whisper_model"])
        self.client.post(self.retry_url(1))
        mock_delay.assert_called_once_with(str(self.t.id), 1, mock.ANY)

    def whisperx_with(self, entry):
        self.t.failed_chunks = [entry]
        self.t.whisper_model = Transcription.WhisperModel.WHISPERX
        self.t.save(update_fields=["failed_chunks", "whisper_model"])

    def detail(self):
        return self.client.get(reverse("core:transcription_detail", kwargs={"pk": self.t.pk}))

    @mock.patch("core.tasks.retry_single_chunk.delay")
    def test_retryable_flag_alone_blocks_retry(self, mock_delay):
        self.whisperx_with({"index": 1, "start": 600, "end": 1210, "error": "boom", "retryable": False})
        self.assertNotContains(self.detail(), self.retry_url(1))
        self.client.post(self.retry_url(1))
        mock_delay.assert_not_called()

    def test_known_reason_is_translated(self):
        from django.utils import translation
        with translation.override("cs"):
            response = self.detail()
        self.assertNotContains(response, tasks.NEMO_EMPTY_CHUNK_ERROR)

    def test_non_string_error_values_render(self):
        for value in (None, 42, {"code": 1}):
            self.whisperx_with({"index": 1, "start": 600, "end": 1210, "error": value})
            self.assertEqual(self.detail().status_code, 200, value)
        self.whisperx_with({"index": 1, "start": 600, "end": 1210})
        self.assertEqual(self.detail().status_code, 200)

    def test_exception_text_is_escaped_and_not_translated(self):
        self.whisperx_with({"index": 1, "start": 600, "end": 1210, "error": "<b>Retry</b> 100% %(x)s"})
        response = self.detail()
        self.assertContains(response, "(&lt;b&gt;Retry&lt;/b&gt; 100% %(x)s)")

    def test_old_qwen3_entry_has_no_retry_button(self):
        self.t.failed_chunks = [{"index": 1, "start": 600, "end": 1210, "error": "boom"}]
        self.t.whisper_model = Transcription.WhisperModel.QWEN3_ASR
        self.t.save(update_fields=["failed_chunks", "whisper_model"])
        response = self.client.get(reverse("core:transcription_detail", kwargs={"pk": self.t.pk}))
        self.assertContains(response, "Missing: 600s - 1210s")
        self.assertContains(response, "(boom)")
        self.assertNotContains(response, self.retry_url(1))

    @mock.patch("core.tasks.retry_single_chunk.delay")
    def test_retry_view_rejects_old_qwen3_entry(self, mock_delay):
        self.t.failed_chunks = [{"index": 1, "start": 600, "end": 1210, "error": "boom"}]
        self.t.whisper_model = Transcription.WhisperModel.QWEN3_ASR
        self.t.save(update_fields=["failed_chunks", "whisper_model"])
        self.client.post(self.retry_url(1))
        mock_delay.assert_not_called()
        self.t.refresh_from_db()
        self.assertEqual(len(self.t.failed_chunks), 1)


class Qwen3FailedChunkTest(TestCase):
    def test_failed_qwen3_chunk_is_marked_not_retryable(self):
        user = User.objects.create_user("qwen", "q@example.com", "pw")
        t = Transcription.objects.create(
            owner=user, whisper_model=Transcription.WhisperModel.QWEN3_ASR,
            status=Transcription.Status.PROCESSING)
        with mock.patch("core.tasks.transcribe_qwen3_chunk", side_effect=RuntimeError("boom")) as mock_transcribe, \
                mock.patch("time.sleep"):
            ok = tasks.process_qwen3_chunk_with_retry(t, ("/nonexistent.wav", 0.0, 600.0), 0, None, "cs", max_retries=1)
            mock_transcribe.assert_called_once()
        self.assertFalse(ok)
        t.refresh_from_db()
        self.assertEqual(t.failed_chunks[0]["error"], "boom")
        self.assertIs(t.failed_chunks[0]["retryable"], False)

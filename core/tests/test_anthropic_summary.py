import sys
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from core.anthropic_utils import (
    MAX_SUMMARY_TOKENS,
    _build_summary_result,
    generate_summary_with_anthropic,
)


def _fake_response(text_blocks, input_tokens, output_tokens, stop_reason,
                   extra_blocks=None):
    content = list(extra_blocks or [])
    content += [SimpleNamespace(type="text", text=t) for t in text_blocks]
    usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)
    return SimpleNamespace(content=content, usage=usage, stop_reason=stop_reason)


class BuildSummaryResultTest(SimpleTestCase):
    def test_end_turn_is_not_truncated(self):
        resp = _fake_response(["Hello summary"], 1000, 200, "end_turn")
        data = _build_summary_result(resp, "claude-sonnet-5", 8192, 1.5)
        self.assertFalse(data["truncated"])
        self.assertEqual(data["text"], "Hello summary")
        self.assertEqual(data["stop_reason"], "end_turn")

    def test_max_tokens_stop_reason_marks_truncated(self):
        resp = _fake_response(["Cut off..."], 5000, 8192, "max_tokens")
        data = _build_summary_result(resp, "claude-sonnet-5", 8192, 2.0)
        self.assertTrue(data["truncated"])

    def test_token_math_and_breakdown(self):
        resp = _fake_response(["x"], 1234, 567, "end_turn")
        data = _build_summary_result(resp, "claude-sonnet-5", 8192, 0.1)
        self.assertEqual(data["input_tokens"], 1234)
        self.assertEqual(data["output_tokens"], 567)
        self.assertEqual(data["tokens"], 1801)
        self.assertEqual(data["max_output_tokens"], 8192)

    def test_extracts_first_text_block_after_thinking(self):
        thinking = SimpleNamespace(type="thinking", thinking="reasoning...")
        resp = _fake_response(["Real answer"], 10, 5, "end_turn", extra_blocks=[thinking])
        data = _build_summary_result(resp, "claude-sonnet-5", 8192, 0.1)
        self.assertEqual(data["text"], "Real answer")

    def test_no_text_block_returns_empty_string(self):
        thinking = SimpleNamespace(type="thinking", thinking="only reasoning")
        resp = SimpleNamespace(
            content=[thinking],
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
            stop_reason="end_turn",
        )
        data = _build_summary_result(resp, "claude-sonnet-5", 8192, 0.1)
        self.assertEqual(data["text"], "")


class _FakeBadRequestError(Exception):
    """Stand-in for anthropic.BadRequestError in tests."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class GenerateSummaryRequestTest(SimpleTestCase):
    def _run_with_fake_client(self, response, reject_effort=False):
        calls = []

        class FakeMessages:
            def create(self, **kwargs):
                calls.append(kwargs)
                if reject_effort and "output_config" in kwargs:
                    raise _FakeBadRequestError(
                        "output_config.effort is not supported for this model"
                    )
                return response

        class FakeClient:
            def __init__(self, api_key=None):
                self.messages = FakeMessages()

        fake_anthropic = SimpleNamespace(
            Anthropic=FakeClient, BadRequestError=_FakeBadRequestError
        )
        with mock.patch.dict(sys.modules, {"anthropic": fake_anthropic}):
            result = generate_summary_with_anthropic(
                prompt="Summarize this",
                text="a long transcript",
                model_name="claude-sonnet-5",
                api_key="key",
                language="cs",
            )
        return calls, result

    def test_request_uses_low_effort_and_no_thinking(self):
        calls, _ = self._run_with_fake_client(
            _fake_response(["ok"], 10, 5, "end_turn")
        )
        self.assertEqual(len(calls), 1)
        captured = calls[0]
        self.assertEqual(captured["max_tokens"], MAX_SUMMARY_TOKENS)
        self.assertEqual(captured["max_tokens"], 8192)
        self.assertEqual(captured["output_config"], {"effort": "low"})
        # Never send thinking: models where thinking is always on (Opus 5.5,
        # Fable) reject thinking={"type": "disabled"} with a 400.
        self.assertNotIn("thinking", captured)

    def test_falls_back_without_output_config_when_model_rejects_effort(self):
        calls, result = self._run_with_fake_client(
            _fake_response(["ok"], 10, 5, "end_turn"), reject_effort=True
        )
        # First attempt carries effort, gets rejected; retry drops it.
        self.assertEqual(len(calls), 2)
        self.assertIn("output_config", calls[0])
        self.assertNotIn("output_config", calls[1])
        self.assertEqual(result["text"], "ok")

    def test_truncation_flag_propagates_from_response(self):
        _, result = self._run_with_fake_client(
            _fake_response(["cut"], 9000, 8192, "max_tokens")
        )
        self.assertTrue(result["truncated"])
        self.assertEqual(result["output_tokens"], 8192)

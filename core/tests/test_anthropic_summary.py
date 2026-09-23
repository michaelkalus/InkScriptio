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


class GenerateSummaryRequestTest(SimpleTestCase):
    def _run_with_fake_client(self, response):
        captured = {}

        class FakeMessages:
            def create(self, **kwargs):
                captured.update(kwargs)
                return response

        class FakeClient:
            def __init__(self, api_key=None):
                self.messages = FakeMessages()

        fake_anthropic = SimpleNamespace(Anthropic=FakeClient)
        with mock.patch.dict(sys.modules, {"anthropic": fake_anthropic}):
            result = generate_summary_with_anthropic(
                prompt="Summarize this",
                text="a long transcript",
                model_name="claude-sonnet-5",
                api_key="key",
                language="cs",
            )
        return captured, result

    def test_request_disables_thinking_and_uses_configured_max_tokens(self):
        captured, _ = self._run_with_fake_client(
            _fake_response(["ok"], 10, 5, "end_turn")
        )
        self.assertEqual(captured["max_tokens"], MAX_SUMMARY_TOKENS)
        self.assertEqual(captured["max_tokens"], 8192)
        self.assertEqual(captured["thinking"], {"type": "disabled"})

    def test_truncation_flag_propagates_from_response(self):
        _, result = self._run_with_fake_client(
            _fake_response(["cut"], 9000, 8192, "max_tokens")
        )
        self.assertTrue(result["truncated"])
        self.assertEqual(result["output_tokens"], 8192)

"""
Anthropic Claude integration for AI summarization.
"""

import time
import logging

logger = logging.getLogger(__name__)

# Output token ceiling for a summary. Thinking is disabled on the request so the
# whole budget goes to the summary text. Non-streaming keeps this well under the
# SDK HTTP timeout. Bump if long meetings start hitting the limit (see truncated
# flag in the result / WARNING log).
MAX_SUMMARY_TOKENS = 8192


def _first_text(content):
    """Return the text of the first text block in a response, or '' if none."""
    for block in content:
        if getattr(block, 'type', None) == 'text':
            return block.text
    return ""


def _build_summary_result(response, model_name, max_output_tokens, generation_time):
    """Turn an Anthropic Messages response into the summary result dict.

    Kept separate from the API call so it can be unit-tested without the
    anthropic package installed. stop_reason == 'max_tokens' means the summary
    hit the output ceiling and was cut off (truncated).
    """
    input_tokens = response.usage.input_tokens
    output_tokens = response.usage.output_tokens
    stop_reason = getattr(response, 'stop_reason', None)
    truncated = stop_reason == 'max_tokens'

    return {
        "text": _first_text(response.content),
        "model": model_name,
        "tokens": input_tokens + output_tokens,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "max_output_tokens": max_output_tokens,
        "stop_reason": stop_reason,
        "truncated": truncated,
        "generation_time": generation_time,
    }


def generate_summary_with_anthropic(prompt, text, model_name, api_key, language='cs'):
    """
    Generate a summary using the Anthropic Claude API.

    Args:
        prompt: The system/template prompt
        text: The transcription text to summarize
        model_name: Claude model ID (e.g. 'claude-sonnet-5')
        api_key: Anthropic API key
        language: Language code for the response ('cs' or 'en', default 'cs')

    Returns:
        dict: {"text", "model", "tokens", "input_tokens", "output_tokens",
               "max_output_tokens", "stop_reason", "truncated", "generation_time"}

    Raises:
        ImportError: If anthropic package is not installed
        Exception: On API errors
    """
    try:
        import anthropic
    except ImportError:
        raise ImportError("anthropic package not installed. Run: pip install anthropic")

    client = anthropic.Anthropic(api_key=api_key)

    language_names = {'cs': 'Czech', 'en': 'English'}
    language_name = language_names.get(language)
    if language_name is None:
        logger.warning(
            f"Unknown language code '{language}' for Anthropic summary generation, "
            f"defaulting to Czech instruction"
        )
        language_name = 'Czech'
    system_content = f"Respond entirely in {language_name}.\n\n{prompt}"

    start_time = time.time()

    response = client.messages.create(
        model=model_name,
        max_tokens=MAX_SUMMARY_TOKENS,
        # Disable thinking: summarization does not need it, and on models where
        # thinking is on by default (Sonnet 5, Opus 5) it would share the
        # max_tokens budget and could truncate the summary.
        thinking={"type": "disabled"},
        system=system_content,
        messages=[
            {"role": "user", "content": text}
        ]
    )

    generation_time = time.time() - start_time
    result = _build_summary_result(response, model_name, MAX_SUMMARY_TOKENS, generation_time)

    if result["truncated"]:
        logger.warning(
            f"Anthropic summary TRUNCATED: model={model_name}, "
            f"input_tokens={result['input_tokens']}, "
            f"output_tokens={result['output_tokens']} hit max_tokens="
            f"{MAX_SUMMARY_TOKENS}, time={generation_time:.1f}s"
        )
    else:
        logger.info(
            f"Anthropic summary generated: model={model_name}, "
            f"input_tokens={result['input_tokens']}, "
            f"output_tokens={result['output_tokens']}, time={generation_time:.1f}s"
        )

    return result

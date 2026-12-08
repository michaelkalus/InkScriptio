"""
Anthropic Claude integration for AI summarization.
"""

import time
import logging
from core import languages as transcription_languages

logger = logging.getLogger(__name__)

# Output token ceiling for a summary. Summarization asks for the lowest thinking
# effort so reasoning tokens do not eat into this budget. Non-streaming keeps
# this well under the SDK HTTP timeout. Bump if long meetings start hitting the
# limit (see truncated flag in the result / WARNING log).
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


def _create_summary_message(client, anthropic, model_name, system_content, text):
    """Call the Messages API for a summary, portably across model families.

    Summarization does not need extended thinking, so we ask for the lowest
    thinking effort to keep reasoning tokens from eating the summary budget.
    We never send thinking={"type": "disabled"}: models where thinking is
    always on (Opus 5.5, Fable) reject it with a 400. Older models (Haiku 4.5,
    Sonnet 4.5) in turn reject output_config/effort, so if the request is
    rejected for that reason we retry once without it. No model-version lists,
    so newly released models keep working.
    """
    base_kwargs = dict(
        model=model_name,
        max_tokens=MAX_SUMMARY_TOKENS,
        system=system_content,
        messages=[{"role": "user", "content": text}],
    )
    try:
        return client.messages.create(
            output_config={"effort": "low"}, **base_kwargs
        )
    except anthropic.BadRequestError as exc:
        message = str(getattr(exc, "message", exc) or exc).lower()
        if "effort" in message or "output_config" in message:
            logger.info(
                "Model %s rejected output_config/effort; retrying without it",
                model_name,
            )
            return client.messages.create(**base_kwargs)
        raise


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

    language_name = transcription_languages.english_name(language) if transcription_languages.is_known(language) else None
    if language_name is None:
        logger.warning(
            f"Unknown language code '{language}' for Anthropic summary generation, "
            f"defaulting to Czech instruction"
        )
        language_name = 'Czech'
    system_content = f"Respond entirely in {language_name}.\n\n{prompt}"

    start_time = time.time()

    response = _create_summary_message(
        client, anthropic, model_name, system_content, text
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

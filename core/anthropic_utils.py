"""
Anthropic Claude integration for AI summarization.
"""

import time
import logging

logger = logging.getLogger(__name__)


def generate_summary_with_anthropic(prompt, text, model_name, api_key, language='cs'):
    """
    Generate a summary using the Anthropic Claude API.

    Args:
        prompt: The system/template prompt
        text: The transcription text to summarize
        model_name: Claude model ID (e.g. 'claude-haiku-4-5-20251001')
        api_key: Anthropic API key
        language: Language code for the response ('cs' or 'en', default 'cs')

    Returns:
        dict: {"text": str, "model": str, "tokens": int, "generation_time": float}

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
        max_tokens=4096,
        system=system_content,
        messages=[
            {"role": "user", "content": text}
        ]
    )

    generation_time = time.time() - start_time
    tokens = response.usage.input_tokens + response.usage.output_tokens
    summary_text = response.content[0].text

    logger.info(
        f"Anthropic summary generated: model={model_name}, "
        f"tokens={tokens}, time={generation_time:.1f}s"
    )

    return {
        "text": summary_text,
        "model": model_name,
        "tokens": tokens,
        "generation_time": generation_time,
    }

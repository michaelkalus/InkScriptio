"""
Ollama integration utilities for AI summarization.

Provides functions to:
- Create Ollama models with custom context windows
- Check Ollama server availability
- Generate summaries using Ollama API (OpenAI-compatible)
"""

import os
import re
import subprocess
import tempfile
import time
import logging

import requests

logger = logging.getLogger(__name__)


def create_ollama_model_with_context(base_model="llama3.2", context_window=120000):
    """
    Vytvoří Ollama model s rozšířeným context window.

    Kroky:
    1. ollama show --modelfile {base_model} > Modelfile
    2. Přidá řádek: PARAMETER num_ctx {context_window}
    3. ollama create -f Modelfile {base_model}-120k

    Args:
        base_model: Základní model (např. "llama3.2")
        context_window: Velikost context window (120000 = 120k tokens)

    Returns:
        str: Název vytvořeného modelu (např. "llama3.2-120k")

    Raises:
        Exception: Pokud se nepodaří vytvořit model
    """
    model_name = f"{base_model}-120k"

    logger.info(f"Creating Ollama model {model_name} with {context_window} context window")

    # 1. Export modelfile
    result = subprocess.run(
        ["ollama", "show", "--modelfile", base_model],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        raise Exception(f"Failed to get modelfile for {base_model}: {result.stderr}")

    # 2. Přidat num_ctx parametr
    modelfile = result.stdout
    if f"PARAMETER num_ctx" not in modelfile:
        modelfile += f"\nPARAMETER num_ctx {context_window}\n"
    else:
        # Replace existing num_ctx
        modelfile = re.sub(
            r'PARAMETER num_ctx \d+',
            f'PARAMETER num_ctx {context_window}',
            modelfile
        )

    # 3. Uložit do dočasného souboru a vytvořit model
    # Používáme tempfile pro bezpečné vytvoření dočasného souboru
    with tempfile.NamedTemporaryFile(mode='w', suffix='.modelfile', delete=False) as f:
        f.write(modelfile)
        modelfile_path = f.name

    # 4. Vytvořit nový model (s cleanup v případě chyby)
    try:
        result = subprocess.run(
            ["ollama", "create", "-f", modelfile_path, model_name],
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            raise Exception(f"Failed to create model {model_name}: {result.stderr}")

        logger.info(f"Successfully created model {model_name}")
        return model_name
    finally:
        # Cleanup - garantujeme smazání i při chybě
        if os.path.exists(modelfile_path):
            os.remove(modelfile_path)


def check_ollama_available(base_url):
    """
    Zkontroluje zda je Ollama server dostupný.

    Args:
        base_url: URL Ollama serveru (např. "http://localhost:11434/v1")

    Returns:
        bool: True pokud server odpovídá
    """
    try:
        # OpenAI-compatible endpoint má /v1 suffix
        # Ollama native API je na /api/tags
        api_url = base_url.rstrip('/v1') + '/api/tags'
        response = requests.get(api_url, timeout=5)
        return response.status_code == 200
    except requests.RequestException as e:
        logger.warning(f"Ollama server not available at {base_url}: {e}")
        return False


def generate_summary_with_ollama(text, template_prompt, model_name, base_url, language='cs'):
    """
    Vygeneruje shrnutí pomocí Ollama API.

    Args:
        text: Text k sumarizaci (transcription.text)
        template_prompt: Prompt ze šablony
        model_name: Název modelu (např. "llama3.2-120k")
        base_url: URL Ollama serveru
        language: Kód jazyka ('cs', 'en', ...). Default 'cs'.

    Returns:
        dict: {
            "text": "vygenerované shrnutí",
            "model": "llama3.2-120k",
            "tokens": 1234,
            "generation_time": 45.2
        }

    Raises:
        requests.RequestException: Pokud API volání selže
    """
    logger.info(f"Generating summary with {model_name} (text length: {len(text)} chars, language: {language})")
    start_time = time.time()

    # OpenAI-compatible chat completions endpoint
    # base_url is typically http://localhost:11434, endpoint is /v1/chat/completions
    base = base_url.rstrip('/')
    if base.endswith('/v1'):
        url = f"{base}/chat/completions"
    else:
        url = f"{base}/v1/chat/completions"

    # Language instruction - prepend to template prompt
    language_instructions = {
        'cs': 'IMPORTANT: You MUST write your entire response in Czech (čeština). Do not use English.',
        'en': 'IMPORTANT: You MUST write your entire response in English. Do not use Czech.',
    }
    lang_instruction = language_instructions.get(language)
    if lang_instruction is None:
        logger.warning(
            f"Unknown language code '{language}' for summary generation, "
            f"defaulting to Czech instruction"
        )
        lang_instruction = language_instructions['cs']
    system_content = f"{lang_instruction}\n\n{template_prompt}"

    user_prefixes = {
        'cs': 'Transkripce k sumarizaci:\n\n',
        'en': 'Transcript to summarize:\n\n',
    }
    user_prefix = user_prefixes.get(language, user_prefixes['cs'])

    payload = {
        "model": model_name,
        "messages": [
            {
                "role": "system",
                "content": system_content
            },
            {
                "role": "user",
                "content": f"{user_prefix}{text}"
            }
        ],
        "temperature": 0.7,
        "stream": False
    }

    response = requests.post(
        url,
        json=payload,
        timeout=300  # 5 minut max
    )
    response.raise_for_status()

    data = response.json()
    generation_time = time.time() - start_time

    logger.info(f"Summary generated in {generation_time:.1f}s, {data.get('usage', {}).get('total_tokens', 0)} tokens")

    return {
        "text": data["choices"][0]["message"]["content"],
        "model": model_name,
        "tokens": data.get("usage", {}).get("total_tokens", 0),
        "generation_time": generation_time
    }

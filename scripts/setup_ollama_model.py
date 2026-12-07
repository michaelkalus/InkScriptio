#!/usr/bin/env python3
"""
Setup Ollama model with custom context window for InkScriptio.

Standalone script — no Django or pip dependencies required.
Run directly on the host where Ollama is installed.

Usage:
    python3 scripts/setup_ollama_model.py [base_model] [context_size] [num_threads]

Examples:
    python3 scripts/setup_ollama_model.py                                          # Lists available models
    python3 scripts/setup_ollama_model.py qwen3:8b                                 # Creates qwen3-8b-120k (default)
    python3 scripts/setup_ollama_model.py qwen3:8b 24000                           # Creates qwen3-8b-24k (GPU)
    python3 scripts/setup_ollama_model.py qwen3:8b 120000                          # Creates qwen3-8b-120k (CPU)
    python3 scripts/setup_ollama_model.py qwen2.5:72b-instruct-q4_K_M 120000 30   # 72B CPU, 30 threads
"""

import sys
import os
import re
import subprocess
import tempfile
import urllib.request
import urllib.error


def check_ollama_available():
    """Check if Ollama server is running."""
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError):
        return False


def context_label(context_window):
    """Convert context window size to human label (e.g. 24000 -> '24k')."""
    return f"{context_window // 1000}k"


def create_ollama_model_with_context(base_model, context_window=120000, num_threads=None):
    """Create Ollama model with custom context window and optional thread count."""
    label = context_label(context_window)
    model_name = f"{base_model.replace(':', '-')}-{label}"

    # 1. Export modelfile
    result = subprocess.run(
        ["ollama", "show", "--modelfile", base_model],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise Exception(f"Failed to get modelfile for {base_model}: {result.stderr}")

    # 2. Set num_ctx parameter
    modelfile = result.stdout
    if "PARAMETER num_ctx" not in modelfile:
        modelfile += f"\nPARAMETER num_ctx {context_window}\n"
    else:
        modelfile = re.sub(
            r'PARAMETER num_ctx \d+',
            f'PARAMETER num_ctx {context_window}',
            modelfile
        )

    # 3. Set num_thread parameter (useful for CPU-only servers)
    if num_threads is not None:
        if "PARAMETER num_thread" not in modelfile:
            modelfile += f"PARAMETER num_thread {num_threads}\n"
        else:
            modelfile = re.sub(
                r'PARAMETER num_thread \d+',
                f'PARAMETER num_thread {num_threads}',
                modelfile
            )

    # 4. Write to temp file and create model
    with tempfile.NamedTemporaryFile(mode='w', suffix='.modelfile', delete=False) as f:
        f.write(modelfile)
        modelfile_path = f.name

    try:
        result = subprocess.run(
            ["ollama", "create", "-f", modelfile_path, model_name],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            raise Exception(f"Failed to create model {model_name}: {result.stderr}")
        return model_name
    finally:
        if os.path.exists(modelfile_path):
            os.remove(modelfile_path)


def get_installed_models():
    """Get list of installed Ollama models."""
    result = subprocess.run(["ollama", "list"], capture_output=True, text=True)
    if result.returncode != 0:
        return []

    models = []
    for line in result.stdout.strip().split('\n')[1:]:  # Skip header
        if line.strip():
            parts = line.split()
            if parts:
                models.append(parts[0])
    return models


def main():
    print("Ollama Model Setup for InkScriptio")
    print()

    # 1. Check Ollama is running
    print("1. Checking Ollama server...")
    if not check_ollama_available():
        print("   ERROR: Ollama server is not running!")
        print()
        print("   Start it with: ollama serve")
        print()
        return 1

    print("   OK - Ollama server is running")
    print()

    # 2. Get installed models
    installed = get_installed_models()
    print(f"2. Installed models: {', '.join(installed) if installed else 'none'}")
    print()

    # 3. Determine base model and context size
    if len(sys.argv) > 1:
        base_model = sys.argv[1]
    else:
        # No argument - show usage and suggest models
        print("Usage: python3 scripts/setup_ollama_model.py <base_model> [context_size] [num_threads]")
        print()
        print("  context_size  Context window in tokens (default: 120000)")
        print("  num_threads   CPU thread count, e.g. 30 for LXC with 30 vCPUs (optional)")
        print()
        print("Examples:")
        print("  python3 scripts/setup_ollama_model.py qwen3:8b                                 # 120k (CPU)")
        print("  python3 scripts/setup_ollama_model.py qwen3:8b 24000                           # 24k (GPU)")
        print("  python3 scripts/setup_ollama_model.py qwen2.5:72b-instruct-q4_K_M 120000 30   # 72B CPU, 30 threads")
        print()
        if installed:
            print("Installed models:")
            for m in installed:
                print(f"  {m}")
        else:
            print("No models installed.")
        print()
        return 0

    context_window = 120000
    if len(sys.argv) > 2:
        try:
            context_window = int(sys.argv[2])
        except ValueError:
            print(f"   ERROR: Invalid context size: {sys.argv[2]} (must be integer)")
            return 1

    num_threads = None
    if len(sys.argv) > 3:
        try:
            num_threads = int(sys.argv[3])
        except ValueError:
            print(f"   ERROR: Invalid num_threads: {sys.argv[3]} (must be integer)")
            return 1

    # 4. Check if model exists, pull if needed
    print(f"3. Checking base model: {base_model}")
    if base_model not in installed:
        print(f"   Model not installed. Pulling {base_model}...")
        print("   (This may take a while for large models)")
        result = subprocess.run(["ollama", "pull", base_model])
        if result.returncode != 0:
            print(f"   ERROR: Failed to pull {base_model}")
            return 1
        print(f"   OK - Downloaded {base_model}")
    else:
        print(f"   OK - {base_model} already installed")
    print()

    # 5. Create model with custom context
    label = context_label(context_window)
    output_name = f"{base_model.replace(':', '-')}-{label}"
    thread_info = f", {num_threads} threads" if num_threads else ""
    print(f"4. Creating {output_name} with {label} context window{thread_info}...")
    try:
        model_name = create_ollama_model_with_context(base_model, context_window, num_threads)
        print(f"   OK - Created model: {model_name}")
    except Exception as e:
        print(f"   ERROR: Failed to create model: {e}")
        return 1

    # 6. Done
    print()
    print("Setup complete!")
    print()
    print(f"Set OLLAMA_MODEL={model_name} in your .env file.")
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())

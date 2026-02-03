#!/usr/bin/env python
"""
Setup Ollama model with 120k context window for Inkscriptio.

Usage:
    python scripts/setup_ollama_model.py [base_model]

Examples:
    python scripts/setup_ollama_model.py              # Lists available models
    python scripts/setup_ollama_model.py gemma3:12B   # Creates gemma3-12B-120k
    python scripts/setup_ollama_model.py llama3.2     # Creates llama3.2-120k (will pull if needed)
"""

import sys
import os
import subprocess
import django

# Django setup
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')
os.environ.setdefault('DJANGO_SECRET_KEY', 'temp-key-for-setup')
django.setup()

from core.ollama_utils import create_ollama_model_with_context, check_ollama_available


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
    print("Ollama Model Setup for Inkscriptio")
    print()

    # 1. Check Ollama is running
    print("1. Checking Ollama server...")
    if not check_ollama_available("http://localhost:11434/v1"):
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

    # 3. Determine base model
    if len(sys.argv) > 1:
        base_model = sys.argv[1]
    else:
        # No argument - show usage and suggest models
        print("Usage: python scripts/setup_ollama_model.py <base_model>")
        print()
        if installed:
            print("Suggested (already installed):")
            for m in installed:
                if not m.endswith('-120k'):
                    print(f"  python scripts/setup_ollama_model.py {m}")
        else:
            print("No models installed. Example:")
            print("  python scripts/setup_ollama_model.py llama3.2")
            print("  (will download ~4GB)")
        print()
        return 0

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

    # 5. Create 120k context version
    output_name = f"{base_model.replace(':', '-')}-120k"
    print(f"4. Creating {output_name} with 120k context window...")
    try:
        model_name = create_ollama_model_with_context(base_model, 120000)
        print(f"   OK - Created model: {model_name}")
    except Exception as e:
        print(f"   ERROR: Failed to create model: {e}")
        return 1

    # 6. Done
    print()
    print("Setup complete!")
    print()
    print("Next steps:")
    print(f"1. Update SiteSettings in Django Admin:")
    print(f"   ollama_model = {model_name}")
    print()
    print("2. Start the summary worker:")
    print("   celery -A inkscriptio worker -Q summary_queue --concurrency=1")
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())

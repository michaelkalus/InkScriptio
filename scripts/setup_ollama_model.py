#!/usr/bin/env python
"""
Setup Ollama model with 120k context window for Inkscriptio.

Usage:
    python scripts/setup_ollama_model.py
"""

import sys
import os
import django

# Django setup
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inkscriptio.settings')
os.environ.setdefault('DJANGO_SECRET_KEY', 'temp-key-for-setup')
django.setup()

from core.ollama_utils import create_ollama_model_with_context, check_ollama_available


def main():
    print("🚀 Setting up Ollama model for Inkscriptio...")
    print()

    # 1. Check Ollama is running
    print("1️⃣  Checking if Ollama server is running...")
    if not check_ollama_available("http://localhost:11434/v1"):
        print("❌ Ollama server is not running!")
        print()
        print("   Start it with: ollama serve")
        print()
        return 1

    print("✅ Ollama server is running")
    print()

    # 2. Pull base model if needed
    print("2️⃣  Ensuring llama3.2 is installed...")
    import subprocess
    result = subprocess.run(["ollama", "pull", "llama3.2"], capture_output=True, text=True)
    if result.returncode != 0:
        print(f"❌ Failed to pull llama3.2: {result.stderr}")
        return 1

    print("✅ Base model llama3.2 is ready")
    print()

    # 3. Create 120k context version
    print("3️⃣  Creating llama3.2-120k with extended context window...")
    try:
        model_name = create_ollama_model_with_context("llama3.2", 120000)
        print(f"✅ Created model: {model_name}")
    except Exception as e:
        print(f"❌ Failed to create model: {e}")
        return 1

    # 4. Done
    print()
    print("✨ Setup complete!")
    print()
    print("Next steps:")
    print("1. Update your .env file (or leave defaults):")
    print("   OLLAMA_BASE_URL=http://localhost:11434/v1")
    print("   OLLAMA_MODEL=llama3.2-120k")
    print()
    print("2. Start the summary worker:")
    print("   celery -A inkscriptio worker -Q summary_queue --concurrency=1")
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())

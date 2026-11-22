#!/usr/bin/env bash
# One-time setup for macOS / Linux.
# Creates the virtual environment, installs the Python packages and creates .env.
# Safe to run again: it skips what is already done.
set -e
cd "$(dirname "$0")/.."

ok_version='import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)'

if [ -x venv/bin/python ] && venv/bin/python -c "$ok_version" 2>/dev/null; then
  echo "Virtual environment already exists: venv/"
else
  PY=""
  for c in python3.12 python3.13 python3.11 python3.14 python3.15 python3.10 \
           /Library/Frameworks/Python.framework/Versions/3.15/bin/python3 /usr/local/bin/python3.15 \
           /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 /opt/homebrew/bin/python3.13 \
           "$HOME/miniforge3/bin/python3" "$HOME/mambaforge/bin/python3" \
           "$HOME/miniconda3/bin/python3" "$HOME/anaconda3/bin/python3" \
           /opt/anaconda3/bin/python3 /opt/miniconda3/bin/python3 \
           python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c "$ok_version" 2>/dev/null; then
      PY="$c"
      break
    fi
  done
  if [ -z "$PY" ]; then
    echo ""
    echo "No Python 3.10 or newer found."
    echo "Install Python 3.12 from https://www.python.org/downloads/ (or: brew install python@3.12),"
    echo "then run this setup again."
    exit 1
  fi
  echo "Creating virtual environment with $($PY --version) ($PY)"
  rm -rf venv
  "$PY" -m venv venv
fi

echo "Installing Python packages (first time takes a few minutes)..."
venv/bin/python -m pip install --upgrade pip --quiet
venv/bin/python -m pip install -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

echo ""
echo "Setup complete."
echo "  1. Put your Groq API key in .env  (LLM_API_KEY=...)"
echo "  2. Press F5 in VS Code (\"Run Academic Assistant\"), or run: venv/bin/python run.py"

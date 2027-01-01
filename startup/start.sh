#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Python 3.10 or newer was not found. Set PYTHON to its executable." >&2
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    if ! "$PYTHON" -m venv .venv; then
        echo "Could not create .venv. Install the Python venv support package." >&2
        exit 1
    fi
fi

if ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "Python 3.10 or newer is required. Recreate .venv with a supported Python version." >&2
    exit 1
fi

if ! .venv/bin/python -c 'import tkinter' >/dev/null 2>&1; then
    echo "Tkinter is missing. On Debian/Ubuntu, install python3-tk for this Python version." >&2
    exit 1
fi

if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "Could not install dependencies from requirements.txt." >&2
    exit 1
fi

exec .venv/bin/python partlist.py

#!/usr/bin/env bash
# ==============================================================================
# Prixy One-Click Launcher for macOS
# Automatically runs with the virtual environment Python
# ==============================================================================

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"

if [ -f "$DIR/.venv/bin/python" ]; then
    exec "$DIR/.venv/bin/python" -m prixy "$@"
elif [ -f "$DIR/.venv/bin/python3" ]; then
    exec "$DIR/.venv/bin/python3" -m prixy "$@"
elif command -v python3 >/dev/null 2>&1; then
    exec python3 -m prixy "$@"
else
    echo "❌ Error: Python not found in $DIR/.venv or system PATH." >&2
    exit 1
fi


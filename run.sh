#!/usr/bin/env bash
# ==============================================================================
# Prixy One-Click Launcher for macOS
# Automatically runs with the virtual environment Python
# ==============================================================================

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"

# Compile native macOS speech transcription helper if missing
NATIVE_STT="$DIR/prixy/voice/native/transcribe"
if [ ! -f "$NATIVE_STT" ] && command -v swiftc >/dev/null 2>&1; then
    mkdir -p /tmp/clang-cache
    swiftc -module-cache-path /tmp/clang-cache -O -parse-as-library "$DIR/prixy/voice/native/transcribe.swift" -o "$NATIVE_STT" >/dev/null 2>&1
    chmod +x "$NATIVE_STT" >/dev/null 2>&1
fi

# Compile native macOS contacts sync helper if missing
NATIVE_SYNC="$DIR/prixy/integrations/whatsapp/native/sync_contacts"
if [ ! -f "$NATIVE_SYNC" ] && command -v swiftc >/dev/null 2>&1; then
    mkdir -p /tmp/clang-cache
    swiftc -module-cache-path /tmp/clang-cache -O "$DIR/prixy/integrations/whatsapp/native/sync_contacts.swift" -o "$NATIVE_SYNC" >/dev/null 2>&1
    chmod +x "$NATIVE_SYNC" >/dev/null 2>&1
fi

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


# Prixy — Personal AI Assistant

Prixy is a personal, intelligent, cross-platform voice AI desktop companion built with Python and PySide6, optimized for Apple Silicon (macOS) with cross-platform architecture for Windows and Linux.

## Key Features

- **Voice-First Experience**: Local wake-word ("Hey Prixy"), low-latency microphone streaming, Voice Activity Detection (VAD), and streaming speech response.
- **Controlled Tool Execution**: OpenAI function-calling with strict typing, risk evaluation (Low/Medium/High), and explicit user confirmation for sensitive actions.
- **Apple Music Integration**: Native AppleScript automation for playback, playlist search, and live track info.
- **WhatsApp Calling Safety System**: Two-step contact-bound confirmation state machine before initiating calls.
- **Privacy-Conscious Memory**: User-inspectable preferences and context stored locally in SQLite with full deletion controls.
- **Modern Desktop UI**: Translucent acrylic styling, interactive glowing voice orb, and system tray integration.

## Quickstart

### 1. Prerequisites (macOS)
```bash
brew install portaudio ffmpeg
```

### 2. Environment Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 3. Configuration
Copy the configuration template and insert your OpenAI API key:
```bash
cp .env.example .env
```

### 4. Running Tests
```bash
pytest
```

### 5. Launch Prixy
```bash
python -m prixy
```


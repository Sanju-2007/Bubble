# 🔮 Prixy — Personal AI Voice Assistant

> **Your personal, intelligent, cross-platform voice AI companion.**  
> Crafted with Python, PySide6, OpenAI, and native macOS integrations.

---

## 🌟 Overview

Prixy is not a basic chatbot or a toy voice script. It is an extensible, privacy-conscious personal AI assistant designed with a production-grade layered architecture:

- **🎙️ Voice Pipeline**: Microphone capture, speech detection, cloud transcription when configured, and interruptible macOS speech output. A failed transcription is ignored; Prixy never substitutes a guessed command. Ambient wake detection is experimental; use the hotkey or orb for predictable activation.
- **🧠 Intelligent AI Brain**: OpenAI reasoning (`gpt-4o` / `gpt-4o-mini`) with multi-step tool execution, exponential backoff retry on transient errors, and strict input validation.
- **🛡️ Multi-Level Risk Security**: Every tool is classified by risk level (**Low / Medium / High**). Sensitive actions (such as WhatsApp calls) are intercepted and require mandatory user confirmation.
- **🎵 Native Apple Music Integration**: Full playback control, song, album, artist, and playlist search, volume adjustments, and live track metadata inspection via macOS AppleScript automation.
- **📲 WhatsApp Actions**: Contact lookup, chat launch, messaging, and calling through WhatsApp Desktop automation. Outgoing calls and messages require confirmation by default.
- **💾 Local Memory**: Preferences and task history are stored in SQLite (`data/memory.db`). When cloud speech recognition is configured, audio for the active voice turn is sent to that configured provider for transcription.
- **✨ Dark Acrylic Desktop UI**: Built with PySide6, featuring a translucent floating glass window, animated hardware-accelerated glowing voice orb, chat history, music widget, and macOS System Tray integration.

---

## 🏗️ Architecture

Prixy is structured into distinct, decoupled layers connected through an asynchronous, thread-safe `EventBus`:

```
┌────────────────────────────────────────────────────────┐
│                   Desktop UI (PySide6)                 │
│   Voice Orb  •  Chat History  •  Music Card  •  Tray   │
└───────────────────────────▲────────────────────────────┘
                            │ (Events & Signals)
┌───────────────────────────▼────────────────────────────┐
│                    Prixy Event Bus                     │
└─────▲─────────────────────▲──────────────────────▲─────┘
      │                     │                      │
┌─────▼──────────┐   ┌──────▼─────────┐   ┌────────▼─────┐
│ Voice Pipeline │   │ AI Brain Router│   │ Action Engine│
│ • Wake Word    │   │ • Context Win. │   │ • Validation │
│ • VAD Machine  │   │ • Tool Loop    │   │ • Risk Gate  │
│ • Whisper STT  │   │ • Retry Logic  │   │ • Safe Exec  │
│ • Natural TTS  │   │ • Memory Promp.│   │              │
└────────────────┘   └────────────────┘   └───────▲──────┘
                                                  │
                 ┌────────────────────────────────┴──────────────┐
                 │                                               │
         ┌───────▼───────┐   ┌───────────────▼────┐   ┌──────────▼─────┐
         │  Apple Music  │   │  WhatsApp Calling  │   │ Local SQLite   │
         │  Integration  │   │  Safe Automation   │   │ Memory Storage │
         └───────────────┘   └────────────────────┘   └────────────────┘
```

---

## 🚀 Getting Started (Beginner-Friendly Guide)

### 1. Prerequisites (macOS)

Make sure you have Homebrew and Python 3.10+ installed:

```bash
# Install audio I/O libraries
brew install portaudio ffmpeg
```

### 2. Clone and Setup Environment

```bash
git clone https://github.com/your-username/prixy.git
cd Prixy

# Create and activate a clean virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install Prixy with all dependencies
pip install -e ".[dev]"
```

### 3. Configure Your OpenAI API Key

Copy the example environment template:

```bash
cp .env.example .env
```

Open `.env` and paste your OpenAI API key:

```env
OPENAI_API_KEY=sk-proj-your-key-here
```

Prixy needs a working API key and network connection for speech transcription and AI tool routing. You can also enter the key in the visual **Settings** dialog, which stores it in macOS Keychain when available.

### 4. Running the Tests

Prixy comes with a comprehensive test suite of 84 automated tests covering every layer (actions, voice VAD, STT, TTS, memory, music, WhatsApp confirmation, desktop UI, and fault injection):

```bash
pytest
```

---

## 🎮 How to Use Prixy

### 1. Full Desktop GUI Mode (Default)

Launch Prixy's floating acrylic desktop interface:

```bash
python -m prixy
```

- **Wake with Voice**: Ambient wake detection is experimental; the global hotkey and orb are the reliable ways to start listening.
- **Wake with Keyboard**: Press **`⌘ + Shift + Space`** globally from any app.
- **Wake with Mouse**: Click directly on the pulsing glowing orb.
- **Text Mode**: You can also type commands into the bottom input bar.
- **System Tray**: Right-click the purple crystal orb (🔮) in the top macOS menu bar to access settings, mute the microphone, or hide/show the window.

### 2. Headless / CLI One-Shot Mode

Ask Prixy a question or issue a command directly from the terminal without opening any window:

```bash
python -m prixy --ask "What is the system status?"
python -m prixy --ask "Play some relaxing jazz music"
python -m prixy --ask "Remember that my favourite coffee is Cappuccino"
```

### 3. Check System Diagnostics

```bash
python -m prixy --status
```

---

## 🎵 Apple Music Voice Commands

Try saying or typing:
- *"Play something relaxing"*
- *"Play Arijit Singh"*
- *"Play my morning workout playlist"*
- *"Pause the music"* / *"Resume playback"*
- *"Skip to the next song"*
- *"What's currently playing?"*
- *"Set volume to 75%"*

---

## 📲 WhatsApp Setup and Safety

Add your real contacts to `data/contacts.json`; it starts empty to avoid shipping sample phone numbers. Say *"Call [contact]"* or *"Send [contact] a WhatsApp message saying [text]"*. Prixy asks for confirmation and shows the recipient and message in the desktop dialog. Confirm by clicking the matching button or saying yes; cancel or let the timer expire to stop.

WhatsApp Desktop has no public API for initiating calls. Calling and sending rely on URL schemes and macOS Accessibility automation, so app updates or missing permissions can prevent an action. Prixy reports failure if it cannot verify that the call control was activated. Check the recipient and exact message before approving.

Example contact entry (replace with your own details):

```json
[
  {"name": "Your contact", "phone_number": "+<country code><number>", "label": "Mobile"}
]
```

---

## 🔒 Security & Privacy Features

- **No Plaintext Secrets**: API keys are saved directly into macOS Keychain via `keyring`.
- **Privacy Redaction Filter**: Sensitive tokens (`sk-...`) are automatically stripped from log files.
- **Zero Arbitrary Shell Execution**: The AI Brain cannot execute arbitrary bash or shell commands. It can only request strictly typed, predefined tools registered in the `ActionRegistry`.
- **Local Storage**: Memory and preferences stay in SQLite; the WhatsApp contact list stays in local JSON.

---

## 📦 Project Structure

```
Prixy/
├── prixy/
│   ├── actions/           # Controlled tool registry & risk evaluation
│   ├── brain/             # LLM client, dialogue context, & reasoning router
│   ├── config/            # Settings, .env parsing, & OS keychain credentials
│   ├── core/              # EventBus, logging with redaction, master lifecycle
│   ├── desktop/           # PySide6 GUI (Orb widget, music card, tray, settings)
│   ├── integrations/      # Apple Music and WhatsApp adapters & actions
│   ├── memory/            # SQLite storage & privacy-conscious memory manager
│   └── voice/             # Sounddevice I/O, VAD state machine, STT, TTS, wake-word
├── data/                  # Local SQLite database & contacts JSON
├── docs/                  # In-depth guides (macOS permissions, etc.)
├── tests/                 # 84 automated tests across all 10 phases
├── prixy.spec             # PyInstaller macOS .app bundle configuration
├── entitlements.plist     # Hardened runtime macOS entitlements
└── pyproject.toml         # Dependencies and package metadata
```

---

## 📄 License

MIT License — free for personal and educational use.

# 🔮 Prixy — Personal AI Voice Assistant

> **Your personal, intelligent, cross-platform voice AI companion.**  
> Crafted with Python, PySide6, OpenAI, and native macOS integrations.

---

## 🌟 Overview

Prixy is not a basic chatbot or a toy voice script. It is an extensible, privacy-conscious personal AI assistant designed with a production-grade layered architecture:

- **🎙️ Advanced Voice Pipeline**: Local "Hey Prixy" wake-word detection, real-time Voice Activity Detection (VAD), Whisper STT with mock/local fallback, and natural interruptible speech synthesis.
- **🧠 Intelligent AI Brain**: OpenAI reasoning (`gpt-4o` / `gpt-4o-mini`) with multi-step tool execution, exponential backoff retry on transient errors, and strict input validation.
- **🛡️ Multi-Level Risk Security**: Every tool is classified by risk level (**Low / Medium / High**). Sensitive actions (such as WhatsApp calls) are intercepted and require mandatory user confirmation.
- **🎵 Native Apple Music Integration**: Full playback control, song, album, artist, and playlist search, volume adjustments, and live track metadata inspection via macOS AppleScript automation.
- **📲 Safe WhatsApp Calling**: Two-step contact-bound confirmation with a 30-second countdown timer, fuzzy contact disambiguation, and safety verification before any call initiates.
- **💾 Privacy-First Local Memory**: Persistent preferences, user facts, and task history stored in local SQLite (`data/memory.db`). No personal notes or transcripts ever leave your device without consent.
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

*(Alternatively, you can launch Prixy and enter your key in the visual **Settings** dialog — Prixy will securely store it in your encrypted **macOS Keychain** using `keyring`!)*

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

- **Wake with Voice**: Simply say **"Hey Prixy"** anytime!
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

## 📲 Safe WhatsApp Calling

Prixy strictly protects you against accidental or unauthorized calls:

1. You say: *"Call Rahul"*
2. Prixy analyzes your contacts (`data/contacts.json`).
3. If multiple Rahuls exist (e.g. Rahul Sharma vs Rahul Verma), Prixy asks for clarification.
4. Prixy pops up a **30-Second Confirmation Dialog**:  
   > *"I found Rahul Sharma (+14155552671). Should I initiate this call on WhatsApp?"*
5. Only when you click **"Call Now"** (or say *"Yes"*) will WhatsApp open and initiate the call.
6. If you click **"Cancel"** or the timer expires, the call is completely aborted.

---

## 🔒 Security & Privacy Features

- **No Plaintext Secrets**: API keys are saved directly into macOS Keychain via `keyring`.
- **Privacy Redaction Filter**: Sensitive tokens (`sk-...`) are automatically stripped from log files.
- **Zero Arbitrary Shell Execution**: The AI Brain cannot execute arbitrary bash or shell commands. It can only request strictly typed, predefined tools registered in the `ActionRegistry`.
- **Local Storage**: Memory, preferences, and contacts stay 100% on your device in SQLite.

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

# macOS Permissions & Setup Guide for Prixy

Prixy integrates deeply with macOS system features to deliver a hands-free personal voice assistant experience. Because macOS has strict security controls (TCC — Transparency, Consent, and Control), you need to grant a few permissions once.

---

## 1. Microphone Access 🎙️

Prixy needs microphone access for voice commands. Its ambient sound-activity wake trigger is experimental and does not reliably verify the spoken phrase; use the global hotkey or click the orb for predictable activation.

### How to Grant Permission:
1. When you first launch Prixy, macOS will show a system dialog:  
   > *"Prixy" (or "Terminal" / "Python") would like to access the microphone.*
2. Click **Allow**.
3. If you ever need to check or re-enable it manually:
   - Open **System Settings** → **Privacy & Security** → **Microphone**.
   - Make sure **Terminal**, **iTerm**, or **Prixy** is toggled **ON** (blue).

---

## 2. Accessibility Permissions ⌨️

Prixy provides a global activation hotkey (**`⌘ + Shift + Space`**) so you can invoke Prixy from any application without clicking on the window.

macOS requires **Accessibility** permission to register global hotkeys.

### How to Grant Permission:
1. Open **System Settings** → **Privacy & Security** → **Accessibility**.
2. Click the **`+`** button (you may need to authenticate with Touch ID or your password).
3. Select your terminal application (**Terminal.app**, **iTerm.app**, or **VS Code**) or `/usr/local/bin/python3`.
4. Toggle the switch to **ON**.

> **Note:** If Accessibility is not enabled, you can still click the floating orb. The ambient wake trigger is experimental.

---

## 3. Automation Permissions (Apple Events) 🎵📲

To control **Apple Music** playback and coordinate safe **WhatsApp** calling, Prixy sends scripted AppleEvents commands.

### How to Grant Permission:
1. Open **System Settings** → **Privacy & Security** → **Automation**.
2. Locate **Terminal** (or **Prixy**):
   - Under **Terminal**, ensure **Music** is checked **ON**.
   - Under **Terminal**, ensure **WhatsApp** is checked **ON**.

---

## 4. WhatsApp Safe Calling Setup 📲

WhatsApp does not have an open public API for automated voice calling. Prixy uses native URL schemes and OS automation combined with a **mandatory confirmation safety gate**.

### Adding Your Contacts:
Prixy looks up contacts in `data/contacts.json`. You can edit this file to add your friends, family, and colleagues:

```json
[
  {
    "name": "Your contact's name",
    "phone_number": "+<country code><number>",
    "label": "Mobile"
  }
]
```

The file starts empty. Prixy does not import contacts automatically from Apple Contacts.

### Safety Features:
- **Mandatory Confirmation**: Prixy will **never** dial a call without explicit confirmation. If you say *"Call Rahul"*, Prixy will ask *"Should I call Rahul Sharma on WhatsApp?"* and present a 30-second confirmation dialog.
- **Ambiguity Detection**: If you have two contacts named "Rahul" (e.g. Rahul Sharma and Rahul Verma), Prixy will detect the ambiguity and ask you which one you'd like to call.

---

## 5. OpenAI API Key Setup 🔑

Prixy uses OpenAI for AI conversational intelligence and tool routing.

You can set your key in either of two secure ways:

### Option A: Via the Settings Dialog in the GUI (Recommended)
1. Click the system tray icon (🔮) and select **Settings…**
2. Paste your OpenAI API key into the field.
3. Click **Save Settings**.
Prixy will store your key directly in the encrypted **macOS Keychain** using the OS `keyring` service.

### Option B: Via `.env` File
1. Copy the example configuration:
   ```bash
   cp .env.example .env
   ```
2. Open `.env` in any text editor and fill in your key:
   ```bash
   OPENAI_API_KEY=sk-proj-your-real-key-here
   ```


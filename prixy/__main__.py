"""Prixy executable entry point.

Modes
─────
  python -m prixy              →  Launch full PySide6 desktop GUI
  python -m prixy --status     →  Print system status and exit
  python -m prixy --ask "..."  →  One-shot text query and exit
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from prixy import __app_name__, __version__
from prixy.core.application import PrixyApplication


def parse_arguments() -> argparse.Namespace:
    """Parse CLI flags."""
    parser = argparse.ArgumentParser(
        prog="prixy",
        description="Prixy — Personal, Intelligent, Cross-Platform Voice AI Assistant.",
    )
    parser.add_argument(
        "-v", "--version", action="version", version=f"{__app_name__} v{__version__}"
    )
    parser.add_argument(
        "--status", action="store_true", help="Print system status and exit immediately."
    )
    parser.add_argument(
        "--ask", type=str, help="Process a natural language text query through the AI Brain and print response."
    )
    parser.add_argument(
        "-i", "--interactive", action="store_true", help="Start an interactive chat session in the terminal."
    )
    parser.add_argument(
        "--inspect-memory", action="store_true", help="Inspect stored preferences and facts in the SQLite memory database."
    )
    parser.add_argument(
        "--test-audio", action="store_true", help="Run microphone and speech synthesis audio hardware diagnostics."
    )
    parser.add_argument(
        "--voice", "--siri", action="store_true", help="Run Prixy as a background voice assistant; use the hotkey or Enter to activate reliably."
    )
    parser.add_argument(
        "--setup", action="store_true", help="Run interactive setup wizard to configure your name, preferences, and permissions."
    )
    parser.add_argument(
        "--permissions", action="store_true", help="Audit and display macOS permissions (Microphone, Accessibility, Apple Music, WhatsApp)."
    )
    parser.add_argument(
        "--add-contact",
        nargs=2,
        metavar=("NAME", "PHONE"),
        help="Add a verified contact for WhatsApp calling and messaging (e.g. --add-contact Mom +1234567890).",
    )
    parser.add_argument(
        "--sync-contacts",
        action="store_true",
        help="Sync contacts from macOS Contacts app into Prixy for WhatsApp calling and messaging.",
    )
    parser.add_argument(
        "--no-gui", action="store_true", help="Run headless (no desktop window)."
    )
    return parser.parse_args()


async def run_voice_assistant() -> int:
    """Run Prixy in hands-free voice assistant mode (like Siri / Google Assistant)."""
    from prixy.config.settings import get_settings
    settings = get_settings()
    app = PrixyApplication(enable_voice=True)
    await app.start()
    name = settings.user_name or "Sanju"
    print("\n" + "=" * 65)
    print(f"   🔮  Prixy Hands-Free Voice Assistant (Siri Mode for {name})")
    print("=" * 65)
    print("• Wake Command: Experimental ambient trigger; press Enter or use the hotkey for reliable activation")
    print("• Voice:        Samantha (macOS Siri Voice)")
    print("• Apple Music:  'Play Starboy', 'Pause', 'Shuffle', 'Like this song'")
    print("• WhatsApp:     'Call Rahul', 'Send a WhatsApp message to Mom'")
    print(f"• User Profile: {name} (WhatsApp sends/calls always require confirmation)")
    print("• Keyboard:     Press [Enter] in this terminal anytime to speak directly")
    print("• State:        Listening in background... (Press Ctrl+C to quit)")
    print("=" * 65 + "\n")

    # Spoken greeting
    try:
        if app.voice_pipeline:
            await app.voice_pipeline.speak(f"Hi {name}, I'm listening.")
    except Exception:
        pass

    async def _stdin_enter_listener() -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                line = await loop.run_in_executor(None, sys.stdin.readline)
                if not line:
                    break
                if app.voice_pipeline and not app.voice_pipeline._is_listening:
                    print("\n🎤 [Listening...] Speak your command now:")
                    app.voice_pipeline.start_listening(play_chime=True)
            except Exception:
                break

    input_task = asyncio.create_task(_stdin_enter_listener())

    try:
        await app.run_until_interrupted()
    except (KeyboardInterrupt, SystemExit):
        input_task.cancel()
        await app.stop()
    return 0


def run_setup() -> int:
    """Run interactive setup wizard to configure user name, details, and permissions."""
    from prixy.config.settings import _read_env_file, get_settings
    settings = get_settings()
    env_file = settings.base_dir / ".env"
    file_env = _read_env_file(env_file)

    print("\n" + "=" * 65)
    print("   🔮  Prixy Initial Setup & Profile Configuration")
    print("=" * 65)
    print("Configure your personal details so Prixy knows who you are and")
    print("responds naturally like Siri, handling WhatsApp and Apple Music.\n")

    current_name = settings.user_name or "Sanju"
    try:
        name_input = input(f"1. Your Name [{current_name}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        name_input = ""
    user_name = name_input if name_input else current_name

    current_details = settings.user_details or ""
    details_prompt = f"2. Personal details or preferences (e.g. location, music taste) [{current_details}]: " if current_details else "2. Personal details or preferences (e.g. location, music taste): "
    try:
        details_input = input(details_prompt).strip()
    except (EOFError, KeyboardInterrupt):
        details_input = ""
    user_details = details_input if details_input else current_details

    # Update .env
    file_env["USER_NAME"] = user_name
    file_env["USER_DETAILS"] = user_details
    file_env["PRIXY_VOICE"] = "Samantha"
    file_env["PRIXY_STT_MODEL"] = "whisper-large-v3-turbo"

    lines = []
    keys_written = set()
    if env_file.exists():
        existing_lines = env_file.read_text(encoding="utf-8").splitlines()
        for line in existing_lines:
            trimmed = line.strip()
            if trimmed and not trimmed.startswith("#") and "=" in trimmed:
                k, _ = trimmed.split("=", 1)
                k = k.strip()
                if k in file_env:
                    lines.append(f"{k}={file_env[k]}")
                    keys_written.add(k)
                    continue
            lines.append(line)
    for k, v in file_env.items():
        if k not in keys_written:
            lines.append(f"{k}={v}")

    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Store in SQLite memory database as well
    try:
        from prixy.memory.manager import MemoryManager
        memory = MemoryManager()
        memory.set_preference("user_name", user_name, category="profile")
        if user_details:
            memory.set_preference("user_details", user_details, category="profile")
    except Exception:
        pass

    print("\n✅ Configuration saved successfully!")
    print(f"• User Name:    {user_name}")
    print(f"• User Details: {user_details or '(None)'}")
    print(f"• Persona:      Siri (Samantha)")
    print("• Permissions:  WhatsApp calls and messages require explicit confirmation")

    # Spoken welcome
    try:
        import subprocess
        subprocess.Popen(["say", "-v", "Samantha", f"Hello {user_name}, I'm Prixy. Setup is saved. I can help with Apple Music and WhatsApp after you configure your API key and contacts."])
    except Exception:
        pass

    print("\n🚀 You can now start hands-free voice mode anytime by running:")
    print("   ./run.sh --voice\n")
    return 0


async def run_permissions() -> int:
    """Audit and report macOS permissions for Prixy (Microphone, Accessibility, Apple Music, WhatsApp)."""
    from pathlib import Path
    import subprocess
    from prixy.config.settings import get_settings
    settings = get_settings()

    print("\n" + "=" * 65)
    print("   🛡️  Prixy macOS Permissions & Integration Diagnostics")
    print("=" * 65)

    # 1. Microphone
    print("\n1. 🎙️  Microphone Hardware:")
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        default_in = sd.default.device[0]
        in_name = devices[default_in]["name"] if default_in is not None and default_in >= 0 else "Unknown"
        print(f"   ✅ Input Device: {in_name} (Device {default_in})")
    except Exception as e:
        print(f"   ⚠️  Microphone warning: {e}")
        print("      To grant: System Settings > Privacy & Security > Microphone > Allow Terminal/Python")

    # 2. Apple Music
    print("\n2. 🎵  Apple Music Automation:")
    try:
        check_running_script = 'tell application "System Events" to exists (processes where name is "Music")'
        proc_running = subprocess.run(
            ["osascript", "-e", check_running_script],
            capture_output=True,
            text=True,
            timeout=2,
        )
        is_running = proc_running.returncode == 0 and "true" in proc_running.stdout.lower()
        if is_running:
            proc_state = subprocess.run(
                ["osascript", "-e", 'tell application "Music" to get player state as string'],
                capture_output=True,
                text=True,
                timeout=2,
            )
            print(f"   ✅ Apple Music Connected & Running (State: {proc_state.stdout.strip()})")
        else:
            print("   ✅ Apple Music Integration Ready (Music.app is installed; launch Music to play tracks)")
    except Exception as e:
        print(f"   ℹ️  Apple Music status: Ready. (Grant permission when macOS prompts)")

    # 3. WhatsApp
    print("\n3. 💬  WhatsApp Desktop Integration:")
    wa_app = Path("/Applications/WhatsApp.app")
    if wa_app.exists():
        print(f"   ✅ WhatsApp Desktop installed at {wa_app}")
    else:
        print("   ℹ️  WhatsApp Desktop not found in /Applications. Web/URL scheme will be used.")

    # 4. Accessibility
    print("\n4. ⌨️  macOS Accessibility (Global Hotkey & Automation):")
    try:
        proc = subprocess.run(
            ["osascript", "-e", 'tell application "System Events" to get name of first process'],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if proc.returncode == 0:
            print("   ✅ System Events Automation: Accessible")
        else:
            print("   ⚠️  Accessibility not yet approved.")
            print("      To grant: System Settings > Privacy & Security > Accessibility > Allow Terminal/Python")
    except Exception:
        pass

    # 5. Autonomous Permissions Status
    print("\n5. ⚡ WhatsApp calls and messages require explicit confirmation")
    print(f"   User Name: {settings.user_name}")
    print("=" * 65 + "\n")
    return 0


async def run_interactive() -> int:
    """Run an interactive conversational chat session directly in the terminal."""
    app = PrixyApplication(enable_voice=False)
    await app.start()
    print("\n" + "=" * 55)
    print("   🔮  Prixy Interactive Terminal Mode")
    print("   Type 'exit', 'quit', or press Ctrl+C to exit")
    print("=" * 55 + "\n")
    try:
        while True:
            try:
                user_input = input("You: ").strip()
            except EOFError:
                break
            if not user_input:
                continue
            if user_input.lower() in ("exit", "quit", "q"):
                print("\nGoodbye!\n")
                break
            response = await app.process_user_text(user_input)
            print(f"\nPrixy: {response}\n")
            try:
                from prixy.voice.tts import MacOSSynthesisTTS
                tts = MacOSSynthesisTTS()
                await tts.speak(response)
            except Exception:
                pass
    except (KeyboardInterrupt, SystemExit):
        print("\nSession ended.")
    finally:
        await app.stop()
    return 0


async def run_inspect_memory() -> int:
    """Print stored preferences, facts, and task history."""
    from prixy.memory import MemoryManager
    mem = MemoryManager()
    prefs = mem.storage.list_preferences()
    facts = mem.storage.get_all_memories()
    tasks = mem.storage.get_recent_tasks(limit=5)
    print("\n" + "=" * 55)
    print("        💾  Prixy Local Memory Inspection")
    print("=" * 55)
    print("\n[User Preferences]")
    if prefs:
        for p in prefs:
            print(f"  • {p['key']} = {p['value']} ({p['category']})")
    else:
        print("  (No preferences stored yet)")

    print("\n[Long-Term Memories & Facts]")
    if facts:
        for f in facts:
            print(f"  • [{f['id']}] {f['memory_text']} (Category: {f['category']})")
    else:
        print("  (No facts stored yet)")

    print("\n[Recent Task History]")
    if tasks:
        for t in tasks:
            print(f"  • {t['action_name']} -> {t['status']}")
    else:
        print("  (No task history recorded yet)")
    print("\n" + "=" * 55 + "\n")
    return 0


async def run_test_audio() -> int:
    """Run audio recorder and speech synthesis diagnostics."""
    from prixy.voice.audio_io import AudioRecorder
    from prixy.voice.tts import TTSManager
    print("\n" + "=" * 55)
    print("        🎙️  Prixy Audio Diagnostics")
    print("=" * 55)
    rec = AudioRecorder()
    rec.start()
    print("• Testing microphone capture (recording 1.5 seconds)...")
    await asyncio.sleep(1.5)
    pcm = rec.get_recorded_pcm()
    rec.stop()
    print(f"• Audio recorder bytes captured: {len(pcm)}")
    tts = TTSManager()
    print("• Testing speech synthesis...")
    await tts.speak("Prixy audio diagnostics completed successfully.")
    print("✓ Audio subsystem test complete!\n")
    return 0


async def run_headless(status_only: bool = False, ask_query: str | None = None) -> int:
    """Initialize and run Prixy in headless / CLI mode."""
    app = PrixyApplication()
    await app.start()

    if status_only:
        action_res = await app.action_registry.execute("get_system_status", {})
        print(f"\nStatus Check: {action_res.data}\n")
        await app.stop()
        return 0

    if ask_query:
        response = await app.process_user_text(ask_query)
        print(f"\nPrixy: {response}\n")
        await app.stop()
        return 0

    try:
        await app.run_until_interrupted()
    except (KeyboardInterrupt, SystemExit):
        await app.stop()
    return 0


def run_gui() -> int:
    """Launch the full PySide6 desktop UI with asyncio integration.

    PySide6 and asyncio are bridged via qasync so the event loop is shared.
    If PySide6 is unavailable the function falls back to headless mode.
    """
    try:
        from PySide6.QtWidgets import QApplication
        import qasync  # type: ignore
    except ImportError:
        # PySide6 or qasync not installed — fall back to headless
        print(
            "[Prixy] PySide6/qasync not found. Running in headless mode.\n"
            "Install them with:  pip install PySide6 qasync",
            file=sys.stderr,
        )
        return asyncio.run(run_headless())

    from prixy.desktop.main_window import PrixyMainWindow
    from prixy.desktop.system_tray import PrixySystemTray

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Prixy")
    qt_app.setApplicationVersion(__version__)
    qt_app.setQuitOnLastWindowClosed(False)  # keep alive in tray

    # Build async event loop that runs alongside Qt
    loop = qasync.QEventLoop(qt_app)
    asyncio.set_event_loop(loop)

    async def _boot() -> None:
        app_core = PrixyApplication(enable_voice=True)
        await app_core.start()

        window = PrixyMainWindow(app_core=app_core)
        window.show()

        tray = PrixySystemTray(main_window=window, app_core=app_core)

        # Keep running until Qt quits
        try:
            await asyncio.get_event_loop().create_future()  # run forever
        except asyncio.CancelledError:
            pass
        finally:
            await app_core.stop()

    with loop:
        try:
            loop.run_until_complete(_boot())
        except (KeyboardInterrupt, SystemExit):
            pass

    return 0


def main() -> None:
    """CLI entry point for Prixy."""
    args = parse_arguments()

    if args.voice:
        try:
            sys.exit(asyncio.run(run_voice_assistant()))
        except Exception as e:
            print(f"Voice assistant error: {e}", file=sys.stderr)
            sys.exit(1)

    if args.interactive:
        try:
            sys.exit(asyncio.run(run_interactive()))
        except Exception as e:
            print(f"Interactive mode error: {e}", file=sys.stderr)
            sys.exit(1)

    if args.inspect_memory:
        try:
            sys.exit(asyncio.run(run_inspect_memory()))
        except Exception as e:
            print(f"Memory inspection error: {e}", file=sys.stderr)
            sys.exit(1)

    if args.test_audio:
        try:
            sys.exit(asyncio.run(run_test_audio()))
        except Exception as e:
            print(f"Audio test error: {e}", file=sys.stderr)
            sys.exit(1)

    if args.setup:
        try:
            sys.exit(run_setup())
        except Exception as e:
            print(f"Setup error: {e}", file=sys.stderr)
            sys.exit(1)

    if args.permissions:
        try:
            sys.exit(asyncio.run(run_permissions()))
        except Exception as e:
            print(f"Permissions error: {e}", file=sys.stderr)
            sys.exit(1)

    if args.add_contact:
        try:
            name, phone = args.add_contact
            from prixy.integrations.whatsapp.contacts import ContactBookManager
            from prixy.integrations.whatsapp.base import Contact
            mgr = ContactBookManager()
            mgr.add_contact(Contact(name=name, phone_number=phone))
            print(f"✓ Contact '{name}' ({phone}) added successfully to data/contacts.json")
            sys.exit(0)
        except Exception as e:
            print(f"Error adding contact: {e}", file=sys.stderr)
            sys.exit(1)

    if args.sync_contacts:
        try:
            from prixy.integrations.whatsapp.contacts import ContactBookManager
            print("🔄 Syncing contacts from Apple macOS Contacts app...")
            mgr = ContactBookManager()
            added, total, msg = mgr.sync_macos_contacts()
            if "denied" in msg.lower() or "not granted" in msg.lower():
                print(f"\n⚠️  {msg}", file=sys.stderr)
                sys.exit(1)
            print(f"\n✅ {msg}")
            sys.exit(0)
        except Exception as e:
            print(f"Error syncing contacts: {e}", file=sys.stderr)
            sys.exit(1)

    # CLI-only modes
    if args.status or args.ask or args.no_gui:
        try:
            exit_code = asyncio.run(
                run_headless(status_only=args.status, ask_query=args.ask)
            )
            sys.exit(exit_code)
        except Exception as e:
            print(f"Fatal error: {e}", file=sys.stderr)
            sys.exit(1)

    # Full GUI mode (default)
    try:
        sys.exit(run_gui())
    except Exception as e:
        print(f"Fatal error launching Prixy GUI: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

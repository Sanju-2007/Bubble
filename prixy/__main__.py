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
        "--voice", "--siri", action="store_true", help="Run Prixy as a hands-free background voice assistant (like Siri), activating on 'Hey Prixy'."
    )
    parser.add_argument(
        "--no-gui", action="store_true", help="Run headless (no desktop window)."
    )
    return parser.parse_args()


async def run_voice_assistant() -> int:
    """Run Prixy in hands-free voice assistant mode (like Siri / Google Assistant)."""
    app = PrixyApplication(enable_voice=True)
    await app.start()
    print("\n" + "=" * 65)
    print("   🔮  Prixy Hands-Free Voice Assistant (Siri / Google Mode)")
    print("=" * 65)
    print("• Wake Command: Say \"Hey Prixy\" to activate")
    print("• Hotkey:       ⌘ + Shift + Space")
    print("• Apple Music:  'Play Starboy', 'Pause', 'Shuffle', 'Like this song'")
    print("• WhatsApp:     'Call Rahul', 'Send a WhatsApp message to Mom'")
    print("• State:        Running silently in background... (Press Ctrl+C to quit)")
    print("=" * 65 + "\n")
    try:
        await app.run_until_interrupted()
    except (KeyboardInterrupt, SystemExit):
        await app.stop()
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

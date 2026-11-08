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
        "--no-gui", action="store_true", help="Run headless (no desktop window)."
    )
    return parser.parse_args()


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

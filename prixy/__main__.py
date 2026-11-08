"""Prixy executable entry point."""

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
    return parser.parse_args()


async def run_app(status_only: bool = False, ask_query: str | None = None) -> int:
    """Initialize and run Prixy application."""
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


def main() -> None:
    """CLI entry point for Prixy."""
    args = parse_arguments()
    try:
        exit_code = asyncio.run(run_app(status_only=args.status, ask_query=args.ask))
        sys.exit(exit_code)
    except Exception as e:
        print(f"Fatal error launching Prixy: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()


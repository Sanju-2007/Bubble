"""Global keyboard activation listener for Prixy.

Provides instant voice command activation from anywhere in macOS using a global hotkey
(e.g., <cmd>+<shift>+space).
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from prixy.config.settings import get_settings
from prixy.core.event_bus import Event, EventType, get_event_bus
from prixy.core.logging import get_logger

try:
    from pynput import keyboard  # type: ignore
    HAS_PYNPUT = True
except ImportError:
    HAS_PYNPUT = False

logger = get_logger("voice.hotkey")


class HotkeyListener:
    """Manages global keyboard shortcut listeners across applications."""

    def __init__(
        self,
        shortcut: Optional[str] = None,
        on_trigger: Optional[Callable[[], None]] = None,
    ) -> None:
        self.settings = get_settings()
        self.shortcut = shortcut or self.settings.activation_shortcut
        self.on_trigger = on_trigger
        self.event_bus = get_event_bus()

        self._hotkey_listener: Optional[keyboard.GlobalHotKeys] = None
        self._is_running = False

    def _on_activated(self) -> None:
        """Callback invoked when the shortcut combination is pressed."""
        logger.info(f"Global hotkey '{self.shortcut}' pressed! Activating voice listening.")
        # Publish event
        self.event_bus.publish(
            Event(
                event_type=EventType.LISTENING_STARTED,
                payload={"trigger": "global_hotkey", "shortcut": self.shortcut},
                source="hotkey",
            )
        )
        if self.on_trigger:
            try:
                self.on_trigger()
            except Exception as e:
                logger.error(f"Error in hotkey trigger callback: {e}")

    def start(self) -> bool:
        """Start listening for the global hotkey in a background thread."""
        if self._is_running:
            return True

        if not HAS_PYNPUT:
            logger.warning("pynput is not installed. Global hotkey disabled.")
            return False

        try:
            hotkey_map = {self.shortcut: self._on_activated}
            self._hotkey_listener = keyboard.GlobalHotKeys(hotkey_map)
            self._hotkey_listener.start()
            self._is_running = True
            logger.info(f"Global hotkey listener active: {self.shortcut}")
            return True
        except Exception as e:
            logger.warning(
                f"Could not register global hotkey ({e}). "
                "On macOS, grant Accessibility permissions to Terminal or Python in "
                "System Settings > Privacy & Security > Accessibility."
            )
            self._is_running = False
            return False

    def stop(self) -> None:
        """Stop listening for global hotkeys."""
        if not self._is_running:
            return

        if self._hotkey_listener:
            try:
                self._hotkey_listener.stop()
            except Exception as e:
                logger.warning(f"Error stopping hotkey listener: {e}")
            self._hotkey_listener = None

        self._is_running = False
        logger.info("Global hotkey listener stopped.")


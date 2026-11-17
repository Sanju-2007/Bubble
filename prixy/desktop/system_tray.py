"""System tray integration for Prixy.

Provides a persistent tray icon so the user can:
  • Show or hide the main window
  • Toggle microphone mute
  • Open Settings
  • Quit Prixy

The tray icon uses a simple 32×32 emoji label painted onto a QPixmap so
Prixy has a recognisable icon even without a bundled .icns file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    HAS_PYSIDE = True
except ImportError:  # pragma: no cover
    HAS_PYSIDE = False

    class QSystemTrayIcon:  # type: ignore
        pass


from prixy.core.event_bus import Event, EventType, get_event_bus
from prixy.core.logging import get_logger

if TYPE_CHECKING:
    from prixy.desktop.main_window import PrixyMainWindow

logger = get_logger("desktop.system_tray")


def _make_tray_pixmap(size: int = 32) -> "QPixmap":
    """Paint a 32×32 purple orb emoji as the tray icon."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    font = QFont()
    font.setPointSize(size - 8)
    painter.setFont(font)
    painter.drawText(0, 0, size, size, Qt.AlignmentFlag.AlignCenter, "🔮")
    painter.end()
    return pixmap


class PrixySystemTray(QSystemTrayIcon):  # type: ignore
    """System tray icon and contextual right-click menu for Prixy.

    Parameters
    ----------
    main_window : PrixyMainWindow
        Reference to the main desktop window (for show/hide).
    app_core : PrixyApplication | None
        Backend instance needed for clean shutdown.
    """

    def __init__(
        self,
        main_window: "PrixyMainWindow",
        app_core=None,  # type: ignore
        parent=None,
    ) -> None:
        if not HAS_PYSIDE:  # pragma: no cover
            return
        super().__init__(parent)

        self._main_window = main_window
        self._app_core = app_core
        self._muted = False
        self._shutdown_started = False
        self._event_bus = get_event_bus()

        # Icon
        self.setIcon(QIcon(_make_tray_pixmap()))
        self.setToolTip("Prixy — Personal AI Assistant")

        # Context menu
        self._menu = QMenu()
        self._build_menu()
        self.setContextMenu(self._menu)

        # Double-click on tray toggles window
        self.activated.connect(self._on_activated)

        self.show()
        logger.info("System tray icon active")

    # ── Menu construction ──────────────────────────────────────────────────

    def _build_menu(self) -> None:
        # Header (non-interactive label)
        label_action = self._menu.addAction("🔮  Prixy")
        label_action.setEnabled(False)
        self._menu.addSeparator()

        # Show / Hide
        self._toggle_action = self._menu.addAction("Hide Window")
        self._toggle_action.triggered.connect(self._toggle_window)

        # Mute microphone
        self._mute_action = self._menu.addAction("🎙️  Mute Microphone")
        self._mute_action.setCheckable(True)
        self._mute_action.triggered.connect(self._toggle_mute)

        self._menu.addSeparator()

        # Settings
        settings_action = self._menu.addAction("⚙️  Settings…")
        settings_action.triggered.connect(self._open_settings)

        self._menu.addSeparator()

        # Quit
        quit_action = self._menu.addAction("✕  Quit Prixy")
        quit_action.triggered.connect(self._quit)

    # ── Slots ──────────────────────────────────────────────────────────────

    def _on_activated(self, reason: "QSystemTrayIcon.ActivationReason") -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._toggle_window()

    def _toggle_window(self) -> None:
        if self._main_window.isVisible():
            self._main_window.hide()
            self._toggle_action.setText("Show Window")
        else:
            self._main_window.show()
            self._main_window.raise_()
            self._main_window.activateWindow()
            self._toggle_action.setText("Hide Window")

    def _toggle_mute(self, checked: bool) -> None:
        self._muted = checked
        icon = "🔇  Unmute Microphone" if checked else "🎙️  Mute Microphone"
        self._mute_action.setText(icon)

        self._event_bus.publish(
            Event(
                event_type=EventType.STATE_CHANGED,
                payload={"state": "muted" if checked else "idle", "source": "tray"},
                source="tray",
            )
        )

        # Pause/resume the voice pipeline
        if self._app_core:
            pipeline = getattr(self._app_core, "voice_pipeline", None)
            if pipeline:
                if checked:
                    pipeline.pause_wake_word()
                else:
                    pipeline.resume_wake_word()

        logger.info(f"Microphone {'muted' if checked else 'unmuted'} from tray")

    def _open_settings(self) -> None:
        from prixy.desktop.settings_panel import SettingsPanel

        panel = SettingsPanel(parent=self._main_window)
        panel.exec()

    def _quit(self) -> None:
        """Cleanly stop the backend and exit."""
        import asyncio

        if self._shutdown_started:
            return
        self._shutdown_started = True
        if not self._app_core:
            QApplication.quit()
            return
        try:
            asyncio.get_running_loop().create_task(self._shutdown_and_quit())
        except RuntimeError:
            logger.exception("No running asyncio loop; quitting without async backend cleanup.")
            QApplication.quit()

    async def _shutdown_and_quit(self) -> None:
        try:
            await self._app_core.stop()
        except Exception:
            logger.exception("Backend shutdown failed from the system tray.")
        finally:
            QApplication.quit()

    # ── Public API ─────────────────────────────────────────────────────────

    def notify(self, title: str, message: str, duration_ms: int = 3000) -> None:
        """Display a macOS / OS notification balloon from the tray icon."""
        if self.supportsMessages():
            self.showMessage(
                title,
                message,
                QSystemTrayIcon.MessageIcon.Information,
                duration_ms,
            )


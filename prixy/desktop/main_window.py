"""Prixy Main Window — the frameless, translucent, always-on-top desktop UI.

Layout (top → bottom)
─────────────────────
  Header:        [🔮 PRIXY]  [—  ×]        (drag handle + window controls)
  Orb:           Animated VoiceOrbWidget    (click = toggle listen)
  State label:   "Listening…" / "Thinking…" etc.
  Conversation:  Scrollable chat history    (bubbles: user right, Prixy left)
  Input bar:     QLineEdit  +  Send button  (text mode)
  Music card:    MusicCardWidget            (Apple Music controls)

EventBus wiring
───────────────
  STATE_CHANGED               → update orb state + status label
  SPEECH_TRANSCRIBED          → append user bubble
  LLM_RESPONSE_READY          → append Prixy bubble
  ACTION_CONFIRMATION_REQUIRED→ show ConfirmationDialog
  SYSTEM_NOTIFICATION         → flash a subtle status bar message
"""

from __future__ import annotations

import asyncio
from typing import Optional

try:
    from PySide6.QtCore import (
        QEasingCurve,
        QPoint,
        QPropertyAnimation,
        Qt,
        QThread,
        Signal,
        Slot,
    )
    from PySide6.QtGui import QFont, QMouseEvent
    from PySide6.QtWidgets import (
        QApplication,
        QDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )

    HAS_PYSIDE = True
except ImportError:  # pragma: no cover
    HAS_PYSIDE = False

    class QMainWindow:  # type: ignore
        pass


from prixy.core.event_bus import Event, EventType, get_event_bus
from prixy.core.logging import get_logger
from prixy.desktop.styles.theme import (
    ACCENT_CYAN,
    ACCENT_GREEN,
    ACCENT_PURPLE,
    ACCENT_RED,
    ACCENT_YELLOW,
    BG_CARD,
    BG_DARK,
    BORDER_SUBTLE,
    QSS_MAIN_WINDOW,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from prixy.desktop.widgets.music_card import MusicCardWidget
from prixy.desktop.widgets.orb import VoiceOrbWidget

logger = get_logger("desktop.main_window")

# ── State label text map ───────────────────────────────────────────────────────
_STATE_LABELS: dict[str, str] = {
    "idle":      "Tap the orb or press ⌘⇧Space to wake me",
    "listening": "Listening…",
    "thinking":  "Thinking…",
    "speaking":  "Speaking…",
    "error":     "Something went wrong — try again",
}

_STATE_COLORS: dict[str, str] = {
    "idle":      TEXT_MUTED,
    "listening": ACCENT_GREEN,
    "thinking":  ACCENT_PURPLE,
    "speaking":  ACCENT_CYAN,
    "error":     ACCENT_RED,
}


# ── Bridge: relay EventBus signals into the Qt main thread ────────────────────
class _EventRelay(QWidget if HAS_PYSIDE else object):  # type: ignore
    """Thin QObject that converts EventBus callbacks into Qt Signals.

    PySide6 Signals are always thread-safe; we use them to push data from the
    asyncio/background thread onto the GUI thread without locks.
    """

    if HAS_PYSIDE:
        state_changed = Signal(str)                     # new_state str
        transcription_ready = Signal(str)               # user text
        response_ready = Signal(str)                    # Prixy text
        confirmation_required = Signal(str, str, str)   # action_id, contact, description
        notification = Signal(str)                      # brief message

    def __init__(self) -> None:
        if not HAS_PYSIDE:
            return
        super().__init__()

    # ── handlers called from EventBus (may be on asyncio thread) ─────────

    def on_state_changed(self, event: Event) -> None:
        if HAS_PYSIDE:
            new_state: str = event.payload.get("state", "idle")
            self.state_changed.emit(new_state)

    def on_transcription(self, event: Event) -> None:
        if HAS_PYSIDE:
            text: str = event.payload.get("text", "")
            if text:
                self.transcription_ready.emit(text)

    def on_response_ready(self, event: Event) -> None:
        if HAS_PYSIDE:
            text: str = event.payload.get("text", "")
            if text:
                self.response_ready.emit(text)

    def on_confirmation_required(self, event: Event) -> None:
        if HAS_PYSIDE:
            action_id: str = event.payload.get("action", event.payload.get("action_id", ""))
            params = event.payload.get("params", {})
            contact: str = params.get("contact_name", event.payload.get("contact_name", ""))
            description: str = event.payload.get("prompt", event.payload.get("description", f"Confirm action: {action_id}"))
            self.confirmation_required.emit(action_id, contact, description)

    def on_notification(self, event: Event) -> None:
        if HAS_PYSIDE:
            msg: str = event.payload.get("message", "")
            if msg:
                self.notification.emit(msg)

    def on_error(self, event: Event) -> None:
        if HAS_PYSIDE:
            message = event.payload.get("error", "Prixy encountered an error.")
            self.notification.emit(str(message))


# ── Chat bubble ────────────────────────────────────────────────────────────────

def _make_bubble(text: str, is_user: bool) -> QWidget if HAS_PYSIDE else object:  # type: ignore
    """Create a rounded chat bubble widget."""
    if not HAS_PYSIDE:
        return None  # type: ignore

    container = QWidget()
    row = QHBoxLayout(container)
    row.setContentsMargins(8, 2, 8, 2)

    bubble = QLabel(text)
    bubble.setWordWrap(True)
    bubble.setMaximumWidth(340)

    if is_user:
        bubble.setStyleSheet(
            f"""
            QLabel {{
                background-color: {ACCENT_CYAN};
                color: #000;
                border-radius: 14px 14px 2px 14px;
                padding: 10px 14px;
                font-size: 14px;
            }}
            """
        )
        row.addStretch()
        row.addWidget(bubble)
    else:
        bubble.setStyleSheet(
            f"""
            QLabel {{
                background-color: {BG_CARD};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 14px 14px 14px 2px;
                padding: 10px 14px;
                font-size: 14px;
            }}
            """
        )
        row.addWidget(bubble)
        row.addStretch()

    return container


# ── Main Window ────────────────────────────────────────────────────────────────

class PrixyMainWindow(QMainWindow):  # type: ignore
    """Frameless, translucent always-on-top Prixy window.

    Parameters
    ----------
    app_core : PrixyApplication | None
        The running backend application.  When ``None``, UI still renders
        (useful for standalone UI development / testing).
    """

    def __init__(self, app_core=None, parent=None) -> None:  # type: ignore
        if not HAS_PYSIDE:  # pragma: no cover
            return
        super().__init__(parent)

        self._app_core = app_core
        self._drag_pos: Optional[QPoint] = None
        self._confirmation_dialog = None
        self._confirmation_closed_by_brain = False
        self._shutdown_started = False

        # ── Window flags ───────────────────────────────────────────────────
        self.setWindowTitle("Prixy")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(420)
        self.setMaximumWidth(480)
        self.setStyleSheet(QSS_MAIN_WINDOW)

        # ── Build UI ───────────────────────────────────────────────────────
        self._build_ui()

        # ── Wire EventBus via relay ────────────────────────────────────────
        self._relay = _EventRelay()
        self._relay.state_changed.connect(self._on_state_changed)
        self._relay.transcription_ready.connect(self._append_user_bubble)
        self._relay.response_ready.connect(self._append_prixy_bubble)
        self._relay.confirmation_required.connect(self._show_confirmation)
        self._relay.notification.connect(self._show_notification)

        self._subscriptions = [
            (EventType.STATE_CHANGED, self._relay.on_state_changed),
            (EventType.SPEECH_TRANSCRIBED, self._relay.on_transcription),
            (EventType.LLM_RESPONSE_READY, self._relay.on_response_ready),
            (EventType.ACTION_CONFIRMATION_REQUIRED, self._relay.on_confirmation_required),
            (EventType.ACTION_CONFIRMED, self._close_confirmation_from_voice),
            (EventType.ACTION_CANCELLED, self._close_confirmation_from_voice),
            (EventType.SYSTEM_NOTIFICATION, self._relay.on_notification),
            (EventType.ERROR_OCCURRED, self._relay.on_error),
        ]

        bus = get_event_bus()
        for evt_type, handler in self._subscriptions:
            bus.subscribe(evt_type, handler)

        logger.info("PrixyMainWindow initialised")

    def unsubscribe_event_listeners(self) -> None:
        """Unsubscribe all listeners from the global event bus."""
        bus = get_event_bus()
        for evt_type, handler in getattr(self, "_subscriptions", []):
            try:
                bus.unsubscribe(evt_type, handler)
            except Exception:
                pass
        self._subscriptions.clear()

    def closeEvent(self, event) -> None:
        """Release event bus subscriptions and stop widget timers upon window close."""
        self.unsubscribe_event_listeners()
        if hasattr(self, "_orb") and hasattr(self._orb, "_timer") and self._orb._timer.isActive():
            self._orb._timer.stop()
        super().closeEvent(event)

    # ══════════════════════════════════════════════════════════════════════
    #  UI construction
    # ══════════════════════════════════════════════════════════════════════

    def _build_ui(self) -> None:
        """Assemble all widgets into the window layout."""
        # Central container (gets the acrylic background from QSS)
        container = QWidget(self)
        container.setObjectName("CentralContainer")
        self.setCentralWidget(container)

        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_header())
        root_layout.addSpacing(8)
        root_layout.addWidget(self._build_orb_section(), alignment=Qt.AlignmentFlag.AlignHCenter)
        root_layout.addWidget(self._build_conversation_area())
        root_layout.addWidget(self._build_input_bar())
        root_layout.addSpacing(6)
        root_layout.addWidget(self._build_music_section())

    def _build_header(self) -> QWidget:
        """Header with logo, title, minimize and close buttons."""
        header = QWidget()
        header.setFixedHeight(52)
        header.setStyleSheet(
            f"""
            QWidget {{
                background-color: rgba(13, 17, 23, 0.6);
                border-top-left-radius: 20px;
                border-top-right-radius: 20px;
            }}
            """
        )
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 0, 10, 0)

        logo = QLabel("🔮")
        logo.setStyleSheet("font-size: 20px; background: transparent;")

        title = QLabel("PRIXY")
        title.setStyleSheet(
            f"""
            font-size: 16px;
            font-weight: 700;
            letter-spacing: 3px;
            color: {TEXT_PRIMARY};
            background: transparent;
            """
        )

        self._status_bar_label = QLabel("Ready")
        self._status_bar_label.setStyleSheet(
            f"font-size: 11px; color: {TEXT_MUTED}; background: transparent;"
        )

        min_btn = QPushButton("—")
        min_btn.setFixedSize(28, 28)
        min_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.07);
                color: {TEXT_SECONDARY};
                border: none;
                border-radius: 14px;
                font-size: 12px;
            }}
            QPushButton:hover {{ background-color: rgba(255,255,255,0.14); }}
            """
        )
        min_btn.clicked.connect(self.showMinimized)

        settings_btn = QPushButton("⚙")
        settings_btn.setFixedSize(28, 28)
        settings_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.07);
                color: {TEXT_SECONDARY};
                border: none;
                border-radius: 14px;
                font-size: 14px;
            }}
            QPushButton:hover {{ background-color: rgba(255,255,255,0.14); color: {TEXT_PRIMARY}; }}
            """
        )
        settings_btn.clicked.connect(self._open_settings)

        close_btn = QPushButton("×")
        close_btn.setFixedSize(28, 28)
        close_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(239, 68, 68, 0.15);
                color: {ACCENT_RED};
                border: none;
                border-radius: 14px;
                font-size: 16px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: rgba(239, 68, 68, 0.3); }}
            """
        )
        close_btn.clicked.connect(self._on_close)

        row.addWidget(logo)
        row.addSpacing(6)
        row.addWidget(title)
        row.addSpacing(10)
        row.addWidget(self._status_bar_label)
        row.addStretch()
        row.addWidget(settings_btn)
        row.addSpacing(4)
        row.addWidget(min_btn)
        row.addSpacing(4)
        row.addWidget(close_btn)

        return header

    def _build_orb_section(self) -> QWidget:
        """Voice orb + state label."""
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 10, 0, 6)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self._orb = VoiceOrbWidget()
        self._orb.clicked.connect(self._on_orb_clicked)
        layout.addWidget(self._orb, alignment=Qt.AlignmentFlag.AlignHCenter)

        self._state_label = QLabel(_STATE_LABELS["idle"])
        self._state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._state_label.setStyleSheet(
            f"font-size: 13px; color: {TEXT_MUTED};"
        )
        layout.addWidget(self._state_label)

        return section

    def _build_conversation_area(self) -> QScrollArea:
        """Scrollable chat history."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(220)
        scroll.setMaximumHeight(300)

        self._chat_container = QWidget()
        self._chat_layout = QVBoxLayout(self._chat_container)
        self._chat_layout.setContentsMargins(8, 8, 8, 8)
        self._chat_layout.setSpacing(6)
        self._chat_layout.addStretch()   # pushes bubbles to top

        scroll.setWidget(self._chat_container)
        self._scroll_area = scroll
        return scroll

    def _build_input_bar(self) -> QWidget:
        """Text input + send button at the bottom of the conversation area."""
        bar = QWidget()
        bar.setStyleSheet(
            f"""
            QWidget {{
                background-color: rgba(22, 27, 34, 0.0);
                border-top: 1px solid {BORDER_SUBTLE};
            }}
            """
        )
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(8)

        self._text_input = QLineEdit()
        self._text_input.setPlaceholderText("Type a message or use voice…")
        self._text_input.returnPressed.connect(self._on_text_submitted)

        send_btn = QPushButton("Send ↵")
        send_btn.setObjectName("PrimaryButton")
        send_btn.setFixedWidth(70)
        send_btn.clicked.connect(self._on_text_submitted)

        row.addWidget(self._text_input)
        row.addWidget(send_btn)
        return bar

    def _build_music_section(self) -> QWidget:
        """Apple Music card at the bottom."""
        wrapper = QWidget()
        wrapper.setStyleSheet(
            f"""
            QWidget {{
                background-color: rgba(13, 17, 23, 0.6);
                border-bottom-left-radius: 20px;
                border-bottom-right-radius: 20px;
                padding: 4px 8px 8px 8px;
            }}
            """
        )
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(10, 6, 10, 10)

        self._music_card = MusicCardWidget()
        layout.addWidget(self._music_card)
        return wrapper

    # ══════════════════════════════════════════════════════════════════════
    #  Slots — called on the Qt main thread (safe to touch widgets)
    # ══════════════════════════════════════════════════════════════════════

    @Slot(str)
    def _on_state_changed(self, state: str) -> None:
        label_text = _STATE_LABELS.get(state, state.capitalize())
        label_color = _STATE_COLORS.get(state, TEXT_MUTED)
        self._state_label.setText(label_text)
        self._state_label.setStyleSheet(
            f"font-size: 13px; color: {label_color};"
        )
        self._orb.set_state(state)

    @Slot(str)
    def _append_user_bubble(self, text: str) -> None:
        bubble = _make_bubble(text, is_user=True)
        # Insert before the trailing stretch (last item)
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, bubble)
        self._scroll_to_bottom()

    @Slot(str)
    def _append_prixy_bubble(self, text: str) -> None:
        bubble = _make_bubble(text, is_user=False)
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, bubble)
        self._scroll_to_bottom()

    @Slot(str, str, str)
    def _show_confirmation(self, action_id: str, contact: str, description: str) -> None:
        """Display the WhatsApp call confirmation modal."""
        from prixy.desktop.widgets.confirmation_dialog import ConfirmationDialog

        dialog = ConfirmationDialog(
            action_id=action_id,
            contact_name=contact,
            description=description,
            parent=self,
        )
        self._confirmation_dialog = dialog
        self._confirmation_closed_by_brain = False
        approved = dialog.exec() == QDialog.DialogCode.Accepted
        self._confirmation_dialog = None
        if self._app_core and not self._confirmation_closed_by_brain:
            answer = "yes" if approved else "no"
            try:
                loop = asyncio.get_event_loop()
                loop.call_soon_threadsafe(asyncio.ensure_future, self._process_text(answer))
            except Exception as exc:
                logger.warning(f"Could not submit confirmation response: {exc}")

    def _close_confirmation_from_voice(self, event: Event) -> None:
        """Close the modal when the user confirms or cancels by voice."""
        if event.source != "brain" or self._confirmation_dialog is None:
            return
        self._confirmation_closed_by_brain = True
        if event.event_type == EventType.ACTION_CONFIRMED:
            self._confirmation_dialog.accept()
        else:
            self._confirmation_dialog.reject()

    @Slot(str)
    def _show_notification(self, message: str) -> None:
        self._status_bar_label.setText(message)

    # ══════════════════════════════════════════════════════════════════════
    #  User interaction handlers
    # ══════════════════════════════════════════════════════════════════════

    def _open_settings(self) -> None:
        """Open the Prixy settings and diagnostics panel."""
        from prixy.desktop.settings_panel import SettingsPanel
        panel = SettingsPanel(parent=self)
        panel.exec()

    def _on_orb_clicked(self) -> None:
        """Toggle voice listening when user clicks the orb."""
        if not self._app_core:
            return
        pipeline = getattr(self._app_core, "voice_pipeline", None)
        if pipeline:
            # Fire-and-forget in the event loop if one is running
            try:
                loop = asyncio.get_event_loop()
                loop.call_soon_threadsafe(
                    asyncio.ensure_future,
                    pipeline.trigger_listen_once(),
                )
            except Exception as exc:
                logger.warning(f"Could not trigger voice pipeline: {exc}")

    def _on_text_submitted(self) -> None:
        """Send the typed text query to the AI Brain."""
        text = self._text_input.text().strip()
        if not text:
            return
        self._text_input.clear()
        self._append_user_bubble(text)

        if self._app_core:
            try:
                loop = asyncio.get_event_loop()
                loop.call_soon_threadsafe(
                    asyncio.ensure_future,
                    self._process_text(text),
                )
            except Exception as exc:
                logger.warning(f"Could not submit text to brain: {exc}")

    async def _process_text(self, text: str) -> None:
        """Async text processing — runs in background, response comes via event."""
        if self._app_core:
            await self._app_core.process_user_text(text)

    def _on_close(self) -> None:
        """Gracefully stop the backend before quitting."""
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
            logger.exception("Backend shutdown failed while closing the main window.")
        finally:
            QApplication.quit()

    def _scroll_to_bottom(self) -> None:
        """Auto-scroll conversation to the latest message."""
        bar = self._scroll_area.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ══════════════════════════════════════════════════════════════════════
    #  Window dragging (frameless window drag via mouse events)
    # ══════════════════════════════════════════════════════════════════════

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore
        if event.buttons() == Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore
        self._drag_pos = None


"""WhatsApp call confirmation dialog with countdown timer.

Whenever Prixy wants to initiate a WhatsApp call, the ActionRegistry fires
an ACTION_CONFIRMATION_REQUIRED event.  The main window catches this and
shows a ConfirmationDialog — a modal that:

  • Displays the contact name and action description
  • Shows a 30-second countdown (auto-cancels when it reaches zero)
  • Has a prominent green "Confirm" button and a red "Cancel" button
  • Emits the right EventBus event depending on the user's choice

This keeps the WhatsApp calling flow 100 % user-controlled.
"""

from __future__ import annotations

from typing import Optional

try:
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import (
        QDialog,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
    )

    HAS_PYSIDE = True
except ImportError:  # pragma: no cover
    HAS_PYSIDE = False

    class QDialog:  # type: ignore
        pass


from prixy.core.event_bus import Event, EventType, get_event_bus
from prixy.desktop.styles.theme import (
    ACCENT_CYAN,
    ACCENT_GREEN,
    ACCENT_RED,
    BG_CARD,
    BG_DARK,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
)

COUNTDOWN_SECONDS = 30


class ConfirmationDialog(QDialog):
    """Modal dialog requiring explicit user approval for high-risk actions.

    Usage::

        dialog = ConfirmationDialog(
            action_id="initiate_whatsapp_call",
            contact_name="Rahul",
            description="Call Rahul on WhatsApp?",
        )
        dialog.exec()          # blocks until user clicks or timer expires
    """

    def __init__(
        self,
        action_id: str,
        contact_name: str,
        description: str,
        parent: Optional[QDialog] = None,
    ) -> None:
        if not HAS_PYSIDE:  # pragma: no cover
            return
        super().__init__(parent)

        self._action_id = action_id
        self._contact_name = contact_name
        self._remaining = COUNTDOWN_SECONDS
        self._event_bus = get_event_bus()

        # ── Window chrome ──────────────────────────────────────────────────
        sending_message = action_id == "send_whatsapp_message"
        action_label = "WhatsApp Message" if sending_message else "WhatsApp Call"
        self.setWindowTitle(f"Prixy — Confirm {action_label}")
        self.setModal(True)
        self.setMinimumWidth(380)
        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: {BG_DARK};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 16px;
            }}
            QLabel {{
                color: {TEXT_PRIMARY};
                font-family: -apple-system, "SF Pro Text", "Segoe UI", sans-serif;
            }}
            """
        )

        # ── Layout ─────────────────────────────────────────────────────────
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(14)

        # WhatsApp icon header
        icon_label = QLabel(f"📲  {action_label}")
        icon_label.setStyleSheet(
            "font-size: 18px; font-weight: 700; color: #25D366;"
        )
        root.addWidget(icon_label)

        # Description
        desc_label = QLabel(description)
        desc_label.setWordWrap(True)
        desc_label.setStyleSheet(f"font-size: 15px; color: {TEXT_PRIMARY}; margin-top: 2px;")
        root.addWidget(desc_label)

        # Contact pill
        contact_pill = QLabel(f"👤  {contact_name}" if contact_name else "WhatsApp recipient")
        contact_pill.setStyleSheet(
            f"""
            background-color: {BG_CARD};
            border: 1px solid {BORDER_SUBTLE};
            border-radius: 8px;
            padding: 6px 12px;
            font-size: 14px;
            font-weight: 600;
            color: {ACCENT_CYAN};
            """
        )
        root.addWidget(contact_pill)

        # Countdown label
        self._countdown_label = QLabel(f"Auto-cancels in {self._remaining}s")
        self._countdown_label.setStyleSheet(
            f"font-size: 12px; color: {TEXT_MUTED}; margin-top: 2px;"
        )
        root.addWidget(self._countdown_label)

        # ── Buttons ────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self._cancel_btn = QPushButton("✕  Cancel")
        self._cancel_btn.setObjectName("DangerButton")
        self._cancel_btn.setMinimumHeight(40)
        self._cancel_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(239, 68, 68, 0.12);
                color: {ACCENT_RED};
                border: 1px solid rgba(239, 68, 68, 0.4);
                border-radius: 10px;
                font-size: 14px;
                font-weight: 600;
                padding: 0 18px;
            }}
            QPushButton:hover {{ background-color: rgba(239, 68, 68, 0.22); }}
            """
        )
        self._cancel_btn.clicked.connect(self._on_cancel)

        self._confirm_btn = QPushButton("✓  Send Now" if sending_message else "✓  Call Now")
        self._confirm_btn.setObjectName("PrimaryButton")
        self._confirm_btn.setMinimumHeight(40)
        self._confirm_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: #25D366;
                color: #000;
                border: none;
                border-radius: 10px;
                font-size: 14px;
                font-weight: 700;
                padding: 0 18px;
            }}
            QPushButton:hover {{ background-color: #22c55e; }}
            """
        )
        self._confirm_btn.clicked.connect(self._on_confirm)

        btn_row.addWidget(self._cancel_btn)
        btn_row.addWidget(self._confirm_btn)
        root.addLayout(btn_row)

        # ── Countdown Timer ────────────────────────────────────────────────
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ── Timer helpers ──────────────────────────────────────────────────────

    def _tick(self) -> None:
        self._remaining -= 1
        self._countdown_label.setText(f"Auto-cancels in {self._remaining}s")
        if self._remaining <= 0:
            self._on_cancel()

    def _stop_timer(self) -> None:
        if self._timer.isActive():
            self._timer.stop()

    # ── User response handlers ─────────────────────────────────────────────

    def _on_confirm(self) -> None:
        """User confirmed — emit ACTION_CONFIRMED and close."""
        self._stop_timer()
        self._event_bus.publish(
            Event(
                event_type=EventType.ACTION_CONFIRMED,
                payload={"action_id": self._action_id, "contact": self._contact_name},
                source="ui",
            )
        )
        self.accept()

    def _on_cancel(self) -> None:
        """User cancelled or timer expired — emit ACTION_CANCELLED and close."""
        self._stop_timer()
        self._event_bus.publish(
            Event(
                event_type=EventType.ACTION_CANCELLED,
                payload={
                    "action_id": self._action_id,
                    "reason": "user_cancelled" if self._remaining > 0 else "timeout",
                },
                source="ui",
            )
        )
        self.reject()


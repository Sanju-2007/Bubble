"""Animated, hardware-accelerated glowing voice orb widget using PySide6 QPainter."""

from __future__ import annotations

import math
from typing import Optional

try:
    from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
    from PySide6.QtGui import QBrush, QColor, QPainter, QRadialGradient
    from PySide6.QtWidgets import QWidget
    HAS_PYSIDE = True
except ImportError:
    HAS_PYSIDE = False
    # Minimal fallback stubs for headless unit test importing
    class QWidget:  # type: ignore
        pass

from prixy.desktop.styles.theme import (
    ACCENT_CYAN,
    ACCENT_GREEN,
    ACCENT_PURPLE,
    ACCENT_RED,
)


class VoiceOrbWidget(QWidget):
    """Interactive visual representation of Prixy's voice state."""

    clicked = Signal() if HAS_PYSIDE else None  # type: ignore

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        if not HAS_PYSIDE:
            return
        super().__init__(parent)
        self.setMinimumSize(QSize(120, 120))
        self.setMaximumSize(QSize(200, 200))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._state = "idle"
        self._pulse_phase: float = 0.0
        self._pulse_speed: float = 0.05
        self._base_radius: float = 38.0

        # Animation timer (30ms ~ 33 FPS for smooth performance without battery drain)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate_step)
        self._timer.start(30)

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, new_state: str) -> None:
        """Update orb state: 'idle', 'listening', 'thinking', 'speaking', 'error'."""
        self._state = new_state.lower()
        if self._state == "listening":
            self._pulse_speed = 0.12
        elif self._state == "thinking":
            self._pulse_speed = 0.08
        elif self._state == "speaking":
            self._pulse_speed = 0.15
        else:
            self._pulse_speed = 0.04
        self.update()

    def _animate_step(self) -> None:
        self._pulse_phase = (self._pulse_phase + self._pulse_speed) % (2 * math.pi)
        self.update()

    def _get_state_colors(self) -> tuple[QColor, QColor]:
        """Return (center_color, glow_color) based on state."""
        if self._state == "listening":
            return QColor(ACCENT_GREEN), QColor(16, 185, 129, 60)
        elif self._state == "thinking":
            return QColor(ACCENT_PURPLE), QColor(139, 92, 246, 60)
        elif self._state == "speaking":
            return QColor(ACCENT_CYAN), QColor(0, 229, 255, 90)
        elif self._state == "error":
            return QColor(ACCENT_RED), QColor(239, 68, 68, 60)
        # Default idle
        return QColor(ACCENT_CYAN), QColor(0, 229, 255, 45)

    def paintEvent(self, event: Any) -> None:
        if not HAS_PYSIDE:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()
        center = QPointF(width / 2.0, height / 2.0)

        center_color, glow_color = self._get_state_colors()
        pulse = math.sin(self._pulse_phase)

        # 1. Outer ambient glow ring
        outer_radius = self._base_radius + 18.0 + (pulse * 6.0)
        outer_gradient = QRadialGradient(center, outer_radius)
        outer_gradient.setColorAt(0.0, glow_color)
        outer_gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(outer_gradient))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(center, outer_radius, outer_radius)

        # 2. Middle energy halo
        mid_radius = self._base_radius + 6.0 + (pulse * 3.0)
        mid_gradient = QRadialGradient(center, mid_radius)
        mid_gradient.setColorAt(0.3, glow_color)
        mid_gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(mid_gradient))
        painter.drawEllipse(center, mid_radius, mid_radius)

        # 3. Inner solid energy sphere
        inner_radius = self._base_radius + (pulse * 1.5)
        inner_gradient = QRadialGradient(QPointF(center.x() - 6, center.y() - 6), inner_radius)
        inner_gradient.setColorAt(0.0, QColor(255, 255, 255, 230))
        inner_gradient.setColorAt(0.3, center_color)
        inner_gradient.setColorAt(1.0, center_color.darker(150))
        painter.setBrush(QBrush(inner_gradient))
        painter.drawEllipse(center, inner_radius, inner_radius)

    def mousePressEvent(self, event: Any) -> None:
        if self.clicked:
            self.clicked.emit()


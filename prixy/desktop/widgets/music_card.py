"""Apple Music controller card widget for Prixy."""

from __future__ import annotations

import asyncio
from typing import Optional

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
    )
    HAS_PYSIDE = True
except ImportError:
    HAS_PYSIDE = False
    class QFrame:  # type: ignore
        pass

from prixy.desktop.styles.theme import (
    ACCENT_CYAN,
    BG_CARD,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
)
from prixy.integrations.music.base import MusicAdapter, PlaybackState, TrackInfo
from prixy.integrations.music.macos_music import MacOSAppleMusicAdapter


class MusicCardWidget(QFrame):
    """Compact desktop card widget for controlling Apple Music playback."""

    def __init__(
        self,
        adapter: Optional[MusicAdapter] = None,
        parent: Optional[QFrame] = None,
    ) -> None:
        if not HAS_PYSIDE:
            return
        super().__init__(parent)
        self.adapter = adapter or MacOSAppleMusicAdapter()

        self.setStyleSheet(
            f"""
            QFrame {{
                background-color: {BG_CARD};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 14px;
                padding: 10px;
            }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Header: Track & Artist
        self.title_label = QLabel("Apple Music Standby")
        self.title_label.setStyleSheet(f"color: {TEXT_PRIMARY}; font-weight: 600; font-size: 13px;")

        self.artist_label = QLabel("No track playing")
        self.artist_label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")

        layout.addWidget(self.title_label)
        layout.addWidget(self.artist_label)

        # Controls row
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        self.prev_btn = QPushButton("⏮")
        self.prev_btn.setFixedWidth(40)
        self.prev_btn.clicked.connect(self._on_prev)

        self.play_pause_btn = QPushButton("▶")
        self.play_pause_btn.setFixedWidth(50)
        self.play_pause_btn.setStyleSheet(f"color: {ACCENT_CYAN}; font-weight: bold;")
        self.play_pause_btn.clicked.connect(self._on_play_pause)

        self.next_btn = QPushButton("⏭")
        self.next_btn.setFixedWidth(40)
        self.next_btn.clicked.connect(self._on_next)

        btn_layout.addWidget(self.prev_btn)
        btn_layout.addWidget(self.play_pause_btn)
        btn_layout.addWidget(self.next_btn)
        btn_layout.addStretch()

        layout.addLayout(btn_layout)

    def update_track(self, track: TrackInfo) -> None:
        """Update displayed track info."""
        if not HAS_PYSIDE:
            return
        if track.playback_state == PlaybackState.STOPPED:
            self.title_label.setText("Apple Music")
            self.artist_label.setText("Playback stopped")
            self.play_pause_btn.setText("▶")
        else:
            self.title_label.setText(track.title)
            self.artist_label.setText(f"{track.artist} — {track.album}")
            self.play_pause_btn.setText("⏸" if track.playback_state == PlaybackState.PLAYING else "▶")

    def _on_play_pause(self) -> None:
        asyncio.create_task(self._toggle())

    async def _toggle(self) -> None:
        await self.adapter.toggle_play_pause()
        track = await self.adapter.get_current_track()
        if track:
            self.update_track(track)

    def _on_next(self) -> None:
        asyncio.create_task(self._next())

    async def _next(self) -> None:
        await self.adapter.next_track()
        track = await self.adapter.get_current_track()
        if track:
            self.update_track(track)

    def _on_prev(self) -> None:
        asyncio.create_task(self._prev())

    async def _prev(self) -> None:
        await self.adapter.previous_track()
        track = await self.adapter.get_current_track()
        if track:
            self.update_track(track)


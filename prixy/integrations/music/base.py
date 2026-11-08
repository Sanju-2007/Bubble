"""Abstract interface and data models for Music integration in Prixy."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional


class PlaybackState(str, Enum):
    """Current state of media playback."""

    STOPPED = "stopped"
    PLAYING = "playing"
    PAUSED = "paused"
    UNKNOWN = "unknown"


@dataclass
class TrackInfo:
    """Metadata describing the currently active or queried track."""

    title: str = "Unknown Title"
    artist: str = "Unknown Artist"
    album: str = "Unknown Album"
    duration_seconds: float = 0.0
    position_seconds: float = 0.0
    playback_state: PlaybackState = PlaybackState.UNKNOWN
    volume: int = 50

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "duration": round(self.duration_seconds, 1),
            "position": round(self.position_seconds, 1),
            "state": self.playback_state.value,
            "volume": self.volume,
        }

    def summary(self) -> str:
        if self.playback_state == PlaybackState.STOPPED:
            return "Music is currently stopped."
        return f"Currently {self.playback_state.value}: \"{self.title}\" by {self.artist} (Album: {self.album})."


class MusicAdapter(ABC):
    """Abstract interface for operating-system and streaming music providers."""

    @abstractmethod
    async def play(self) -> bool:
        """Start or resume music playback."""
        pass

    @abstractmethod
    async def pause(self) -> bool:
        """Pause playback."""
        pass

    @abstractmethod
    async def toggle_play_pause(self) -> bool:
        """Toggle between play and pause."""
        pass

    @abstractmethod
    async def next_track(self) -> bool:
        """Skip to the next song."""
        pass

    @abstractmethod
    async def previous_track(self) -> bool:
        """Return to the previous song or beginning of track."""
        pass

    @abstractmethod
    async def set_volume(self, volume: int) -> bool:
        """Set playback volume (0 to 100)."""
        pass

    @abstractmethod
    async def get_current_track(self) -> Optional[TrackInfo]:
        """Query metadata of the currently playing track."""
        pass

    @abstractmethod
    async def play_track(self, query: str) -> bool:
        """Search and play a song by title or keywords."""
        pass

    @abstractmethod
    async def play_artist(self, artist_name: str) -> bool:
        """Play tracks by a specific artist."""
        pass

    @abstractmethod
    async def play_playlist(self, playlist_name: str) -> bool:
        """Play a specific user playlist."""
        pass

    @abstractmethod
    async def like_current_track(self) -> bool:
        """Mark the currently playing track as Loved/Liked and add to Library."""
        pass

    @abstractmethod
    async def set_playback_mode(self, shuffle: Optional[bool] = None, repeat: Optional[str] = None) -> bool:
        """Set shuffle (True/False) and repeat ('all', 'one', 'off')."""
        pass


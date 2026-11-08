"""Apple Music integration package for Prixy."""

from prixy.integrations.music.actions import (
    GetNowPlayingAction,
    LikeMusicAction,
    MusicControlAction,
    PlayMusicAction,
    SetMusicPlaybackModeAction,
)
from prixy.integrations.music.base import MusicAdapter, PlaybackState, TrackInfo
from prixy.integrations.music.macos_music import MacOSAppleMusicAdapter

__all__ = [
    "PlaybackState",
    "TrackInfo",
    "MusicAdapter",
    "MacOSAppleMusicAdapter",
    "PlayMusicAction",
    "MusicControlAction",
    "GetNowPlayingAction",
    "LikeMusicAction",
    "SetMusicPlaybackModeAction",
]


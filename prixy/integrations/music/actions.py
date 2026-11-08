"""Apple Music action tools for Prixy's Action Registry and AI Brain."""

from __future__ import annotations

from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.core.logging import get_logger
from prixy.integrations.music.base import MusicAdapter
from prixy.integrations.music.macos_music import MacOSAppleMusicAdapter

logger = get_logger("integrations.music.actions")


class PlayMusicAction(BaseAction):
    """Play a song, artist, album, or playlist on Apple Music."""

    name = "play_music"
    description = "Play music, search for a song, artist, or playlist on Apple Music."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, adapter: Optional[MusicAdapter] = None) -> None:
        self.adapter = adapter or MacOSAppleMusicAdapter()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Song title, artist name, or playlist to search and play.",
                },
                "category": {
                    "type": "string",
                    "enum": ["track", "artist", "playlist", "any"],
                    "description": "Category of music request.",
                },
            },
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        query = params.get("query", "").strip()
        category = params.get("category", "any")

        try:
            if not query:
                # Resume playback
                if not await self.adapter.play():
                    return ActionResult.fail(error="Apple Music could not resume playback.", message="I couldn't start Apple Music playback.")
                track = await self.adapter.get_current_track()
                return ActionResult.ok(
                    data=track.to_dict() if track else {},
                    message="Resumed Apple Music playback.",
                )

            if category == "playlist":
                success = await self.adapter.play_playlist(query)
                if not success:
                    return ActionResult.fail(error=f"Could not find or play playlist '{query}'.")
                return ActionResult.ok(data={"playlist": query}, message=f"Playing playlist '{query}' on Apple Music.")

            if category == "artist":
                if not await self.adapter.play_artist(query):
                    return ActionResult.fail(error=f"Could not play music by '{query}'.")
                return ActionResult.ok(data={"artist": query}, message=f"Playing music by {query} on Apple Music.")

            # Default query search
            if not await self.adapter.play_track(query):
                return ActionResult.fail(error=f"Could not find or play '{query}' in Apple Music.")
            track = await self.adapter.get_current_track()
            return ActionResult.ok(
                data=track.to_dict() if track else {"query": query},
                message=f"Playing '{query}' on Apple Music.",
            )
        except Exception as e:
            logger.error(f"Failed to play music on Apple Music: {e}")
            return ActionResult.fail(error=f"Apple Music error: {e}")


class MusicControlAction(BaseAction):
    """Control playback state: pause, resume, skip, and volume."""

    name = "control_music"
    description = "Control Apple Music playback: pause, resume, skip to next song, previous song, or adjust volume."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, adapter: Optional[MusicAdapter] = None) -> None:
        self.adapter = adapter or MacOSAppleMusicAdapter()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "enum": ["pause", "resume", "play", "toggle", "next", "previous", "set_volume"],
                    "description": "Playback control command.",
                },
                "volume": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "Target volume level (0-100) if command is 'set_volume'.",
                },
            },
            "required": ["command"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        cmd = params["command"].lower()

        try:
            if cmd in ("pause", "stop"):
                if not await self.adapter.pause():
                    return ActionResult.fail(error="Apple Music could not pause playback.")
                return ActionResult.ok(message="Music paused.")
            elif cmd in ("resume", "play"):
                if not await self.adapter.play():
                    return ActionResult.fail(error="Apple Music could not resume playback.")
                return ActionResult.ok(message="Music resumed.")
            elif cmd == "toggle":
                if not await self.adapter.toggle_play_pause():
                    return ActionResult.fail(error="Apple Music could not toggle playback.")
                return ActionResult.ok(message="Playback toggled.")
            elif cmd in ("next", "skip"):
                if not await self.adapter.next_track():
                    return ActionResult.fail(error="Apple Music could not skip to the next track.")
                track = await self.adapter.get_current_track()
                return ActionResult.ok(data=track.to_dict() if track else {}, message="Skipped to next track.")
            elif cmd in ("previous", "prev", "back"):
                if not await self.adapter.previous_track():
                    return ActionResult.fail(error="Apple Music could not return to the previous track.")
                track = await self.adapter.get_current_track()
                return ActionResult.ok(data=track.to_dict() if track else {}, message="Returned to previous track.")
            elif cmd == "set_volume":
                vol = params.get("volume", 50)
                if not await self.adapter.set_volume(vol):
                    return ActionResult.fail(error="Apple Music could not change the volume.")
                return ActionResult.ok(data={"volume": vol}, message=f"Apple Music volume set to {vol}%.")

            return ActionResult.fail(error=f"Unsupported music command: '{cmd}'")
        except Exception as e:
            logger.error(f"Error controlling Apple Music ({cmd}): {e}")
            return ActionResult.fail(error=f"Apple Music control error: {e}")


class GetNowPlayingAction(BaseAction):
    """Retrieve metadata of currently playing track."""

    name = "get_now_playing"
    description = "Get information about the currently playing song on Apple Music."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, adapter: Optional[MusicAdapter] = None) -> None:
        self.adapter = adapter or MacOSAppleMusicAdapter()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        try:
            track = await self.adapter.get_current_track()
            if not track:
                return ActionResult.ok(data={}, message="No music is currently playing.")
            return ActionResult.ok(data=track.to_dict(), message=track.summary())
        except Exception as e:
            logger.error(f"Error fetching current Apple Music track: {e}")
            return ActionResult.fail(error=f"Could not retrieve track info: {e}")


class LikeMusicAction(BaseAction):
    """Mark the currently playing song as Loved / Liked on Apple Music."""

    name = "like_music"
    description = "Love or like the currently playing song on Apple Music, saving it to favorites."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, adapter: Optional[MusicAdapter] = None) -> None:
        self.adapter = adapter or MacOSAppleMusicAdapter()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        try:
            success = await self.adapter.like_current_track()
            track = await self.adapter.get_current_track()
            name = f"'{track.title}'" if track and track.title != "Unknown Title" else "the current song"
            if success:
                return ActionResult.ok(message=f"Marked {name} as Loved in Apple Music.")
            return ActionResult.fail(error="Could not mark track as Loved. Ensure a track is playing.")
        except Exception as e:
            return ActionResult.fail(error=f"Error liking song: {e}")


class SetMusicPlaybackModeAction(BaseAction):
    """Configure shuffle or repeat modes in Apple Music."""

    name = "set_music_mode"
    description = "Control shuffle (on/off) and repeat (all/one/off) modes in Apple Music."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def __init__(self, adapter: Optional[MusicAdapter] = None) -> None:
        self.adapter = adapter or MacOSAppleMusicAdapter()

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "shuffle": {
                    "type": "boolean",
                    "description": "True to enable shuffle, False to disable.",
                },
                "repeat": {
                    "type": "string",
                    "enum": ["all", "one", "off"],
                    "description": "Repeat mode: 'all' to repeat queue, 'one' to repeat current track, 'off' to disable repeat.",
                },
            },
            "required": [],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        shuffle = params.get("shuffle")
        repeat = params.get("repeat")

        try:
            success = await self.adapter.set_playback_mode(shuffle=shuffle, repeat=repeat)
            msg_parts = []
            if shuffle is not None:
                msg_parts.append(f"shuffle {'on' if shuffle else 'off'}")
            if repeat is not None:
                msg_parts.append(f"repeat {repeat}")
            status_str = " and ".join(msg_parts) or "mode updated"
            if success:
                return ActionResult.ok(message=f"Apple Music {status_str}.")
            return ActionResult.fail(error="Failed to update playback mode.")
        except Exception as e:
            return ActionResult.fail(error=f"Error setting playback mode: {e}")


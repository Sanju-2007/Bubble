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
                await self.adapter.play()
                track = await self.adapter.get_current_track()
                return ActionResult.ok(
                    data=track.to_dict() if track else {},
                    message="Resumed Apple Music playback.",
                )

            if category == "playlist":
                success = await self.adapter.play_playlist(query)
                msg = f"Playing playlist '{query}' on Apple Music." if success else f"Could not find playlist '{query}'."
                return ActionResult.ok(data={"playlist": query}, message=msg)

            if category == "artist":
                await self.adapter.play_artist(query)
                return ActionResult.ok(data={"artist": query}, message=f"Playing music by {query} on Apple Music.")

            # Default query search
            await self.adapter.play_track(query)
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
                await self.adapter.pause()
                return ActionResult.ok(message="Music paused.")
            elif cmd in ("resume", "play"):
                await self.adapter.play()
                return ActionResult.ok(message="Music resumed.")
            elif cmd == "toggle":
                await self.adapter.toggle_play_pause()
                return ActionResult.ok(message="Playback toggled.")
            elif cmd in ("next", "skip"):
                await self.adapter.next_track()
                track = await self.adapter.get_current_track()
                return ActionResult.ok(data=track.to_dict() if track else {}, message="Skipped to next track.")
            elif cmd in ("previous", "prev", "back"):
                await self.adapter.previous_track()
                track = await self.adapter.get_current_track()
                return ActionResult.ok(data=track.to_dict() if track else {}, message="Returned to previous track.")
            elif cmd == "set_volume":
                vol = params.get("volume", 50)
                await self.adapter.set_volume(vol)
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


"""Apple Music macOS automation adapter using AppleScript and Music.app scripting definitions."""

from __future__ import annotations

import asyncio
import platform
from typing import Optional

from prixy.core.logging import get_logger
from prixy.integrations.music.base import MusicAdapter, PlaybackState, TrackInfo

logger = get_logger("integrations.music.macos")


class MacOSAppleMusicAdapter(MusicAdapter):
    """Controls Apple Music (Music.app) on macOS via native AppleScript."""

    def __init__(self, mock_mode: bool = False) -> None:
        self.mock_mode = mock_mode or platform.system() != "Darwin"
        self._mock_track: TrackInfo = TrackInfo(
            title="Starboy",
            artist="The Weeknd",
            album="Starboy",
            duration_seconds=230.0,
            position_seconds=45.0,
            playback_state=PlaybackState.PLAYING,
            volume=75,
        )

        if self.mock_mode:
            logger.info("MacOSAppleMusicAdapter operating in mock mode (non-macOS or test environment).")

    async def _run_applescript(self, script: str) -> str:
        """Execute an AppleScript string asynchronously."""
        if self.mock_mode:
            return ""

        try:
            proc = await asyncio.create_subprocess_exec(
                "osascript",
                "-e",
                script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=8.0)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                logger.warning("Apple Music AppleScript timed out after 8 seconds.")
                return ""
            if proc.returncode != 0:
                err_text = stderr.decode("utf-8").strip()
                logger.warning(f"AppleScript error (code {proc.returncode}): {err_text}")
                return ""
            return stdout.decode("utf-8").strip()
        except Exception as e:
            logger.error(f"Failed to execute AppleScript: {e}")
            return ""

    async def play(self) -> bool:
        if self.mock_mode:
            self._mock_track.playback_state = PlaybackState.PLAYING
            return True
        script = 'tell application "Music"\nactivate\nplay\nreturn "ok"\nend tell'
        return await self._run_applescript(script) == "ok"

    async def pause(self) -> bool:
        if self.mock_mode:
            self._mock_track.playback_state = PlaybackState.PAUSED
            return True
        script = 'tell application "Music"\nif not running then\nreturn "ok"\nend if\npause\nreturn "ok"\nend tell'
        return await self._run_applescript(script) == "ok"

    async def toggle_play_pause(self) -> bool:
        if self.mock_mode:
            if self._mock_track.playback_state == PlaybackState.PLAYING:
                self._mock_track.playback_state = PlaybackState.PAUSED
            else:
                self._mock_track.playback_state = PlaybackState.PLAYING
            return True
        script = 'tell application "Music"\nplaypause\nreturn "ok"\nend tell'
        return await self._run_applescript(script) == "ok"

    async def next_track(self) -> bool:
        if self.mock_mode:
            self._mock_track.title = "Next Song"
            return True
        script = 'tell application "Music"\nnext track\nreturn "ok"\nend tell'
        return await self._run_applescript(script) == "ok"

    async def previous_track(self) -> bool:
        if self.mock_mode:
            self._mock_track.title = "Previous Song"
            return True
        script = 'tell application "Music"\nprevious track\nreturn "ok"\nend tell'
        return await self._run_applescript(script) == "ok"

    async def set_volume(self, volume: int) -> bool:
        clamped = max(0, min(100, volume))
        if self.mock_mode:
            self._mock_track.volume = clamped
            return True
        script = f'tell application "Music"\nset sound volume to {clamped}\nreturn "ok"\nend tell'
        return await self._run_applescript(script) == "ok"

    async def get_current_track(self) -> Optional[TrackInfo]:
        if self.mock_mode:
            return self._mock_track

        script = """
        tell application "Music"
            if not running then
                return "not_running"
            end if
            set pState to player state as string
            if pState is "stopped" then
                return "stopped"
            end if
            try
                set tName to name of current track
                set tArtist to artist of current track
                set tAlbum to album of current track
                set tDuration to duration of current track
                set tPos to player position
                set curVol to sound volume
                return tName & "|||" & tArtist & "|||" & tAlbum & "|||" & tDuration & "|||" & tPos & "|||" & pState & "|||" & curVol
            on error
                return "stopped"
            end try
        end tell
        """
        output = await self._run_applescript(script)
        if not output or output in ("stopped", "not_running"):
            return TrackInfo(playback_state=PlaybackState.STOPPED)

        parts = output.split("|||")
        if len(parts) >= 7:
            state_str = parts[5].lower()
            state = PlaybackState.PLAYING if "playing" in state_str else PlaybackState.PAUSED
            try:
                duration = float(parts[3])
                position = float(parts[4])
                vol = int(parts[6])
            except ValueError:
                duration, position, vol = 0.0, 0.0, 50

            return TrackInfo(
                title=parts[0],
                artist=parts[1],
                album=parts[2],
                duration_seconds=duration,
                position_seconds=position,
                playback_state=state,
                volume=vol,
            )
        return TrackInfo(playback_state=PlaybackState.STOPPED)

    async def play_playlist(self, playlist_name: str) -> bool:
        if self.mock_mode:
            self._mock_track.album = playlist_name
            self._mock_track.playback_state = PlaybackState.PLAYING
            return True

        # Escape quotes in playlist name
        safe_name = playlist_name.replace('\\', '\\\\').replace('"', '\\"')
        script = f"""
        tell application "Music"
            try
                play playlist "{safe_name}"
                return "ok"
            on error
                return "fail"
            end try
        end tell
        """
        res = await self._run_applescript(script)
        return res == "ok"

    async def play_artist(self, artist_name: str) -> bool:
        return await self.play_track(artist_name)

    async def play_track(self, query: str) -> bool:
        if self.mock_mode:
            self._mock_track.title = query
            self._mock_track.playback_state = PlaybackState.PLAYING
            return True

        safe_query = query.replace('\\', '\\\\').replace('"', '\\"')
        script = f"""
        tell application "Music"
            try
                set foundTracks to (search playlist "Library" for "{safe_query}")
                if (count of foundTracks) > 0 then
                    play (item 1 of foundTracks)
                    return "ok"
                else
                    return "not_found"
                end if
            on error
                return "fail"
            end try
        end tell
        """
        res = await self._run_applescript(script)
        if res == "ok":
            return True
        if res == "fail":
            return False

        # Opening a catalog search page does not prove that a result was
        # selected or playback began. Return failure so the assistant doesn't
        # claim success for a search-only fallback.
        return False

    async def like_current_track(self) -> bool:
        """Mark the currently playing track as Loved in Apple Music."""
        if self.mock_mode:
            logger.info("[MOCK] Current track marked as loved.")
            return True

        script = """
        tell application "Music"
            try
                set loved of current track to true
                return "ok"
            on error
                return "fail"
            end try
        end tell
        """
        res = await self._run_applescript(script)
        return res == "ok"

    async def set_playback_mode(self, shuffle: Optional[bool] = None, repeat: Optional[str] = None) -> bool:
        """Control shuffle and repeat states in Apple Music."""
        if self.mock_mode:
            logger.info(f"[MOCK] Playback mode set: shuffle={shuffle}, repeat={repeat}")
            return True

        commands: list[str] = []
        if shuffle is not None:
            shuf_val = "true" if shuffle else "false"
            commands.append(f"set shuffle enabled to {shuf_val}")

        if repeat is not None:
            rep_lower = repeat.lower()
            if rep_lower in ("one", "single", "track"):
                commands.append("set song repeat to one")
            elif rep_lower in ("all", "on", "yes", "playlist"):
                commands.append("set song repeat to all")
            elif rep_lower in ("off", "none", "no"):
                commands.append("set song repeat to off")

        if not commands:
            return True

        joined_cmds = "\n            ".join(commands)
        script = f"""
        tell application "Music"
            try
                {joined_cmds}
                return "ok"
            on error
                return "fail"
            end try
        end tell
        """
        res = await self._run_applescript(script)
        return res == "ok"


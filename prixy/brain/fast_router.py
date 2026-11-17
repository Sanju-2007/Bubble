"""Fast intent pre-router for Prixy.

Provides sub-millisecond deterministic intent matching for frequent media, system,
and messaging commands (e.g., "pause", "resume", "next song", "what's playing",
"call [contact]", "play [song]"). When matched, executes actions directly through
the ActionRegistry and synthesizes natural responses without waiting for an LLM
round-trip.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult
from prixy.actions.registry import ActionRegistry
from prixy.core.logging import get_logger

logger = get_logger("brain.fast_router")


@dataclass
class FastMatch:
    """Represents a matched direct action with parameters and response formatting."""

    action_name: str
    params: dict[str, Any]
    success_response: Optional[str] = None
    failure_response: Optional[str] = None


class FastIntentRouter:
    """Fast-path deterministic rule router for voice and text commands."""

    def __init__(self, action_registry: ActionRegistry) -> None:
        self.registry = action_registry

    def _valid(self, match: Optional[FastMatch]) -> Optional[FastMatch]:
        """Return match only if the action is currently registered."""
        if match and self.registry.get(match.action_name) is not None:
            return match
        return None

    def match(self, text: str) -> Optional[FastMatch]:
        """Attempt to match a user query to a deterministic action.

        Returns FastMatch if a clear deterministic pattern is found, else None.
        """
        raw = text.strip()
        if not raw:
            return None

        # Clean punctuation and lowercase
        normalized = raw.lower().strip(" .!?,")

        # Strip wake phrases / assistant prefixes (e.g. "hey prixy, ", "prixy, ", "hey siri, ")
        stripped_prefix = re.sub(
            r"^(?:(?:hey|hi|hello|ok|okay)\s+)?(?:prixy|siri|assistant)[,\s]*",
            "",
            normalized,
        ).strip(" .!?,")

        # If user just spoke the wake phrase alone (e.g. "Hey Prixy", "Prixy")
        if not stripped_prefix and normalized in {
            "hey prixy",
            "prixy",
            "hi prixy",
            "hello prixy",
            "ok prixy",
            "okay prixy",
            "hey siri",
            "siri",
        }:
            return self._valid(FastMatch(
                action_name="speak_text",
                params={"text": "I'm listening."},
                success_response="I'm listening.",
            ))

        if stripped_prefix:
            normalized = stripped_prefix

        # ── 1. Music Playback State Controls ──────────────────────────────
        if normalized in {
            "pause",
            "pause music",
            "pause the music",
            "stop the music",
            "stop music",
            "stop",
            "freeze music",
            "hold music",
        }:
            return self._valid(FastMatch(
                action_name="control_music",
                params={"command": "pause"},
                success_response="Music paused.",
                failure_response="I couldn't pause Apple Music.",
            ))

        if normalized in {
            "resume",
            "resume music",
            "resume the music",
            "unpause",
            "unpause music",
            "continue music",
            "play music",
            "start music",
            "play",
        }:
            return self._valid(FastMatch(
                action_name="control_music",
                params={"command": "resume"},
                success_response="Music resumed.",
                failure_response="I couldn't resume Apple Music playback.",
            ))

        if normalized in {
            "next",
            "next song",
            "next track",
            "skip",
            "skip song",
            "skip this song",
            "skip track",
        }:
            return self._valid(FastMatch(
                action_name="control_music",
                params={"command": "next"},
                success_response="Skipping to next track.",
                failure_response="I couldn't skip to the next track.",
            ))

        if normalized in {
            "previous",
            "previous song",
            "previous track",
            "prev song",
            "prev track",
            "last song",
            "go back",
            "back song",
        }:
            return self._valid(FastMatch(
                action_name="control_music",
                params={"command": "previous"},
                success_response="Going back to previous track.",
                failure_response="I couldn't go back to the previous track.",
            ))

        # ── 2. Track Info & Like ──────────────────────────────────────────
        if normalized in {
            "what's playing",
            "whats playing",
            "what is playing",
            "what song is this",
            "whats this song",
            "what's this song",
            "what is this song",
            "current song",
            "current track",
            "now playing",
        }:
            return self._valid(FastMatch(
                action_name="get_now_playing",
                params={},
                success_response=None,  # Dynamic from track info
            ))

        if normalized in {
            "like this song",
            "like this track",
            "love this song",
            "love this track",
            "favorite this song",
            "thumbs up",
        }:
            return self._valid(FastMatch(
                action_name="like_music",
                params={},
                success_response="Loved this track in Apple Music.",
                failure_response="I couldn't favorite this track.",
            ))

        # ── 3. Modes (Shuffle / Repeat) ───────────────────────────────────
        if normalized in {"shuffle on", "turn on shuffle", "shuffle music", "enable shuffle"}:
            return self._valid(FastMatch(
                action_name="set_music_mode",
                params={"mode": "shuffle", "state": True},
                success_response="Shuffle turned on.",
            ))

        if normalized in {"shuffle off", "turn off shuffle", "disable shuffle"}:
            return self._valid(FastMatch(
                action_name="set_music_mode",
                params={"mode": "shuffle", "state": False},
                success_response="Shuffle turned off.",
            ))

        if normalized in {"repeat on", "turn on repeat", "enable repeat"}:
            return self._valid(FastMatch(
                action_name="set_music_mode",
                params={"mode": "repeat", "state": True},
                success_response="Repeat turned on.",
            ))

        if normalized in {"repeat off", "turn off repeat", "disable repeat"}:
            return self._valid(FastMatch(
                action_name="set_music_mode",
                params={"mode": "repeat", "state": False},
                success_response="Repeat turned off.",
            ))

        # ── 4. Volume Controls ────────────────────────────────────────────
        if normalized in {"mute", "mute music", "mute the music", "silence music"}:
            return self._valid(FastMatch(
                action_name="control_music",
                params={"command": "set_volume", "volume": 0},
                success_response="Music muted.",
            ))

        # ── 5. System Status ──────────────────────────────────────────────
        if normalized in {
            "system status",
            "status",
            "status check",
            "how are you",
            "are you running",
            "prixy status",
        }:
            return self._valid(FastMatch(
                action_name="get_system_status",
                params={},
            ))

        # ── 6. WhatsApp Controls ──────────────────────────────────────────
        if normalized in {"open whatsapp", "launch whatsapp", "show whatsapp"}:
            return self._valid(FastMatch(
                action_name="open_whatsapp_chat",
                params={},
                success_response="Opening WhatsApp.",
            ))

        if normalized in {
            "hang up",
            "end call",
            "end the call",
            "disconnect call",
            "hang up call",
            "stop call",
        }:
            return self._valid(FastMatch(
                action_name="end_whatsapp_call",
                params={},
                success_response="Ended WhatsApp call.",
                failure_response="Could not verify that the WhatsApp call ended.",
            ))

        # ── 7. Call Contact (Requires Confirmation) ───────────────────────
        call_match = re.match(
            r"^(?:please\s+)?call\s+(?P<contact>[A-Za-z0-9\s]+?)(?:\s+on\s+whatsapp)?$",
            normalized,
        )
        if call_match:
            contact = call_match.group("contact").strip()
            # Avoid matching conversational phrases
            if contact and not any(
                contact.startswith(w) for w in ("me ", "it ", "back ", "out ", "off ")
            ):
                return self._valid(FastMatch(
                    action_name="initiate_whatsapp_call",
                    params={"contact_name": contact},
                ))

        # ── 7a. Send WhatsApp Message ─────────────────────────────────────
        msg_match = re.match(
            r"^(?:please\s+)?(?:send\s+(?:a\s+)?(?:whatsapp\s+)?message\s+to|message|text)\s+(?P<contact>[A-Za-z0-9\s]+?)(?:\s+on\s+whatsapp)?\s+(?:saying|that|with)\s+(?P<message>.+)$",
            normalized,
        )
        if msg_match:
            contact = msg_match.group("contact").strip()
            msg = msg_match.group("message").strip()
            if contact and msg:
                return self._valid(FastMatch(
                    action_name="send_whatsapp_message",
                    params={"contact_name": contact, "message": msg},
                ))

        # ── 7b. Contacts Sync ─────────────────────────────────────────────
        if normalized in {
            "sync contacts",
            "sync my contacts",
            "import contacts",
            "import my contacts",
            "refresh contacts",
            "refresh my contacts",
            "sync address book",
        }:
            return self._valid(FastMatch(
                action_name="sync_contacts",
                params={},
            ))

        # ── 8. Apple Reminders ────────────────────────────────────────────
        if normalized in {
            "show reminders",
            "show my reminders",
            "list reminders",
            "what are my reminders",
            "my reminders",
            "get reminders",
        }:
            return self._valid(FastMatch(
                action_name="list_reminders",
                params={},
            ))

        remind_match = re.match(
            r"^(?:please\s+)?remind\s+me\s+to\s+(?P<task>.+)$",
            raw.strip(" .!?,"),
            re.IGNORECASE,
        )
        if remind_match:
            task = remind_match.group("task").strip()
            if len(task) >= 2:
                return self._valid(FastMatch(
                    action_name="create_reminder",
                    params={"title": task},
                ))

        # ── 9. Play Specific Track or Playlist ────────────────────────────
        # Skip conversational questions like "what do you play", "how to play", etc.
        is_question = raw.endswith("?") or any(
            normalized.startswith(q) for q in ("how ", "why ", "what ", "where ", "who ", "when ", "can you ", "could you ")
        )
        if not is_question:
            play_match = re.match(
                r"^(?:please\s+)?play\s+(?:the\s+(?:song|track)\s+)?(?P<query>.+)$",
                normalized,
            )
            if play_match:
                query = play_match.group("query").strip()
                if query in {"music", "the music", "something", "some music", "a song", "songs"}:
                    return self._valid(FastMatch(
                        action_name="control_music",
                        params={"command": "resume"},
                        success_response="Music resumed.",
                    ))
                if query.startswith("playlist "):
                    playlist_name = query[len("playlist ") :].strip()
                    return self._valid(FastMatch(
                        action_name="play_music",
                        params={"query": playlist_name, "category": "playlist"},
                        success_response=f"Playing playlist '{playlist_name}' on Apple Music.",
                    ))
                if query.startswith("artist ") or query.startswith("by "):
                    artist_name = re.sub(r"^(?:artist|by)\s+", "", query).strip()
                    return self._valid(FastMatch(
                        action_name="play_music",
                        params={"query": artist_name, "category": "artist"},
                        success_response=f"Playing music by {artist_name} on Apple Music.",
                    ))
                if len(query) >= 2:
                    return self._valid(FastMatch(
                        action_name="play_music",
                        params={"query": query, "category": "track"},
                        success_response=f"Playing '{query}' on Apple Music.",
                    ))

        # No fast match; fall through to the LLM reasoning loop
        return None

    async def execute_fast_intent(
        self, match: FastMatch, context: ActionContext
    ) -> ActionResult:
        """Execute a matched fast action and return the formatted ActionResult."""
        logger.info(f"Fast intent matched: '{match.action_name}' with args {match.params}")
        result = await self.registry.execute(match.action_name, match.params, context)

        # Format specialized response messages if the action succeeded
        if result.success and not result.requires_confirmation:
            if match.action_name == "get_now_playing":
                data = result.data or {}
                title = data.get("title", "")
                artist = data.get("artist", "")
                state = data.get("playback_state", "stopped")
                if title and artist:
                    msg = f"Now playing {title} by {artist}."
                elif title:
                    msg = f"Now playing {title}."
                elif state == "paused":
                    msg = "Apple Music is currently paused."
                else:
                    msg = "Nothing is currently playing on Apple Music."
                result.message = msg
            elif match.success_response:
                result.message = match.success_response

        elif not result.success and match.failure_response:
            result.message = match.failure_response

        return result

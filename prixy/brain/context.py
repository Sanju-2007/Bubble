"""Dialogue context and message history manager for Prixy."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from prixy.brain.prompt_templates import get_system_prompt
from prixy.core.logging import get_logger

logger = get_logger("brain.context")


class MessageRole(str, Enum):
    """Roles in OpenAI Chat Completion format."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class ChatMessage:
    """A single message within the conversation history."""

    role: MessageRole | str
    content: Optional[str] = None
    tool_call_id: Optional[str] = None
    name: Optional[str] = None
    tool_calls: Optional[list[dict[str, Any]]] = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dict formatted for the OpenAI Chat Completions API."""
        msg: dict[str, Any] = {
            "role": self.role.value if isinstance(self.role, MessageRole) else str(self.role)
        }
        if self.content is not None:
            msg["content"] = self.content
        if self.tool_call_id is not None:
            msg["tool_call_id"] = self.tool_call_id
        if self.name is not None:
            msg["name"] = self.name
        if self.tool_calls is not None:
            msg["tool_calls"] = self.tool_calls
        return msg


class DialogueContext:
    """Maintains recent conversational history with sliding-window truncation."""

    def __init__(self, system_prompt: Optional[str] = None, max_turns: int = 10) -> None:
        self.system_prompt = system_prompt or get_system_prompt()
        self.max_turns = max_turns
        self._history: list[ChatMessage] = []

    def clear(self) -> None:
        """Clear all conversation history."""
        self._history.clear()
        logger.info("Dialogue history cleared.")

    def set_system_prompt(self, new_prompt: str) -> None:
        """Update system instructions."""
        self.system_prompt = new_prompt

    def add_user_message(self, text: str) -> None:
        """Append a user utterance."""
        self._history.append(ChatMessage(role=MessageRole.USER, content=text))
        self._prune()

    def add_assistant_message(
        self,
        content: Optional[str],
        tool_calls: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        """Append an assistant response or tool call request."""
        self._history.append(
            ChatMessage(role=MessageRole.ASSISTANT, content=content, tool_calls=tool_calls)
        )
        self._prune()

    def add_tool_result(self, tool_call_id: str, name: str, result_content: str) -> None:
        """Append the output of a tool execution."""
        self._history.append(
            ChatMessage(
                role=MessageRole.TOOL,
                name=name,
                tool_call_id=tool_call_id,
                content=result_content,
            )
        )
        self._prune()

    def _prune(self) -> None:
        """Keep the conversation history within the configured turn limit."""
        # Calculate maximum messages to retain (each turn can be user + assistant + tools)
        max_messages = self.max_turns * 3
        if len(self._history) > max_messages:
            excess = len(self._history) - max_messages
            self._history = self._history[excess:]

    def get_messages_for_api(self) -> list[dict[str, Any]]:
        """Return the complete message payload ready for OpenAI Chat Completions."""
        messages = [{"role": "system", "content": self.system_prompt}]
        for msg in self._history:
            messages.append(msg.to_dict())
        return messages

    @property
    def turn_count(self) -> int:
        """Count how many user queries have occurred in current session."""
        return sum(1 for m in self._history if m.role == MessageRole.USER)


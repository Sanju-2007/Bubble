"""OpenAI Chat Completions and reasoning client for Prixy."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from prixy.config.settings import get_settings
from prixy.core.logging import get_logger

try:
    from openai import AsyncOpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

logger = get_logger("brain.llm_client")


@dataclass
class LLMResponse:
    """Standardized response from an LLM call."""

    content: Optional[str] = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str = "stop"
    has_tool_calls: bool = False

    def __post_init__(self) -> None:
        self.has_tool_calls = len(self.tool_calls) > 0


class BaseLLMClient(ABC):
    """Abstract interface for LLM completion providers."""

    @abstractmethod
    async def generate_response(
        self,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> LLMResponse:
        """Generate response from conversational history and available tools."""
        pass


class OpenAILLMClient(BaseLLMClient):
    """OpenAI implementation using the official AsyncOpenAI SDK."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key or settings.openai_api_key
        self.model = model or settings.openai_model_chat
        self._client: Optional[AsyncOpenAI] = None

        if self.api_key and HAS_OPENAI:
            self._client = AsyncOpenAI(api_key=self.api_key)

    async def generate_response(
        self,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> LLMResponse:
        if not self._client:
            raise RuntimeError("OpenAI client is not configured or missing API key.")

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.7,
        }
        if tools and len(tools) > 0:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        logger.info(f"Submitting query to OpenAI ({self.model}) with {len(messages)} messages and {len(tools or [])} tools...")
        try:
            response = await self._client.chat.completions.create(**kwargs)
            choice = response.choices[0]
            message = choice.message

            tool_calls_data: list[dict[str, Any]] = []
            if message.tool_calls:
                for tc in message.tool_calls:
                    tool_calls_data.append(
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                    )
                logger.info(f"OpenAI requested {len(tool_calls_data)} tool call(s): {[tc['function']['name'] for tc in tool_calls_data]}")

            return LLMResponse(
                content=message.content,
                tool_calls=tool_calls_data,
                finish_reason=choice.finish_reason or "stop",
            )
        except Exception as e:
            logger.error(f"OpenAI API completion error: {e}")
            raise


class MockLLMClient(BaseLLMClient):
    """Deterministic mock LLM for testing and offline development."""

    def __init__(self, default_response: str = "I am Prixy, your personal AI assistant.") -> None:
        self.default_response = default_response
        self._queued_responses: list[LLMResponse] = []

    def queue_response(self, response: LLMResponse) -> None:
        """Queue a specific response for the next turn."""
        self._queued_responses.append(response)

    def queue_text(self, text: str) -> None:
        """Queue a plain text response."""
        self.queue_response(LLMResponse(content=text))

    def queue_tool_call(self, name: str, arguments: dict[str, Any], call_id: str = "call_123") -> None:
        """Queue a tool call response."""
        self.queue_response(
            LLMResponse(
                content=None,
                tool_calls=[
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(arguments),
                        },
                    }
                ],
                finish_reason="tool_calls",
            )
        )

    async def generate_response(
        self,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> LLMResponse:
        if self._queued_responses:
            return self._queued_responses.pop(0)

        # If previous message was a tool result, synthesize an answer incorporating the tool output
        if messages and messages[-1].get("role") == "tool":
            tool_content = messages[-1].get("content", "{}")
            return LLMResponse(content=f"System report received: {tool_content}. All systems are operating normally.")

        # Check last user query
        last_user = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
        logger.info(f"MockLLM generating response for query: \"{last_user}\"")

        if "status" in last_user.lower() and tools:
            # Auto-dispatch get_system_status tool if available
            return LLMResponse(
                content=None,
                tool_calls=[
                    {
                        "id": "mock_call_status",
                        "type": "function",
                        "function": {
                            "name": "get_system_status",
                            "arguments": json.dumps({}),
                        },
                    }
                ],
                finish_reason="tool_calls",
            )

        return LLMResponse(content=f"{self.default_response} (Responding to: '{last_user}')")

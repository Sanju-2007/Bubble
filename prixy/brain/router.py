"""Brain Coordinator and Tool Routing Engine for Prixy.

Orchestrates user intent interpretation, OpenAI tool execution, multi-turn dialogue,
and the safety confirmation state machine.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from prixy.actions.base import ActionContext, ActionResult
from prixy.actions.registry import ActionRegistry, get_action_registry
from prixy.brain.context import DialogueContext
from prixy.brain.llm_client import BaseLLMClient, MockLLMClient, OpenAILLMClient
from prixy.config.settings import get_settings
from prixy.core.event_bus import Event, EventBus, EventType, get_event_bus
from prixy.core.logging import get_logger
from prixy.voice.pipeline import VoicePipeline

logger = get_logger("brain.router")

AFFIRMATIVE_RESPONSES = {"yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "go ahead", "do it", "please"}
NEGATIVE_RESPONSES = {"no", "nope", "cancel", "stop", "never mind", "nevermind", "don't", "abort"}


@dataclass
class PendingConfirmation:
    """Stores context for an action paused awaiting explicit user approval."""

    action_name: str
    params: dict[str, Any]
    tool_call_id: str
    prompt: str


class BrainCoordinator:
    """Coordinates conversational AI reasoning, tool dispatch, and confirmation states."""

    def __init__(
        self,
        llm_client: Optional[BaseLLMClient] = None,
        context: Optional[DialogueContext] = None,
        action_registry: Optional[ActionRegistry] = None,
        event_bus: Optional[EventBus] = None,
        voice_pipeline: Optional[VoicePipeline] = None,
    ) -> None:
        settings = get_settings()
        self.event_bus = event_bus or get_event_bus()
        self.action_registry = action_registry or get_action_registry()
        self.context = context or DialogueContext()
        self.voice_pipeline = voice_pipeline

        if llm_client:
            self.llm_client = llm_client
        elif settings.openai_api_key:
            self.llm_client = OpenAILLMClient(
                api_key=settings.openai_api_key, model=settings.openai_model_chat
            )
        else:
            logger.warning("No OpenAI API key found for Brain. Defaulting to MockLLMClient.")
            self.llm_client = MockLLMClient()

        self._pending_confirmation: Optional[PendingConfirmation] = None

        # Subscribe to speech transcribed events from VoicePipeline
        self.event_bus.subscribe(EventType.SPEECH_TRANSCRIBED, self._handle_speech_transcribed)

    async def _handle_speech_transcribed(self, event: Event) -> None:
        """Handle incoming speech recognized by the voice pipeline."""
        transcript = event.get("text")
        if transcript:
            await self.process_query(transcript)

    async def process_query(self, user_query: str) -> str:
        """Process a natural language user query through the AI reasoning loop."""
        query_clean = user_query.strip()
        logger.info(f"Processing query: \"{query_clean}\"")

        # 1. Check if we are waiting for user confirmation on a sensitive action
        if self._pending_confirmation:
            return await self._handle_pending_confirmation(query_clean)

        # 2. Append user utterance to conversation context
        self.context.add_user_message(query_clean)
        self.event_bus.publish(
            Event(
                event_type=EventType.THINKING_STARTED,
                payload={"query": query_clean},
                source="brain",
            )
        )

        # 3. Reasoning & Tool Loop
        return await self._run_reasoning_loop()

    async def _handle_pending_confirmation(self, user_response: str) -> str:
        """Evaluate user response against pending high-risk action confirmation."""
        pending = self._pending_confirmation
        assert pending is not None

        normalized = user_response.lower().strip().strip(".!?,")
        logger.info(f"Evaluating confirmation response: '{normalized}' for action '{pending.action_name}'")

        if any(aff in normalized for aff in AFFIRMATIVE_RESPONSES):
            # User confirmed! Execute action with confirmed_by_user=True
            self._pending_confirmation = None
            self.event_bus.publish(
                Event(
                    event_type=EventType.ACTION_CONFIRMED,
                    payload={"action": pending.action_name, "params": pending.params},
                    source="brain",
                )
            )

            action_ctx = ActionContext(confirmed_by_user=True)
            result = await self.action_registry.execute(pending.action_name, pending.params, action_ctx)

            # Record tool result in dialogue context
            result_str = json.dumps(result.data or {"status": result.message})
            self.context.add_tool_result(pending.tool_call_id, pending.action_name, result_str)

            # Re-query LLM so it acknowledges the confirmed action naturally
            return await self._run_reasoning_loop()

        elif any(neg in normalized for neg in NEGATIVE_RESPONSES):
            # User declined or cancelled
            self._pending_confirmation = None
            self.event_bus.publish(
                Event(
                    event_type=EventType.ACTION_CANCELLED,
                    payload={"action": pending.action_name},
                    source="brain",
                )
            )

            cancellation_msg = f"Cancelled {pending.action_name}. I will not proceed."
            self.context.add_tool_result(
                pending.tool_call_id, pending.action_name, json.dumps({"status": "cancelled_by_user"})
            )
            await self._respond_to_user(cancellation_msg)
            return cancellation_msg

        else:
            # Ambiguous response - ask again
            clarification = f"I need a clear yes or no. {pending.prompt}"
            await self._respond_to_user(clarification)
            return clarification

    async def _run_reasoning_loop(self, max_depth: int = 3) -> str:
        """Run the LLM completion and tool calling cycle."""
        for _ in range(max_depth):
            messages = self.context.get_messages_for_api()
            tools = self.action_registry.get_openai_tools()

            try:
                response = await self.llm_client.generate_response(messages, tools=tools)
            except Exception as e:
                logger.error(f"Error communicating with LLM provider: {e}")
                err_msg = "I'm having trouble connecting right now. Please check your network or API key."
                await self._respond_to_user(err_msg)
                return err_msg

            # Handle direct text response
            if response.content and not response.has_tool_calls:
                self.context.add_assistant_message(response.content)
                await self._respond_to_user(response.content)
                return response.content

            # Handle tool calls
            if response.has_tool_calls:
                # Add assistant message with tool calls to history
                self.context.add_assistant_message(
                    content=response.content, tool_calls=response.tool_calls
                )

                for tc in response.tool_calls:
                    fn_name = tc["function"]["name"]
                    call_id = tc["id"]
                    try:
                        args = json.loads(tc["function"]["arguments"])
                    except Exception:
                        args = {}

                    logger.info(f"Executing tool call: '{fn_name}' with args {args}")
                    result = await self.action_registry.execute(fn_name, args, ActionContext())

                    # If confirmation is required, intercept execution and wait for user reply
                    if result.requires_confirmation:
                        prompt = result.confirmation_prompt or f"Should I proceed with {fn_name}?"
                        self._pending_confirmation = PendingConfirmation(
                            action_name=fn_name,
                            params=args,
                            tool_call_id=call_id,
                            prompt=prompt,
                        )
                        await self._respond_to_user(prompt)
                        return prompt

                    # Tool executed immediately (e.g. low-risk query)
                    result_payload = result.data if result.success else {"error": result.error}
                    self.context.add_tool_result(
                        tool_call_id=call_id,
                        name=fn_name,
                        result_content=json.dumps(result_payload),
                    )

                # Loop back to let the LLM generate a natural response incorporating tool results
                continue

        fallback = "Task completed."
        await self._respond_to_user(fallback)
        return fallback

    async def _respond_to_user(self, text: str) -> None:
        """Broadcast the final text response and speak it if voice is connected."""
        logger.info(f"Prixy response: \"{text}\"")

        self.event_bus.publish(
            Event(
                event_type=EventType.LLM_RESPONSE_READY,
                payload={"text": text},
                source="brain",
            )
        )

        if self.voice_pipeline:
            await self.voice_pipeline.speak(text)

        # If waiting on user confirmation in voice mode, immediately listen for their answer (Yes/No)
        if self._pending_confirmation and self.voice_pipeline:
            self.voice_pipeline.start_listening(play_chime=False)

        self.event_bus.publish(
            Event(
                event_type=EventType.STATE_CHANGED,
                payload={"state": "listening" if self._pending_confirmation else "idle"},
                source="brain",
            )
        )


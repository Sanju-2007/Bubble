"""Integration tests for Brain Coordinator, Tool Routing, and Confirmation."""

import asyncio
import json
import unittest
from typing import Any

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.actions.registry import ActionRegistry
from prixy.brain.context import DialogueContext
from prixy.brain.llm_client import LLMResponse, MockLLMClient
from prixy.brain.router import BrainCoordinator
from prixy.core.event_bus import Event, EventBus, EventType


class MockWeatherAction(BaseAction):
    """Low risk action."""

    name = "get_weather"
    description = "Get current weather for a city."
    risk_level = RiskLevel.LOW
    requires_confirmation = False

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        return ActionResult.ok(data={"temperature": "22C", "condition": "Sunny"})


class MockCallAction(BaseAction):
    """High risk action requiring confirmation."""

    name = "call_contact"
    description = "Place a phone call to a contact."
    risk_level = RiskLevel.HIGH
    requires_confirmation = True

    def get_parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"contact": {"type": "string"}},
            "required": ["contact"],
        }

    async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
        return ActionResult.ok(data={"status": "connected", "recipient": params["contact"]})


class TestBrainCoordinator(unittest.IsolatedAsyncioTestCase):
    """Test suite for reasoning loop, tool execution, and safety confirmations."""

    def setUp(self) -> None:
        self.event_bus = EventBus()
        self.registry = ActionRegistry(enforce_confirmation=True)
        self.registry.register(MockWeatherAction())
        self.registry.register(MockCallAction())
        self.mock_llm = MockLLMClient()
        self.context = DialogueContext()

        self.brain = BrainCoordinator(
            llm_client=self.mock_llm,
            context=self.context,
            action_registry=self.registry,
            event_bus=self.event_bus,
            voice_pipeline=None,
        )

    async def test_conversational_response(self) -> None:
        self.mock_llm.queue_text("Quantum computing uses qubits to perform calculations.")
        response = await self.brain.process_query("Explain quantum computing")
        self.assertEqual(response, "Quantum computing uses qubits to perform calculations.")
        self.assertEqual(self.context.turn_count, 1)

    async def test_low_risk_tool_execution(self) -> None:
        # 1. First turn: LLM requests tool call
        self.mock_llm.queue_tool_call("get_weather", {"city": "San Francisco"}, call_id="c_1")
        # 2. Second turn: LLM synthesizes tool result
        self.mock_llm.queue_text("The weather in San Francisco is 22C and Sunny.")

        response = await self.brain.process_query("What is the weather in San Francisco?")

        self.assertEqual(response, "The weather in San Francisco is 22C and Sunny.")
        # Check context has tool execution recorded
        msgs = self.context.get_messages_for_api()
        tool_msg = next((m for m in msgs if m.get("role") == "tool"), None)
        self.assertIsNotNone(tool_msg)
        self.assertIn("Sunny", tool_msg["content"])

    async def test_high_risk_tool_requires_confirmation_and_approves(self) -> None:
        # Step 1: LLM requests high-risk tool
        self.mock_llm.queue_tool_call("call_contact", {"contact": "Rahul"}, call_id="c_2")
        prompt = await self.brain.process_query("Call Rahul on WhatsApp")

        self.assertIn("confirmation", prompt.lower())
        self.assertIsNotNone(self.brain._pending_confirmation)

        # Step 2: User says "Yes"
        self.mock_llm.queue_text("Connecting your WhatsApp call to Rahul now.")
        final_resp = await self.brain.process_query("Yes, please proceed")

        self.assertEqual(final_resp, "Connecting your WhatsApp call to Rahul now.")
        self.assertIsNone(self.brain._pending_confirmation)

    async def test_high_risk_tool_confirmation_cancelled(self) -> None:
        # Step 1: LLM requests call
        self.mock_llm.queue_tool_call("call_contact", {"contact": "Rahul"}, call_id="c_3")
        await self.brain.process_query("Call Rahul")

        # Step 2: User says "No"
        cancel_resp = await self.brain.process_query("No, cancel that")
        self.assertIn("Cancelled call_contact", cancel_resp)
        self.assertIsNone(self.brain._pending_confirmation)

    async def test_speech_transcribed_event_triggers_query(self) -> None:
        self.mock_llm.queue_text("Listening to your voice command.")
        received_responses = []

        def on_response(evt: Event) -> None:
            received_responses.append(evt.get("text"))

        self.event_bus.subscribe(EventType.LLM_RESPONSE_READY, on_response)

        # Publish speech event
        await self.event_bus.publish_async(
            Event(event_type=EventType.SPEECH_TRANSCRIBED, payload={"text": "Hello Prixy"})
        )

        self.assertIn("Listening to your voice command.", received_responses)

    async def test_overlapping_queries_serialized_by_lock(self) -> None:
        active_queries = 0
        max_concurrent = 0
        original_generate = self.mock_llm.generate_response

        async def slow_generate(*args: Any, **kwargs: Any) -> LLMResponse:
            nonlocal active_queries, max_concurrent
            active_queries += 1
            max_concurrent = max(max_concurrent, active_queries)
            await asyncio.sleep(0.02)
            res = await original_generate(*args, **kwargs)
            active_queries -= 1
            return res

        self.mock_llm.generate_response = slow_generate  # type: ignore

        self.mock_llm.queue_text("Response to query 1")
        self.mock_llm.queue_text("Response to query 2")

        res1, res2 = await asyncio.gather(
            self.brain.process_query("Query 1"),
            self.brain.process_query("Query 2"),
        )

        self.assertEqual(res1, "Response to query 1")
        self.assertEqual(res2, "Response to query 2")
        # Lock ensures maximum concurrent LLM completions is strictly 1
        self.assertEqual(max_concurrent, 1)

        # Context turns must be cleanly serialized
        msgs = self.context.get_messages_for_api()
        user_msgs = [m["content"] for m in msgs if m["role"] == "user"]
        self.assertEqual(user_msgs, ["Query 1", "Query 2"])


if __name__ == "__main__":
    unittest.main()


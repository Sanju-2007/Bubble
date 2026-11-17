"""End-to-End Fault Injection and Recovery Tests.

Verifies that Prixy returns to an operational, unblocked state after:
  • Microphone stream failures
  • Network connection / AI provider drops
  • Speech recognition timeouts or crashes
  • Integration tool errors (Apple Music, Reminders, Weather, WhatsApp)
"""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
from prixy.actions.registry import ActionRegistry
from prixy.brain.context import DialogueContext
from prixy.brain.llm_client import LLMResponse, MockLLMClient
from prixy.brain.router import BrainCoordinator
from prixy.core.application import PrixyApplication
from prixy.core.event_bus import Event, EventBus, EventType
from prixy.voice.audio_io import AudioRecorder
from prixy.voice.pipeline import VoicePipeline
from prixy.voice.stt import MockSTT, STTManager
from prixy.voice.tts import MockTTS, TTSManager
from prixy.voice.vad import VoiceActivityDetector


class TestEndToEndRecovery(unittest.IsolatedAsyncioTestCase):
    """Verify fault tolerance and state recovery across all subsystems."""

    async def test_recovery_from_llm_provider_network_drop(self) -> None:
        """When LLM provider hangs or disconnects, Prixy responds with error and recovers for subsequent queries."""
        event_bus = EventBus()
        registry = ActionRegistry()
        mock_llm = MockLLMClient()

        brain = BrainCoordinator(
            llm_client=mock_llm,
            context=DialogueContext(),
            action_registry=registry,
            event_bus=event_bus,
            voice_pipeline=None,
        )

        # Turn 1: Network failure (LLM raises ConnectionError)
        with patch.object(mock_llm, "generate_response", side_effect=ConnectionError("Host unreachable")):
            resp1 = await brain.process_query("What's the weather?")
            self.assertIn("can't process that yet", resp1)
            self.assertIsNone(brain._pending_confirmation)

        # Turn 2: Network restored — subsequent query succeeds normally
        mock_llm.queue_text("It is 20 degrees and sunny.")
        resp2 = await brain.process_query("What's the weather now?")
        self.assertEqual(resp2, "It is 20 degrees and sunny.")

    async def test_recovery_from_ai_provider_403_error(self) -> None:
        """When provider returns 403 Forbidden, state is reset and does not hang."""
        brain = BrainCoordinator(
            llm_client=MockLLMClient(),
            context=DialogueContext(),
            action_registry=ActionRegistry(),
            event_bus=EventBus(),
            voice_pipeline=None,
        )

        with patch.object(brain.llm_client, "generate_response", side_effect=RuntimeError("Error code: 403 Forbidden")):
            resp = await brain.process_query("Hello")
            self.assertIn("can't process that yet", resp)
            self.assertIsNone(brain._pending_confirmation)

    async def test_recovery_from_stt_transcription_crash(self) -> None:
        """When STT engine raises runtime error, voice turn resets to idle and recovers on next turn."""
        event_bus = EventBus()
        recorder = AudioRecorder(mock_mode=True)
        vad = VoiceActivityDetector()

        failing_stt = MockSTT()
        stt_manager = STTManager(engine=failing_stt)
        tts_manager = TTSManager(engine=MockTTS())

        pipeline = VoicePipeline(
            recorder=recorder,
            vad=vad,
            stt=stt_manager,
            tts=tts_manager,
            event_bus=event_bus,
            enable_hotkey=False,
        )

        error_events = []
        state_events = []
        event_bus.subscribe(EventType.ERROR_OCCURRED, lambda e: error_events.append(e))
        event_bus.subscribe(EventType.STATE_CHANGED, lambda e: state_events.append(e))

        # Turn 1: STT failure
        with patch.object(stt_manager, "transcribe", side_effect=RuntimeError("Speech engine crashed")):
            await pipeline._transcribe_and_dispatch(b"fake_wav_data")

        self.assertFalse(pipeline._is_listening)
        self.assertEqual(len(error_events), 1)
        self.assertEqual(state_events[-1].payload["state"], "idle")

        # Turn 2: STT restored
        transcribed_texts = []
        event_bus.subscribe(EventType.SPEECH_TRANSCRIBED, lambda e: transcribed_texts.append(e.get("text")))

        failing_stt.set_next_transcript("Turn 2 command")
        await pipeline._transcribe_and_dispatch(b"fake_wav_data")

        self.assertIn("Turn 2 command", transcribed_texts)
        self.assertFalse(pipeline._is_listening)

    async def test_recovery_from_microphone_stream_failure(self) -> None:
        """When microphone fails to open, pipeline handles failure gracefully and recovers when device returns."""
        recorder = AudioRecorder(mock_mode=False)
        pipeline = VoicePipeline(recorder=recorder, enable_hotkey=False)

        # Device down
        with patch.object(recorder, "start", return_value=False):
            pipeline.start_listening()
            self.assertFalse(pipeline._is_listening)

        # Device back online
        with patch.object(recorder, "start", return_value=True):
            pipeline.start_listening()
            self.assertTrue(pipeline._is_listening)
            pipeline.stop_listening()
            self.assertFalse(pipeline._is_listening)

    async def test_recovery_from_integration_tool_failure(self) -> None:
        """When a tool execution fails, the brain records failure and answers user truthfully without crashing."""
        class FlakyTool(BaseAction):
            name = "flaky_tool"
            description = "A tool that fails."
            risk_level = RiskLevel.LOW
            def get_parameters_schema(self):
                return {"type": "object", "properties": {}}
            async def execute(self, params, ctx):
                return ActionResult.fail(error="Hardware timed out", message="Hardware device timed out.")

        registry = ActionRegistry()
        registry.register(FlakyTool())
        mock_llm = MockLLMClient()
        mock_llm.queue_tool_call("flaky_tool", {}, call_id="c_fail")
        mock_llm.queue_text("I tried to access the tool, but the device timed out.")

        brain = BrainCoordinator(
            llm_client=mock_llm,
            context=DialogueContext(),
            action_registry=registry,
            event_bus=EventBus(),
            voice_pipeline=None,
        )

        resp = await brain.process_query("Run flaky tool")
        self.assertIn("timed out", resp)
        # Context has tool failure recorded
        msgs = brain.context.get_messages_for_api()
        tool_msg = next(m for m in msgs if m.get("role") == "tool")
        self.assertIn("Hardware timed out", tool_msg["content"])


if __name__ == "__main__":
    unittest.main()

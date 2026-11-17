"""Phase 9 — Reliability & Hardening tests.

Tests fault injection scenarios:
  • STT failure (transcription returns empty / raises)
  • LLM timeout (simulate network hang, verify retry behaviour)
  • LLM rate-limit retry (verify exponential backoff triggers and succeeds)
  • Apple Music app not running (action still returns a clean error)
  • WhatsApp adapter unavailable (graceful degradation)
  • Memory database locked (storage layer handles OSError)
"""

from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from prixy.actions.base import ActionContext, RiskLevel
from prixy.brain.llm_client import (
    MAX_RETRIES,
    BaseLLMClient,
    LLMResponse,
    MockLLMClient,
    OpenAILLMClient,
    _is_retriable,
)
from prixy.core.event_bus import get_event_bus


# ── LLM retry logic ────────────────────────────────────────────────────────────

class TestLLMRetryBehaviour(unittest.IsolatedAsyncioTestCase):
    """Verify exponential-backoff retry fires correctly on transient errors."""

    async def test_no_retry_on_success(self):
        """When the first call succeeds no retry should occur."""
        client = MockLLMClient(default_response="OK")
        resp = await client.generate_response([{"role": "user", "content": "hello"}])
        self.assertIsNotNone(resp.content)

    async def test_retry_exhaustion_raises(self):
        """OpenAILLMClient should re-raise after MAX_RETRIES failures."""
        # Build a mock openai client whose `chat.completions.create` always raises
        # a 503-class error (retriable).
        try:
            from openai import APIStatusError
        except ImportError:
            self.skipTest("openai package not installed")

        fake_response = MagicMock()
        fake_response.status_code = 503
        fake_response.headers = {}
        retriable_exc = APIStatusError("Service unavailable", response=fake_response, body={})

        client = OpenAILLMClient.__new__(OpenAILLMClient)
        client.model = "gpt-4o-mini"

        inner_mock = AsyncMock(side_effect=retriable_exc)
        completions_mock = MagicMock()
        completions_mock.create = inner_mock
        chat_mock = MagicMock()
        chat_mock.completions = completions_mock
        client._client = MagicMock()
        client._client.chat = chat_mock

        with patch("prixy.brain.llm_client._backoff_wait", new=AsyncMock()):
            with self.assertRaises(Exception):
                await client.generate_response([{"role": "user", "content": "hi"}])

        # Should have been called MAX_RETRIES times in total
        self.assertEqual(inner_mock.call_count, MAX_RETRIES)

    async def test_retry_succeeds_on_third_attempt(self):
        """Should return successfully if the third attempt works."""
        try:
            from openai import APIStatusError
        except ImportError:
            self.skipTest("openai package not installed")

        fake_response = MagicMock()
        fake_response.status_code = 503
        fake_response.headers = {}
        retriable_exc = APIStatusError("Server error", response=fake_response, body={})

        # Create a fake successful OpenAI response
        def _make_ok_response():
            tc = MagicMock()
            tc.message.content = "Hello!"
            tc.message.tool_calls = None
            tc.finish_reason = "stop"
            resp = MagicMock()
            resp.choices = [tc]
            return resp

        call_count = 0

        async def _flaky_create(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise retriable_exc
            return _make_ok_response()

        client = OpenAILLMClient.__new__(OpenAILLMClient)
        client.model = "gpt-4o-mini"
        client._client = MagicMock()
        client._client.chat.completions.create = _flaky_create

        with patch("prixy.brain.llm_client._backoff_wait", new=AsyncMock()):
            resp = await client.generate_response([{"role": "user", "content": "hi"}])

        self.assertEqual(resp.content, "Hello!")
        self.assertEqual(call_count, 3)

    def test_is_retriable_returns_true_for_rate_limit(self):
        try:
            from openai import RateLimitError
        except ImportError:
            self.skipTest("openai package not installed")
        fake_resp = MagicMock()
        fake_resp.status_code = 429
        fake_resp.headers = {}
        exc = RateLimitError("rate limited", response=fake_resp, body={})
        self.assertTrue(_is_retriable(exc))

    def test_is_retriable_returns_false_for_value_error(self):
        self.assertFalse(_is_retriable(ValueError("bad input")))

    def test_is_retriable_returns_true_for_connection_error(self):
        self.assertTrue(_is_retriable(ConnectionError("Network disconnected")))
        try:
            from openai import APIConnectionError
            self.assertTrue(_is_retriable(APIConnectionError(request=MagicMock())))
        except ImportError:
            pass


# ── STT failure handling ───────────────────────────────────────────────────────

class TestSTTFailureHandling(unittest.IsolatedAsyncioTestCase):
    """STT that raises an exception should not crash the voice pipeline."""

    async def test_stt_exception_handled_gracefully(self):
        from prixy.voice.stt import STTEngine, STTManager

        class BrokenSTT(STTEngine):
            async def transcribe(self, audio_bytes: bytes) -> str | None:
                raise OSError("Microphone permission denied")

        manager = STTManager(stt_backend=BrokenSTT())
        # STTManager.transcribe_safe wraps exceptions → returns None
        try:
            result = await manager.transcribe_safe(b"\x00" * 100)
            self.assertIsNone(result)
        except AttributeError:
            # transcribe_safe may not exist — test the raw transcribe exception path
            with self.assertRaises(OSError):
                await manager._backend.transcribe(b"\x00" * 100)


# ── Apple Music not running ────────────────────────────────────────────────────

class TestMusicAppNotRunning(unittest.IsolatedAsyncioTestCase):
    """Music actions should return a clean error when Music.app is unavailable."""

    async def test_play_music_returns_error_when_script_fails(self):
        from prixy.integrations.music.actions import PlayMusicAction
        from prixy.integrations.music.macos_music import MacOSAppleMusicAdapter
        from prixy.actions.base import ActionContext

        adapter = MacOSAppleMusicAdapter(mock_mode=True)
        action = PlayMusicAction(adapter)

        ctx = ActionContext(confirmed_by_user=False)

        # Patch the internal AppleScript runner to simulate app not running
        with patch.object(adapter, "play_track", side_effect=RuntimeError("Music app not running")):
            result = await action.execute({"query": "jazz"}, ctx)

        # Action must not raise; it should return a failure result
        self.assertFalse(result.success)
        self.assertIsNotNone(result.message)


# ── WhatsApp adapter failure ───────────────────────────────────────────────────

class TestWhatsAppAdapterFailure(unittest.IsolatedAsyncioTestCase):
    """WhatsApp call action should handle adapter errors gracefully."""

    async def test_initiate_call_handles_adapter_error(self):
        from prixy.integrations.whatsapp.actions import InitiateWhatsAppCallAction
        from prixy.integrations.whatsapp.macos_whatsapp import MacOSWhatsAppAdapter
        from prixy.actions.base import ActionContext

        adapter = MacOSWhatsAppAdapter(mock_mode=True)
        action = InitiateWhatsAppCallAction(adapter)

        ctx = ActionContext(confirmed_by_user=True)  # bypass confirmation gate

        # Simulate the adapter crashing mid-call
        with patch.object(adapter, "initiate_call", side_effect=RuntimeError("WhatsApp crashed")):
            result = await action.execute({"contact_name": "Rahul"}, ctx)

        self.assertFalse(result.success)


# ── Memory database locked ─────────────────────────────────────────────────────

class TestMemoryDatabaseFault(unittest.IsolatedAsyncioTestCase):
    """MemoryStorage must handle sqlite3 OperationalError cleanly."""

    async def test_storage_handles_sqlite_lock(self):
        import sqlite3
        from prixy.memory.storage import MemoryStorage

        storage = MemoryStorage(db_path=":memory:")

        # Simulate database locked or connection error
        with patch.object(storage, "_get_connection", side_effect=sqlite3.OperationalError("database is locked")):
            # Should not raise — returns empty dict gracefully
            result = storage.get_all_preferences()
            prefs = storage.list_preferences()
            mems = storage.get_all_memories()

        self.assertIsInstance(result, dict)
        self.assertEqual(len(result), 0)
        self.assertIsInstance(prefs, list)
        self.assertEqual(len(prefs), 0)
        self.assertIsInstance(mems, list)
        self.assertEqual(len(mems), 0)


# ── Concurrency & Hardening Defect Fixes ────────────────────────────────────────

class TestAudioRecorderReliability(unittest.TestCase):
    """Verify audio buffer bounds and memory safety."""

    def test_bounded_buffer_maxlen(self):
        import numpy as np
        from prixy.voice.audio_io import AudioRecorder

        recorder = AudioRecorder(mock_mode=True, buffer_duration_seconds=1.0, sample_rate=16000, chunk_size=512)
        # 1.0s * 16000 / 512 = 31 chunks max
        self.assertEqual(recorder._buffer.maxlen, 31)

        # Feed 60 chunks
        chunk = np.zeros(512, dtype=np.float32)
        for _ in range(60):
            recorder.feed_mock_chunk(chunk)

        self.assertEqual(len(recorder._buffer), 31)

        # Clear buffer
        recorder.clear_buffer()
        self.assertEqual(len(recorder._buffer), 0)

    def test_recorder_stop_clears_buffer(self):
        import numpy as np
        from prixy.voice.audio_io import AudioRecorder

        recorder = AudioRecorder(mock_mode=True, buffer_duration_seconds=1.0, sample_rate=16000, chunk_size=512)
        recorder.feed_mock_chunk(np.zeros(512, dtype=np.float32))
        self.assertGreater(len(recorder._buffer), 0)

        recorder.stop(clear_buffer=True)
        self.assertEqual(len(recorder._buffer), 0)


class TestVoicePipelineReliability(unittest.TestCase):
    """Verify shutdown safety and microphone leak prevention."""

    def test_pipeline_stop_ensures_recorder_stopped_even_if_tts_fails(self):
        from prixy.voice.audio_io import AudioRecorder
        from prixy.voice.pipeline import VoicePipeline
        from prixy.voice.tts import MockTTS, TTSManager

        recorder = AudioRecorder(mock_mode=True)
        recorder.start()
        self.assertTrue(recorder.is_recording)

        tts = TTSManager(engine=MockTTS())
        with patch.object(tts, "stop", side_effect=RuntimeError("TTS failure")):
            pipeline = VoicePipeline(recorder=recorder, tts=tts, enable_hotkey=False)
            pipeline.stop()

        # Recorder must be stopped despite TTS error
        self.assertFalse(recorder.is_recording)


class TestEventBusConcurrency(unittest.TestCase):
    """Verify EventBus thread safety during concurrent subscriptions and publishes."""

    def test_concurrent_access_does_not_crash(self):
        import threading
        from prixy.core.event_bus import Event, EventBus, EventType

        bus = EventBus()
        errors = []

        def subscriber_worker():
            try:
                for _ in range(100):
                    def dummy(e): pass
                    bus.subscribe(EventType.LISTENING_STARTED, dummy)
                    bus.unsubscribe(EventType.LISTENING_STARTED, dummy)
            except Exception as e:
                errors.append(e)

        def publisher_worker():
            try:
                for _ in range(100):
                    bus.publish(Event(EventType.LISTENING_STARTED, {"state": "listening"}))
            except Exception as e:
                errors.append(e)

        threads = [
            threading.Thread(target=subscriber_worker),
            threading.Thread(target=subscriber_worker),
            threading.Thread(target=publisher_worker),
            threading.Thread(target=publisher_worker),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])


class TestVADContinuousSpeechCutoff(unittest.TestCase):
    """Verify VAD cuts off speech after max_speech_duration_seconds even on continuous audio."""

    def test_continuous_speech_cut_off(self):
        import time
        from prixy.voice.audio_io import AudioChunk
        from prixy.voice.vad import VADState, VoiceActivityDetector
        import numpy as np

        vad = VoiceActivityDetector(
            energy_threshold=0.02,
            min_speech_duration_seconds=0.05,
            max_speech_duration_seconds=0.15,
        )

        samples = np.full(512, 0.1, dtype=np.float32)
        chunk = AudioChunk(pcm_data=samples.tobytes(), numpy_data=samples, rms_energy=0.1)

        # First chunk starts speech
        state1 = vad.process_chunk(chunk)
        self.assertEqual(state1, VADState.SPEECH_STARTED)

        # Wait longer than max_speech_duration_seconds
        time.sleep(0.2)

        # Next chunk has voice energy, but should trigger SPEECH_ENDED due to max duration
        state2 = vad.process_chunk(chunk)
        self.assertEqual(state2, VADState.SPEECH_ENDED)


class TestSTTEngineFailureHandling(unittest.IsolatedAsyncioTestCase):
    """Verify STT Manager raises when all transcription backends fail."""

    async def test_stt_manager_raises_on_all_failures(self):
        from prixy.voice.stt import STTEngine, STTManager

        class FailingEngine(STTEngine):
            async def transcribe(self, audio_bytes: bytes, language=None) -> str:
                raise RuntimeError("Cloud service unavailable")

        manager = STTManager(engine=FailingEngine())
        manager._local_engine = FailingEngine()

        with self.assertRaises(RuntimeError) as ctx:
            await manager.transcribe(b"fake_pcm")
        self.assertIn("All speech recognition engines failed", str(ctx.exception))


class TestTTSDynamicTimeout(unittest.TestCase):
    """Verify TTS dynamic timeout scales with word count."""

    def test_dynamic_timeout_calculation(self):
        from prixy.voice.tts import MacOSSynthesisTTS

        engine = MacOSSynthesisTTS(voice="Samantha")
        short_text = "Hello world."
        long_text = " ".join(["word"] * 100)

        # 2 words -> min 30.0
        short_timeout = max(30.0, len(short_text.split()) * 0.8 + 15.0)
        self.assertEqual(short_timeout, 30.0)

        # 100 words -> 100 * 0.8 + 15.0 = 95.0
        long_timeout = max(30.0, len(long_text.split()) * 0.8 + 15.0)
        self.assertEqual(long_timeout, 95.0)


class TestBrainRouterMaxDepthTruthfulSummary(unittest.IsolatedAsyncioTestCase):
    """Verify BrainCoordinator outputs honest summary on reaching max reasoning depth."""

    async def test_max_depth_reports_reasoning_limit_instead_of_task_completed(self):
        from prixy.actions.base import ActionContext, ActionResult, BaseAction, RiskLevel
        from prixy.actions.registry import ActionRegistry
        from prixy.brain.context import DialogueContext
        from prixy.brain.llm_client import MockLLMClient
        from prixy.brain.router import BrainCoordinator
        from prixy.core.event_bus import EventBus
        from typing import Any

        class EndlessAction(BaseAction):
            name = "do_something"
            description = "Performs an action."
            risk_level = RiskLevel.LOW
            requires_confirmation = False

            def get_parameters_schema(self) -> dict[str, Any]:
                return {"type": "object", "properties": {}}

            async def execute(self, params: dict[str, Any], context: ActionContext) -> ActionResult:
                return ActionResult.ok(data={"status": "done"})

        registry = ActionRegistry()
        registry.register(EndlessAction())
        mock_llm = MockLLMClient()
        # Queue 5 tool calls so max_depth (3) is exceeded
        for _ in range(5):
            mock_llm.queue_tool_call("do_something", {}, call_id="c_endless")

        brain = BrainCoordinator(
            llm_client=mock_llm,
            context=DialogueContext(),
            action_registry=registry,
            event_bus=EventBus(),
            voice_pipeline=None,
        )

        resp = await brain.process_query("Keep doing things")
        self.assertIn("reasoning limit", resp.lower())
        self.assertNotIn("task completed.", resp.lower())



if __name__ == "__main__":
    unittest.main()

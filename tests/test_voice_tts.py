"""Unit tests for Text-to-Speech (TTS) synthesis."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from prixy.core.event_bus import Event, EventBus, EventType
from prixy.voice.tts import MockTTS, OpenAI_TTS, TTSManager


class TestTTS(unittest.IsolatedAsyncioTestCase):
    """Test suite for speech output and interruption."""

    async def test_mock_tts_speak(self) -> None:
        mock_engine = MockTTS()
        await mock_engine.speak("Hello there!")
        self.assertEqual(mock_engine.spoken_texts, ["Hello there!"])

    async def test_tts_manager_event_publishing(self) -> None:
        mock_engine = MockTTS()
        manager = TTSManager(engine=mock_engine)

        events_received = []

        def handle_event(evt: Event) -> None:
            events_received.append(evt.event_type)

        manager.event_bus.subscribe(EventType.SPEAKING_STARTED, handle_event)
        manager.event_bus.subscribe(EventType.SPEAKING_STOPPED, handle_event)

        await manager.speak("I am Prixy.")

        self.assertIn(EventType.SPEAKING_STARTED, events_received)
        self.assertIn(EventType.SPEAKING_STOPPED, events_received)
        self.assertEqual(mock_engine.spoken_texts, ["I am Prixy."])

    async def test_tts_manager_interruption(self) -> None:
        mock_engine = MockTTS()
        manager = TTSManager(engine=mock_engine)

        interrupted = []

        def handle_interrupt(evt: Event) -> None:
            interrupted.append(True)

        manager.event_bus.subscribe(EventType.SPEAKING_INTERRUPTED, handle_interrupt)
        manager.stop()

        self.assertEqual(interrupted, [True])

    async def test_openai_tts_interruption_during_generation(self) -> None:
        engine = OpenAI_TTS(api_key="test-key")
        mock_client = MagicMock()

        async def slow_create(*args, **kwargs):
            await asyncio.sleep(0.5)
            mock_res = MagicMock()
            mock_res.content = b"fake-audio"
            return mock_res

        mock_client.audio.speech.create = slow_create
        engine._client = mock_client

        # Start speech generation in background
        speak_task = asyncio.create_task(engine.speak("This is a long reply from Prixy"))
        await asyncio.sleep(0.05)
        self.assertTrue(engine._is_speaking)

        # Interrupt while still waiting for the online voice service
        engine.stop()

        await speak_task
        self.assertFalse(engine._is_speaking)
        self.assertTrue(engine._stop_requested)
        # Should not have active process
        self.assertIsNone(engine._current_process)

    async def test_tts_manager_stop_cancels_active_task(self) -> None:
        class SlowEngine(MockTTS):
            async def speak(self, text: str) -> None:
                await asyncio.sleep(1.0)
                self.spoken_texts.append(text)

        slow = SlowEngine()
        manager = TTSManager(engine=slow)

        task = asyncio.create_task(manager.speak("Slow utterance"))
        await asyncio.sleep(0.05)
        manager.stop()

        await task
        self.assertEqual(slow.spoken_texts, [])


if __name__ == "__main__":
    unittest.main()


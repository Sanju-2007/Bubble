"""Unit tests for Text-to-Speech (TTS) synthesis."""

import unittest

from prixy.core.event_bus import Event, EventBus, EventType
from prixy.voice.tts import MockTTS, TTSManager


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


if __name__ == "__main__":
    unittest.main()


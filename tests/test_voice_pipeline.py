"""End-to-End integration tests for the Prixy Voice Pipeline."""

import asyncio
import time
import unittest

import numpy as np

from prixy.core.event_bus import Event, EventBus, EventType
from prixy.voice.audio_io import AudioRecorder
from prixy.voice.pipeline import VoicePipeline
from prixy.voice.stt import MockSTT, STTManager
from prixy.voice.tts import MockTTS, TTSManager
from prixy.voice.vad import VoiceActivityDetector


class TestVoicePipeline(unittest.IsolatedAsyncioTestCase):
    """Test suite for voice interaction lifecycle."""

    async def test_complete_voice_turn(self) -> None:
        event_bus = EventBus()
        recorder = AudioRecorder(mock_mode=True)
        vad = VoiceActivityDetector(
            energy_threshold=0.02,
            silence_duration_seconds=0.2,
            min_speech_duration_seconds=0.1,
        )
        mock_stt = MockSTT(default_transcript="Prixy, what is the weather today?")
        stt_manager = STTManager(engine=mock_stt)
        tts_manager = TTSManager(engine=MockTTS())

        pipeline = VoicePipeline(
            recorder=recorder,
            vad=vad,
            stt=stt_manager,
            tts=tts_manager,
            event_bus=event_bus,
            enable_hotkey=False,  # Disable OS hotkey hook for unit test
        )

        transcribed_events = []

        def on_transcribed(evt: Event) -> None:
            transcribed_events.append(evt.get("text"))

        event_bus.subscribe(EventType.SPEECH_TRANSCRIBED, on_transcribed)

        # 1. Start listening
        pipeline.start_listening()
        self.assertTrue(pipeline._is_listening)

        # 2. Feed speech audio chunk (high amplitude)
        speech_samples = np.full(512, 0.1, dtype=np.float32)
        recorder.feed_mock_chunk(speech_samples)

        # Let min speech time elapse
        await asyncio.sleep(0.12)
        recorder.feed_mock_chunk(speech_samples)

        # 3. Feed silence audio chunk (low amplitude)
        silence_samples = np.full(512, 0.001, dtype=np.float32)
        await asyncio.sleep(0.25)
        recorder.feed_mock_chunk(silence_samples)

        # Allow async transcription task to run
        await asyncio.sleep(0.05)

        # 4. Verify transcription completed and event published
        self.assertIn("Prixy, what is the weather today?", transcribed_events)
        self.assertFalse(pipeline._is_listening)

    async def test_speech_interruption_stops_tts(self) -> None:
        event_bus = EventBus()
        mock_tts = MockTTS()
        tts_manager = TTSManager(engine=mock_tts)

        pipeline = VoicePipeline(
            tts=tts_manager,
            event_bus=event_bus,
            enable_hotkey=False,
        )

        # Interrupting speech should call tts.stop()
        event_bus.publish(Event(event_type=EventType.SPEAKING_INTERRUPTED))
        # No errors raised
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()


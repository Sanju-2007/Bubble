"""Unit tests for local wake-word detection subsystem."""

import unittest

import numpy as np

from prixy.core.event_bus import Event, EventBus, EventType
from prixy.voice.audio_io import AudioChunk, AudioRecorder
from prixy.voice.wake_word import (
    LocalSpectralWakeEngine,
    MockWakeEngine,
    WakeWordManager,
)


def make_chunk(energy: float) -> AudioChunk:
    samples = np.full(512, energy, dtype=np.float32)
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16).tobytes()
    return AudioChunk(pcm_data=pcm, numpy_data=samples, rms_energy=energy)


class TestWakeWord(unittest.TestCase):
    """Test suite for wake-word engines and event dispatching."""

    def test_mock_wake_engine_triggers(self) -> None:
        engine = MockWakeEngine()
        chunk = make_chunk(0.01)

        self.assertFalse(engine.process_chunk(chunk))
        engine.trigger()
        self.assertTrue(engine.process_chunk(chunk))
        self.assertFalse(engine.process_chunk(chunk))

    def test_wake_word_manager_event_dispatch(self) -> None:
        event_bus = EventBus()
        recorder = AudioRecorder(mock_mode=True)
        mock_engine = MockWakeEngine()
        manager = WakeWordManager(recorder=recorder, engine=mock_engine, event_bus=event_bus)
        manager.start()

        events_caught = []

        def on_event(evt: Event) -> None:
            events_caught.append(evt.event_type)

        event_bus.subscribe(EventType.WAKE_WORD_DETECTED, on_event)
        event_bus.subscribe(EventType.LISTENING_STARTED, on_event)

        # Trigger mock wake-word
        mock_engine.trigger()
        manager._on_audio_chunk(make_chunk(0.05))

        self.assertIn(EventType.WAKE_WORD_DETECTED, events_caught)
        self.assertIn(EventType.LISTENING_STARTED, events_caught)

    def test_disabled_wake_word_does_not_dispatch(self) -> None:
        event_bus = EventBus()
        recorder = AudioRecorder(mock_mode=True)
        mock_engine = MockWakeEngine()
        manager = WakeWordManager(recorder=recorder, engine=mock_engine, event_bus=event_bus)
        manager.start()
        manager.set_enabled(False)

        events_caught = []
        event_bus.subscribe(EventType.WAKE_WORD_DETECTED, lambda evt: events_caught.append(True))

        mock_engine.trigger()
        manager._on_audio_chunk(make_chunk(0.05))

        self.assertEqual(len(events_caught), 0)

    def test_spectral_wake_engine_silence_rejection(self) -> None:
        engine = LocalSpectralWakeEngine(sensitivity=0.5)
        # Feed 30 chunks of silence/low noise
        for _ in range(30):
            res = engine.process_chunk(make_chunk(0.005))
            self.assertFalse(res)


if __name__ == "__main__":
    unittest.main()


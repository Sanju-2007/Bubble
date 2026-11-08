"""Unit tests for Voice Activity Detection (VAD)."""

import time
import unittest

import numpy as np

from prixy.voice.audio_io import AudioChunk
from prixy.voice.vad import VADState, VoiceActivityDetector


def create_chunk(energy_level: float, num_samples: int = 512) -> AudioChunk:
    """Helper to create an audio chunk with controlled amplitude."""
    # Scale sine wave to match requested RMS energy
    t = np.linspace(0, 1, num_samples)
    samples = np.sin(2 * np.pi * 440 * t) * (energy_level * np.sqrt(2))
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16).tobytes()
    return AudioChunk(pcm_data=pcm, numpy_data=samples, rms_energy=energy_level)


class TestVoiceActivityDetector(unittest.TestCase):
    """Test suite for VAD state machine and threshold transitions."""

    def setUp(self) -> None:
        self.vad = VoiceActivityDetector(
            energy_threshold=0.02,
            silence_duration_seconds=0.3,
            min_speech_duration_seconds=0.1,
            max_speech_duration_seconds=2.0,
        )

    def test_initial_state_is_silence(self) -> None:
        chunk = create_chunk(energy_level=0.005)
        state = self.vad.process_chunk(chunk)
        self.assertEqual(state, VADState.SILENCE)

    def test_speech_onset_and_continuation(self) -> None:
        # High energy chunk
        speech_chunk = create_chunk(energy_level=0.08)
        state1 = self.vad.process_chunk(speech_chunk)
        self.assertEqual(state1, VADState.SPEECH_STARTED)

        state2 = self.vad.process_chunk(speech_chunk)
        self.assertEqual(state2, VADState.SPEAKING)

    def test_silence_after_speech_triggers_speech_ended(self) -> None:
        speech_chunk = create_chunk(energy_level=0.08)
        silence_chunk = create_chunk(energy_level=0.002)

        # 1. Start speaking
        self.vad.process_chunk(speech_chunk)

        # 2. Speak for > min_speech_duration_seconds (0.1s)
        time.sleep(0.15)
        self.vad.process_chunk(speech_chunk)

        # 3. Pause for > silence_duration_seconds (0.3s)
        time.sleep(0.35)
        state = self.vad.process_chunk(silence_chunk)

        self.assertEqual(state, VADState.SPEECH_ENDED)

    def test_reset(self) -> None:
        self.vad.process_chunk(create_chunk(energy_level=0.08))
        self.assertEqual(self.vad.current_state, VADState.SPEECH_STARTED)

        self.vad.reset()
        self.assertEqual(self.vad.current_state, VADState.SILENCE)


if __name__ == "__main__":
    unittest.main()


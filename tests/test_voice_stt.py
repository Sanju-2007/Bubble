"""Unit tests for Speech-to-Text (STT) subsystem."""

import unittest

from prixy.voice.audio_io import pcm_to_wav_bytes
from prixy.voice.stt import MockSTT, STTManager


class TestSTT(unittest.IsolatedAsyncioTestCase):
    """Test suite for transcription handlers and fallbacks."""

    async def test_mock_stt_default_transcript(self) -> None:
        engine = MockSTT(default_transcript="Play relaxing music")
        wav_data = pcm_to_wav_bytes(b"\x00" * 3200)

        transcript = await engine.transcribe(wav_data)
        self.assertEqual(transcript, "Play relaxing music")

    async def test_mock_stt_custom_queue(self) -> None:
        engine = MockSTT()
        engine.set_next_transcript("Call Rahul on WhatsApp")
        wav_data = pcm_to_wav_bytes(b"\x00" * 3200)

        transcript = await engine.transcribe(wav_data)
        self.assertEqual(transcript, "Call Rahul on WhatsApp")

        # Next call should return default
        transcript_2 = await engine.transcribe(wav_data)
        self.assertIn("Hello Prixy", transcript_2)

    async def test_stt_manager_delegation(self) -> None:
        mock_engine = MockSTT("What is quantum computing?")
        manager = STTManager(engine=mock_engine)

        transcript = await manager.transcribe(b"fake_wav")
        self.assertEqual(transcript, "What is quantum computing?")


if __name__ == "__main__":
    unittest.main()


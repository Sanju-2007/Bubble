"""Unit tests for Speech-to-Text (STT) subsystem."""

import unittest

from prixy.voice.audio_io import pcm_to_wav_bytes
from prixy.voice.stt import MacOSSpeech_STT, MockSTT, STTManager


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

    async def test_macos_speech_stt_is_available(self) -> None:
        engine = MacOSSpeech_STT()
        # On this macOS environment, the compiled binary is available
        self.assertTrue(engine.is_available())

    async def test_stt_manager_local_fallback(self) -> None:
        # Failing primary engine with working local engine
        class FailingEngine:
            async def transcribe(self, audio_wav_bytes: bytes, language=None) -> str:
                raise ConnectionError("Cloud STT timeout")

        manager = STTManager(engine=FailingEngine())
        # Replace local engine with a known mock to verify fallback path
        mock_local = MockSTT("Local fallback transcript")
        manager._local_engine = mock_local

        transcript = await manager.transcribe(b"dummy")
        self.assertEqual(transcript, "Local fallback transcript")

    async def test_macos_speech_stt_kills_process_on_timeout(self) -> None:
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        engine = MacOSSpeech_STT()
        mock_proc = MagicMock()
        mock_proc.returncode = None
        mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())
        mock_proc.kill = MagicMock()

        with patch.object(engine, "is_available", return_value=True), \
             patch("asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)):
            with self.assertRaises(TimeoutError):
                await engine.transcribe(b"fake_wav")
            mock_proc.kill.assert_called_once()

    async def test_macos_speech_compilation_timeout_and_error_logging(self) -> None:
        import subprocess
        from unittest.mock import MagicMock, patch
        from pathlib import Path

        engine = MacOSSpeech_STT(binary_path=Path("/tmp/nonexistent_test_bin_xyz"))

        def mock_path_exists(p: Path) -> bool:
            return str(p).endswith("transcribe.swift")

        with patch("platform.system", return_value="Darwin"), \
             patch.object(Path, "exists", autospec=True, side_effect=mock_path_exists), \
             patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="swiftc", timeout=12.0)):
            available = engine.is_available()
            self.assertFalse(available)
            self.assertTrue(engine._compilation_attempted)

            # Subsequent call does not re-attempt compilation
            with patch("subprocess.run") as mock_run:
                available_again = engine.is_available()
                self.assertFalse(available_again)
                mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()


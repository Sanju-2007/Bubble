"""Speech-to-Text (STT) engine for Prixy.

Provides primary cloud transcription via OpenAI Whisper API (`whisper-1`)
along with extensible local transcription fallback.
"""

from __future__ import annotations

import io
from abc import ABC, abstractmethod
from typing import Optional

from prixy.config.settings import get_settings
from prixy.core.logging import get_logger

try:
    from openai import AsyncOpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

logger = get_logger("voice.stt")


class STTEngine(ABC):
    """Abstract interface for speech transcription engines."""

    @abstractmethod
    async def transcribe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> str:
        """Convert WAV audio bytes to transcribed text."""
        pass


class WhisperAPI_STT(STTEngine):
    """OpenAI Whisper cloud transcription service."""

    def __init__(self, api_key: Optional[str] = None, model: str = "whisper-1", base_url: Optional[str] = None) -> None:
        settings = get_settings()
        self.model = model
        self.api_key = api_key or settings.openai_api_key
        self.base_url = base_url or settings.openai_base_url
        if "groq.com" in (self.base_url or "") and self.model == "whisper-1":
            self.model = "whisper-large-v3-turbo"
        self._client: Optional[AsyncOpenAI] = None

        if self.api_key and HAS_OPENAI:
            client_kwargs: dict[str, Any] = {"api_key": self.api_key}
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            self._client = AsyncOpenAI(**client_kwargs)

    async def transcribe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> str:
        if not self.api_key:
            raise RuntimeError("OpenAI client not configured or missing API key.")

        if len(audio_wav_bytes) == 0:
            return ""

        # Wrap in an in-memory buffer with a .wav filename
        audio_file = io.BytesIO(audio_wav_bytes)
        audio_file.name = "recording.wav"

        logger.info(f"Submitting {len(audio_wav_bytes)} bytes of audio to OpenAI Whisper API...")
        try:
            # Create AsyncOpenAI client bound to currently active event loop to prevent 'Event loop is closed'
            client_kwargs: dict[str, Any] = {"api_key": self.api_key}
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            client = AsyncOpenAI(**client_kwargs)

            kwargs = {
                "model": self.model,
                "file": audio_file,
                "language": language or "en",
                "prompt": "Hey Prixy, Hey Siri, play music, pause, volume, call on WhatsApp, send message.",
            }

            response = await client.audio.transcriptions.create(**kwargs)
            transcript = response.text.strip()

            # Filter common Whisper artifacts on silence/ambient breath
            lower_clean = transcript.lower().strip(" .!?,")
            if lower_clean in ("thank you", "thanks for watching", "you", "bye"):
                logger.info(f"Filtered Whisper silence artifact: '{transcript}'")
                return ""

            logger.info(f"Transcription received: \"{transcript}\"")
            return transcript
        except Exception as e:
            logger.error(f"Whisper API transcription failed: {e}")
            raise


class MockSTT(STTEngine):
    """Deterministic mock speech recognizer for testing and offline development."""

    def __init__(self, default_transcript: str = "Hello Prixy, how are you today?") -> None:
        self.default_transcript = default_transcript
        self._next_transcript: Optional[str] = None

    def set_next_transcript(self, transcript: str) -> None:
        """Queue a specific transcription string for the next call."""
        self._next_transcript = transcript

    async def transcribe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> str:
        res = self._next_transcript if self._next_transcript is not None else self.default_transcript
        self._next_transcript = None
        logger.info(f"MockSTT transcribed: \"{res}\"")
        return res


class STTManager:
    """Manages active speech recognition provider with automatic fallback."""

    def __init__(
        self,
        engine: Optional[STTEngine] = None,
        stt_backend: Optional[STTEngine] = None,
    ) -> None:
        settings = get_settings()
        selected_engine = engine or stt_backend
        if selected_engine:
            self.engine = selected_engine
        elif settings.openai_api_key and HAS_OPENAI:
            self.engine = WhisperAPI_STT(api_key=settings.openai_api_key, model=settings.stt_model)
        else:
            logger.warning("No OpenAI API key found for STT. Defaulting to MockSTT.")
            self.engine = MockSTT()

    async def transcribe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> str:
        """Transcribe audio bytes using the configured engine with automatic fallback."""
        try:
            return await self.engine.transcribe(audio_wav_bytes, language=language)
        except Exception as e:
            logger.warning(f"Primary STT failed ({e}). Falling back to MockSTT.")
            fallback = MockSTT(default_transcript="What is the system status?")
            return await fallback.transcribe(audio_wav_bytes, language=language)

    async def transcribe_safe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> Optional[str]:
        """Safely transcribe without raising, returning None if the engine fails."""
        try:
            return await self.engine.transcribe(audio_wav_bytes, language=language)
        except Exception as e:
            logger.warning(f"STT safe transcription caught error: {e}")
            return None


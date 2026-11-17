"""Speech-to-Text (STT) engine for Prixy.

Provides primary cloud transcription via OpenAI Whisper API (`whisper-1`)
along with extensible local transcription fallback.
"""

from __future__ import annotations

import asyncio
import io
import os
import platform
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional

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


class MacOSSpeech_STT(STTEngine):
    """On-device macOS speech recognition engine using Apple's native Speech.framework.

    Runs 100% locally on Apple Silicon without transmitting ambient audio over the network.
    Requires no cloud API key and operates with ultra-low latency.
    """

    def __init__(self, binary_path: Optional[Path] = None) -> None:
        if binary_path:
            self._binary_path = binary_path
        else:
            self._binary_path = Path(__file__).resolve().parent / "native" / "transcribe"
        self._compilation_attempted = False

    def is_available(self) -> bool:
        """Check whether the native macOS speech recognition binary is available."""
        if platform.system() != "Darwin":
            return False
        if not self._binary_path.exists() and not self._compilation_attempted:
            self._compilation_attempted = True
            # Attempt self-compilation from Swift source if swiftc is present
            swift_src = self._binary_path.parent / "transcribe.swift"
            if swift_src.exists():
                try:
                    import subprocess
                    os.makedirs("/tmp/clang-cache", exist_ok=True)
                    proc = subprocess.run(
                        [
                            "swiftc",
                            "-module-cache-path",
                            "/tmp/clang-cache",
                            "-O",
                            "-parse-as-library",
                            str(swift_src),
                            "-o",
                            str(self._binary_path),
                        ],
                        capture_output=True,
                        text=True,
                        timeout=12.0,
                        check=False,
                    )
                    if proc.returncode == 0 and self._binary_path.exists():
                        os.chmod(self._binary_path, 0o755)
                        logger.info("Successfully compiled native macOS speech recognizer.")
                    elif proc.returncode != 0:
                        logger.warning(
                            f"Native macOS speech recognition compiler error (code {proc.returncode}): "
                            f"{proc.stderr.strip() or 'Unknown compiler error'}"
                        )
                except subprocess.TimeoutExpired:
                    logger.warning("Native macOS speech recognition compilation timed out after 12s.")
                except Exception as e:
                    logger.warning(f"Error compiling native macOS speech recognizer: {e}")
        return self._binary_path.exists() and os.access(self._binary_path, os.X_OK)
        return self._binary_path.exists() and os.access(self._binary_path, os.X_OK)

    async def transcribe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> str:
        if not self.is_available():
            raise RuntimeError("macOS on-device speech recognition is not available or not compiled.")

        with tempfile.NamedTemporaryFile("wb", suffix=".wav", delete=False) as tf:
            tf.write(audio_wav_bytes)
            temp_path = tf.name

        proc = None
        try:
            locale = "en-US"
            proc = await asyncio.create_subprocess_exec(
                str(self._binary_path),
                temp_path,
                locale,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=12.0)
            except asyncio.TimeoutError:
                if proc is not None and proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                    await proc.communicate()
                logger.warning("macOS on-device STT timed out after 12s.")
                raise TimeoutError("macOS on-device speech recognition timed out.")

            if proc.returncode != 0:
                err_msg = stderr.decode("utf-8").strip() if stderr else f"exit code {proc.returncode}"
                raise RuntimeError(f"macOS speech recognition binary error: {err_msg}")
            transcript = stdout.decode("utf-8").strip()
            if transcript:
                logger.info(f"macOS on-device STT recognized: \"{transcript}\"")
            return transcript
        finally:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


class STTManager:
    """Manages active speech recognition provider with automatic fallback."""

    def __init__(
        self,
        engine: Optional[STTEngine] = None,
        stt_backend: Optional[STTEngine] = None,
    ) -> None:
        settings = get_settings()
        selected_engine = engine or stt_backend
        self._local_engine: Optional[STTEngine] = (
            MacOSSpeech_STT() if platform.system() == "Darwin" and MacOSSpeech_STT().is_available() else None
        )

        if selected_engine:
            self.engine = selected_engine
        elif settings.openai_api_key and HAS_OPENAI:
            self.engine = WhisperAPI_STT(api_key=settings.openai_api_key, model=settings.stt_model)
        elif self._local_engine:
            logger.info("Using native macOS on-device speech recognition (no cloud API key required).")
            self.engine = self._local_engine
        else:
            logger.warning("No speech recognition provider configured; voice commands are disabled.")
            self.engine = None

    async def transcribe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> str:
        """Transcribe audio bytes using the configured engine with automatic fallback.

        Raises RuntimeError if transcription services encounter fatal errors.
        Returns empty string only when audio was processed without error but contained no speech.
        """
        if self.engine is None and self._local_engine is None:
            raise RuntimeError("Voice input needs a configured speech recognition provider or local macOS engine.")

        errors: list[str] = []

        # 1. Try configured primary engine
        if self.engine is not None:
            try:
                res = await self.engine.transcribe(audio_wav_bytes, language=language)
                if res:
                    return res
                # res is empty string: check if local engine has a different interpretation
            except Exception as e:
                errors.append(f"Primary ({type(self.engine).__name__}): {e}")
                logger.warning(f"Primary STT failed ({e}). Checking local engine.")

        # 2. Try on-device macOS engine fallback if available and not already used
        if self._local_engine and self.engine != self._local_engine:
            try:
                logger.info("Attempting on-device macOS speech recognition fallback.")
                res = await self._local_engine.transcribe(audio_wav_bytes, language=language)
                if res:
                    return res
            except Exception as le:
                errors.append(f"Local fallback: {le}")
                logger.error(f"Local STT fallback also failed: {le}")

        # If any engines failed with errors and none produced a valid transcript, raise to notify caller
        if errors and len(errors) >= (1 if (self._local_engine is None or self.engine == self._local_engine) else 2):
            raise RuntimeError(f"All speech recognition engines failed: {'; '.join(errors)}")

        return ""

    async def transcribe_safe(self, audio_wav_bytes: bytes, language: Optional[str] = None) -> Optional[str]:
        """Safely transcribe without raising, returning None if the engine fails."""
        try:
            return await self.engine.transcribe(audio_wav_bytes, language=language)
        except Exception as e:
            logger.warning(f"STT safe transcription caught error: {e}")
            return None


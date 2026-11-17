"""Text-to-Speech (TTS) synthesis subsystem for Prixy.

Features:
- OpenAI TTS (`tts-1` / `tts-1-hd`) for natural studio-quality voice.
- Native macOS `say` synthesis for zero-cost, zero-latency offline playback.
- Real-time speech interruption so user can cut Prixy off at any moment.
"""

from __future__ import annotations

import asyncio
import platform
import subprocess
from abc import ABC, abstractmethod
from typing import Optional

from prixy.config.settings import get_settings
from prixy.core.event_bus import Event, EventType, get_event_bus
from prixy.core.logging import get_logger

try:
    from openai import AsyncOpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

logger = get_logger("voice.tts")


class TTSEngine(ABC):
    """Abstract interface for speech synthesis engines."""

    @abstractmethod
    async def speak(self, text: str) -> None:
        """Synthesize and play the given text."""
        pass

    @abstractmethod
    def stop(self) -> None:
        """Immediately interrupt in-progress speech."""
        pass


class MacOSSynthesisTTS(TTSEngine):
    """Native macOS speech synthesizer using the system 'say' binary.

    Runs 100% offline with zero latency and zero API cost.
    """

    def __init__(self, voice: Optional[str] = None) -> None:
        self.voice = voice or "Samantha"
        self._current_process: Optional[subprocess.Popen] = None

    async def speak(self, text: str) -> None:
        if not text or not text.strip():
            return

        self.stop()
        cmd = ["say", text]
        if self.voice and platform.system() == "Darwin":
            cmd = ["say", "-v", self.voice, text]

        logger.info(f"macOS TTS speaking: \"{text[:60]}...\"")
        word_count = len(text.split())
        dynamic_timeout = max(30.0, word_count * 0.8 + 15.0)

        try:
            # Run in a background thread with an adaptive timeout based on utterance length
            loop = asyncio.get_running_loop()
            self._current_process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            def _wait_proc() -> None:
                proc = self._current_process
                if proc:
                    try:
                        proc.wait(timeout=dynamic_timeout)
                    except subprocess.TimeoutExpired:
                        logger.warning(f"macOS speech synthesis timed out after {dynamic_timeout:.1f}s.")
                        try:
                            proc.terminate()
                        except Exception:
                            pass

            await loop.run_in_executor(None, _wait_proc)
        except Exception as e:
            logger.error(f"Error during macOS speech synthesis: {e}")
        finally:
            self._current_process = None

    def stop(self) -> None:
        if self._current_process and self._current_process.poll() is None:
            logger.info("Interrupting active macOS speech output.")
            try:
                self._current_process.terminate()
            except Exception:
                pass
            self._current_process = None


class OpenAI_TTS(TTSEngine):
    """OpenAI cloud speech synthesis using natural neural voices."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        voice: str = "nova",
        model: str = "tts-1",
    ) -> None:
        self.voice = voice
        self.model = model
        self.api_key = api_key or get_settings().openai_api_key
        self._client: Optional[AsyncOpenAI] = None
        self._fallback = MacOSSynthesisTTS()
        self._is_speaking = False
        self._current_process: Optional[subprocess.Popen] = None

        if self.api_key and HAS_OPENAI:
            self._client = AsyncOpenAI(api_key=self.api_key)

    async def speak(self, text: str) -> None:
        if not text or not text.strip():
            return

        if not self._client:
            logger.info("OpenAI client not configured for TTS. Using macOS fallback.")
            await self._fallback.speak(text)
            return

        logger.info(f"Synthesizing speech via OpenAI TTS ({self.voice}, {self.model}): \"{text[:60]}...\"")
        try:
            self._is_speaking = True
            response = await self._client.audio.speech.create(
                model=self.model,
                voice=self.voice,
                input=text,
                response_format="mp3",
            )
            audio_bytes = response.content

            # Play synthesized MP3 audio via macOS afplay or fallback
            if platform.system() == "Darwin":
                loop = asyncio.get_running_loop()
                # Use afplay via temporary buffer or pipe
                proc = subprocess.Popen(
                    ["afplay", "-"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self._current_process = proc
                await loop.run_in_executor(None, proc.communicate, audio_bytes)
            else:
                await self._fallback.speak(text)

        except Exception as e:
            logger.warning(f"OpenAI TTS synthesis failed ({e}). Falling back to macOS voice.")
            await self._fallback.speak(text)
        finally:
            self._is_speaking = False
            self._current_process = None

    def stop(self) -> None:
        self._is_speaking = False
        self._fallback.stop()
        if self._current_process and self._current_process.poll() is None:
            try:
                self._current_process.terminate()
            except Exception:
                pass


class MockTTS(TTSEngine):
    """Deterministic mock speech synthesizer for automated tests."""

    def __init__(self) -> None:
        self.spoken_texts: list[str] = []
        self._is_speaking = False

    async def speak(self, text: str) -> None:
        self.spoken_texts.append(text)
        logger.info(f"MockTTS spoke: \"{text}\"")

    def stop(self) -> None:
        logger.info("MockTTS stopped.")


class TTSManager:
    """High-level speech controller with event bus synchronization."""

    def __init__(self, engine: Optional[TTSEngine] = None) -> None:
        settings = get_settings()
        self.event_bus = get_event_bus()

        if engine:
            self.engine = engine
        elif settings.openai_base_url and any(k in settings.openai_base_url.lower() for k in ("groq", "ollama", "11434")):
            # Groq & Ollama do not have cloud TTS endpoints; use high-performance native macOS TTS
            self.engine = MacOSSynthesisTTS(voice=settings.voice_name)
        elif settings.openai_api_key and HAS_OPENAI:
            self.engine = OpenAI_TTS(
                api_key=settings.openai_api_key,
                voice=settings.voice_name,
                model=settings.tts_model,
            )
        elif platform.system() == "Darwin":
            self.engine = MacOSSynthesisTTS()
        else:
            self.engine = MockTTS()

    async def speak(self, text: str) -> None:
        """Speak response text, notifying the system state via EventBus."""
        if not text or not text.strip():
            return

        self.event_bus.publish(
            Event(event_type=EventType.SPEAKING_STARTED, payload={"text": text}, source="tts")
        )
        try:
            await self.engine.speak(text)
        finally:
            self.event_bus.publish(
                Event(event_type=EventType.SPEAKING_STOPPED, payload={"text": text}, source="tts")
            )

    def stop(self, publish_event: bool = True) -> None:
        """Immediately interrupt active speech."""
        self.engine.stop()
        if publish_event:
            self.event_bus.publish(
                Event(event_type=EventType.SPEAKING_INTERRUPTED, payload={}, source="tts")
            )

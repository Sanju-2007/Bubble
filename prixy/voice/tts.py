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
        self._stop_requested = False

    async def speak(self, text: str) -> None:
        if not text or not text.strip():
            return

        self._stop_requested = False
        cmd = ["say", text]
        if self.voice and platform.system() == "Darwin":
            cmd = ["say", "-v", self.voice, text]

        logger.info(f"macOS TTS speaking: \"{text[:60]}...\"")
        word_count = len(text.split())
        dynamic_timeout = max(30.0, word_count * 0.8 + 15.0)

        try:
            # Run in a background thread with an adaptive timeout based on utterance length
            loop = asyncio.get_running_loop()
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._current_process = proc

            if self._stop_requested:
                if proc.poll() is None:
                    proc.terminate()
                return

            def _wait_proc() -> None:
                p = self._current_process
                if p:
                    try:
                        p.wait(timeout=dynamic_timeout)
                    except subprocess.TimeoutExpired:
                        logger.warning(f"macOS speech synthesis timed out after {dynamic_timeout:.1f}s.")
                        try:
                            p.terminate()
                        except Exception:
                            pass

            await loop.run_in_executor(None, _wait_proc)
        except asyncio.CancelledError:
            if self._current_process and self._current_process.poll() is None:
                self._current_process.terminate()
            return
        except Exception as e:
            logger.error(f"Error during macOS speech synthesis: {e}")
        finally:
            self._current_process = None

    def stop(self) -> None:
        self._stop_requested = True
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
        self._generation_task: Optional[asyncio.Task] = None
        self._stop_requested = False

        if self.api_key and HAS_OPENAI:
            self._client = AsyncOpenAI(api_key=self.api_key)

    async def speak(self, text: str) -> None:
        if not text or not text.strip():
            return

        self._stop_requested = False

        if not self._client:
            logger.info("OpenAI client not configured for TTS. Using macOS fallback.")
            if not self._stop_requested:
                await self._fallback.speak(text)
            return

        logger.info(f"Synthesizing speech via OpenAI TTS ({self.voice}, {self.model}): \"{text[:60]}...\"")
        try:
            self._is_speaking = True
            # Wrap API request in an explicit task so stop() can cancel it immediately
            create_coro = self._client.audio.speech.create(
                model=self.model,
                voice=self.voice,
                input=text,
                response_format="mp3",
            )
            self._generation_task = asyncio.create_task(create_coro)
            try:
                response = await self._generation_task
            finally:
                self._generation_task = None

            if self._stop_requested:
                logger.info("Speech generation cancelled by stop() request.")
                return

            audio_bytes = response.content

            # Play synthesized MP3 audio via macOS afplay or fallback
            if platform.system() == "Darwin":
                loop = asyncio.get_running_loop()
                proc = subprocess.Popen(
                    ["afplay", "-"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self._current_process = proc
                try:
                    await loop.run_in_executor(None, proc.communicate, audio_bytes)
                except asyncio.CancelledError:
                    if proc.poll() is None:
                        proc.terminate()
                    raise
            else:
                if not self._stop_requested:
                    await self._fallback.speak(text)

        except asyncio.CancelledError:
            logger.info("OpenAI speech synthesis task cancelled.")
            if self._current_process and self._current_process.poll() is None:
                self._current_process.terminate()
            return
        except Exception as e:
            if not self._stop_requested:
                logger.warning(f"OpenAI TTS synthesis failed ({e}). Falling back to macOS voice.")
                await self._fallback.speak(text)
        finally:
            self._is_speaking = False
            self._current_process = None

    def stop(self) -> None:
        self._stop_requested = True
        self._is_speaking = False
        if self._generation_task and not self._generation_task.done():
            self._generation_task.cancel()
            self._generation_task = None
        self._fallback.stop()
        if self._current_process and self._current_process.poll() is None:
            try:
                self._current_process.terminate()
            except Exception:
                pass
            self._current_process = None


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
        self._active_task: Optional[asyncio.Task] = None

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

        self._active_task = asyncio.current_task()
        self.event_bus.publish(
            Event(event_type=EventType.SPEAKING_STARTED, payload={"text": text}, source="tts")
        )
        try:
            await self.engine.speak(text)
        except asyncio.CancelledError:
            logger.info("TTSManager speech cancelled by interruption.")
        finally:
            self._active_task = None
            self.event_bus.publish(
                Event(event_type=EventType.SPEAKING_STOPPED, payload={"text": text}, source="tts")
            )

    def stop(self, publish_event: bool = True) -> None:
        """Immediately interrupt active speech and speech generation."""
        self.engine.stop()
        if self._active_task and not self._active_task.done():
            try:
                loop = asyncio.get_running_loop()
                current = asyncio.current_task(loop)
            except RuntimeError:
                current = None
            if self._active_task != current:
                self._active_task.cancel()
        if publish_event:
            self.event_bus.publish(
                Event(event_type=EventType.SPEAKING_INTERRUPTED, payload={}, source="tts")
            )

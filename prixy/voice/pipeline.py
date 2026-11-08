"""Voice Pipeline Coordinator for Prixy.

Orchestrates audio streaming, real-time VAD speech detection, Whisper STT transcription,
and interruptible TTS synthesis across the system Event Bus.
"""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
from typing import Optional

from prixy.core.event_bus import Event, EventBus, EventType, get_event_bus
from prixy.core.logging import get_logger
from prixy.voice.audio_io import AudioChunk, AudioRecorder
from prixy.voice.hotkey import HotkeyListener
from prixy.voice.stt import STTManager
from prixy.voice.tts import TTSManager
from prixy.voice.vad import VADState, VoiceActivityDetector
from prixy.voice.wake_word import WakeWordManager

logger = get_logger("voice.pipeline")


class VoicePipeline:
    """Central manager orchestrating microphone capture, VAD, STT, and speech output."""

    def __init__(
        self,
        recorder: Optional[AudioRecorder] = None,
        vad: Optional[VoiceActivityDetector] = None,
        stt: Optional[STTManager] = None,
        tts: Optional[TTSManager] = None,
        event_bus: Optional[EventBus] = None,
        enable_hotkey: bool = True,
        enable_wake_word: bool = True,
    ) -> None:
        self.event_bus = event_bus or get_event_bus()
        self.recorder = recorder or AudioRecorder()
        self.vad = vad or VoiceActivityDetector()
        self.stt = stt or STTManager()
        self.tts = tts or TTSManager()
        self.enable_hotkey = enable_hotkey
        self.enable_wake_word = enable_wake_word

        self.hotkey_listener: Optional[HotkeyListener] = None
        if self.enable_hotkey:
            self.hotkey_listener = HotkeyListener(on_trigger=self._on_hotkey_activated)

        self.wake_word_manager: Optional[WakeWordManager] = None
        if self.enable_wake_word:
            self.wake_word_manager = WakeWordManager(recorder=self.recorder, event_bus=self.event_bus)

        self._is_listening = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        # Wire up recorder callback to VAD
        self.recorder.register_callback(self._on_audio_chunk)

        # Wire up EventBus listeners
        self.event_bus.subscribe(EventType.LISTENING_STARTED, self._handle_listening_started)
        self.event_bus.subscribe(EventType.SPEAKING_INTERRUPTED, self._handle_speaking_interrupted)

    def _play_wake_chime(self) -> None:
        """Play immediate activation sound on macOS when wake word triggers."""
        if platform.system() == "Darwin":
            try:
                sound_path = "/System/Library/Sounds/Tink.aiff"
                if not os.path.exists(sound_path):
                    sound_path = "/System/Library/Sounds/Ping.aiff"
                subprocess.Popen(
                    ["afplay", sound_path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                pass

    def _on_hotkey_activated(self) -> None:
        """Triggered from background hotkey thread."""
        logger.info("VoicePipeline received hotkey activation signal.")
        self.start_listening(play_chime=True)

    def _handle_listening_started(self, event: Event) -> None:
        """Handle listening request from EventBus."""
        if not self._is_listening:
            self.start_listening(play_chime=event.source == "wake_word")

    def _handle_speaking_interrupted(self, event: Event) -> None:
        """Handle speech interruption."""
        if event.source != "tts":
            self.tts.stop(publish_event=False)

    def _on_audio_chunk(self, chunk: AudioChunk) -> None:
        """Process real-time audio chunk through VAD."""
        if not self._is_listening:
            return

        state = self.vad.process_chunk(chunk)
        if state == VADState.SPEECH_ENDED:
            logger.info("VAD detected end of user speech. Initiating transcription.")
            self._finalize_turn()

    def start_listening(self, play_chime: bool = False) -> None:
        """Begin listening for user voice command."""
        if self._is_listening:
            return

        if play_chime:
            self._play_wake_chime()

        # Interrupt any speech in progress
        self.tts.stop()

        # Temporarily pause wake-word detection while capturing utterance
        if self.wake_word_manager:
            self.wake_word_manager.stop()

        self._is_listening = True
        self.vad.reset()
        self.recorder.start()
        logger.info("VoicePipeline is now LISTENING for voice input...")

        self.event_bus.publish(
            Event(event_type=EventType.STATE_CHANGED, payload={"state": "listening"}, source="voice")
        )

    def stop_listening(self) -> None:
        """Manually stop listening."""
        if not self._is_listening:
            return

        self._is_listening = False
        self.recorder.stop()
        logger.info("VoicePipeline stopped listening.")

        self.event_bus.publish(
            Event(event_type=EventType.LISTENING_STOPPED, payload={}, source="voice")
        )

    def _finalize_turn(self) -> None:
        """Stop recorder, fetch WAV buffer, and dispatch transcription asynchronously."""
        self.stop_listening()
        wav_bytes = self.recorder.get_recorded_wav()

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._transcribe_and_dispatch(wav_bytes))
        except RuntimeError:
            # If no running loop in current thread, run synchronously or schedule
            asyncio.run(self._transcribe_and_dispatch(wav_bytes))

    async def _transcribe_and_dispatch(self, wav_bytes: bytes) -> None:
        """Transcribe speech audio and notify system."""
        self.event_bus.publish(
            Event(event_type=EventType.STATE_CHANGED, payload={"state": "thinking"}, source="voice")
        )

        try:
            transcript = await self.stt.transcribe(wav_bytes)
            if transcript and transcript.strip():
                logger.info(f"User voice command: \"{transcript}\"")
                self.event_bus.publish(
                    Event(
                        event_type=EventType.SPEECH_TRANSCRIBED,
                        payload={"text": transcript},
                        source="voice",
                    )
                )
            else:
                logger.info("No audible speech recognized.")
                self.event_bus.publish(
                    Event(
                        event_type=EventType.STATE_CHANGED,
                        payload={"state": "idle", "message": "No speech detected."},
                        source="voice",
                    )
                )
        except Exception as e:
            logger.error(f"Error during voice turn transcription: {e}")
            self.event_bus.publish(
                Event(
                    event_type=EventType.ERROR_OCCURRED,
                    payload={"error": str(e)},
                    source="voice",
                )
            )

        finally:
            # Resume wake-word background listening
            if self.wake_word_manager and self.wake_word_manager.is_enabled:
                self.wake_word_manager.start()

    async def speak(self, text: str) -> None:
        """Speak out loud through TTS."""
        await self.tts.speak(text)

    def start(self) -> None:
        """Start background listeners (hotkey and local wake word)."""
        if self.hotkey_listener:
            self.hotkey_listener.start()
        if self.wake_word_manager and self.wake_word_manager.is_enabled:
            self.recorder.start()
            self.wake_word_manager.start()
        logger.info("VoicePipeline initialized and ready.")

    def stop(self) -> None:
        """Stop all audio streams and hotkey listeners."""
        self.stop_listening()
        self.tts.stop()
        if self.wake_word_manager:
            self.wake_word_manager.stop()
        if self.hotkey_listener:
            self.hotkey_listener.stop()
        logger.info("VoicePipeline shutdown.")

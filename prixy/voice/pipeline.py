"""Voice Pipeline Coordinator for Prixy.

Orchestrates audio streaming, real-time VAD speech detection, Whisper STT transcription,
and interruptible TTS synthesis across the system Event Bus.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from prixy.core.event_bus import Event, EventBus, EventType, get_event_bus
from prixy.core.logging import get_logger
from prixy.voice.audio_io import AudioChunk, AudioRecorder
from prixy.voice.hotkey import HotkeyListener
from prixy.voice.stt import STTManager
from prixy.voice.tts import TTSManager
from prixy.voice.vad import VADState, VoiceActivityDetector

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
    ) -> None:
        self.event_bus = event_bus or get_event_bus()
        self.recorder = recorder or AudioRecorder()
        self.vad = vad or VoiceActivityDetector()
        self.stt = stt or STTManager()
        self.tts = tts or TTSManager()
        self.enable_hotkey = enable_hotkey

        self.hotkey_listener: Optional[HotkeyListener] = None
        if self.enable_hotkey:
            self.hotkey_listener = HotkeyListener(on_trigger=self._on_hotkey_activated)

        self._is_listening = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        # Wire up recorder callback to VAD
        self.recorder.register_callback(self._on_audio_chunk)

        # Wire up EventBus listeners
        self.event_bus.subscribe(EventType.LISTENING_STARTED, self._handle_listening_started)
        self.event_bus.subscribe(EventType.SPEAKING_INTERRUPTED, self._handle_speaking_interrupted)

    def _on_hotkey_activated(self) -> None:
        """Triggered from background hotkey thread."""
        logger.info("VoicePipeline received hotkey activation signal.")
        self.start_listening()

    def _handle_listening_started(self, event: Event) -> None:
        """Handle listening request from EventBus."""
        if not self._is_listening:
            self.start_listening()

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

    def start_listening(self) -> None:
        """Begin listening for user voice command."""
        if self._is_listening:
            return

        # Interrupt any speech in progress
        self.tts.stop()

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

    async def speak(self, text: str) -> None:
        """Speak out loud through TTS."""
        await self.tts.speak(text)

    def start(self) -> None:
        """Start background listeners (such as hotkey)."""
        if self.hotkey_listener:
            self.hotkey_listener.start()
        logger.info("VoicePipeline initialized and ready.")

    def stop(self) -> None:
        """Stop all audio streams and hotkey listeners."""
        self.stop_listening()
        self.tts.stop()
        if self.hotkey_listener:
            self.hotkey_listener.stop()
        logger.info("VoicePipeline shutdown.")

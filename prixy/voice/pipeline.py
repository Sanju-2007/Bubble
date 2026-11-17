"""Voice Pipeline Coordinator for Prixy.

Orchestrates audio streaming, real-time VAD speech detection, Whisper STT transcription,
and interruptible TTS synthesis across the system Event Bus.
"""

from __future__ import annotations

import asyncio
from collections import deque
import os
import platform
import subprocess
import threading
import time
from typing import Optional

from prixy.core.event_bus import Event, EventBus, EventType, get_event_bus
from prixy.core.logging import get_logger
from prixy.voice.audio_io import AudioChunk, AudioRecorder, pcm_to_wav_bytes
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
            # Activation is delivered through EventBus; the event handler below
            # marshals it to the asyncio/Qt thread before changing UI state.
            self.hotkey_listener = HotkeyListener()

        self.wake_word_manager: Optional[WakeWordManager] = None
        if self.enable_wake_word:
            self.wake_word_manager = WakeWordManager(recorder=self.recorder, event_bus=self.event_bus)

        self._is_listening = False
        self._is_speaking = False
        self._is_muted = False
        self._state_lock = threading.RLock()
        self._main_loop: Optional[asyncio.AbstractEventLoop] = None
        try:
            self._main_loop = asyncio.get_running_loop()
        except RuntimeError:
            pass

        self._active_utterance_chunks: list[bytes] = []
        self._preroll_buffer: deque[bytes] = deque(maxlen=28)
        self._listening_start_time: float = 0.0

        # Wire up recorder callback to VAD
        self.recorder.register_callback(self._on_audio_chunk)

        # Wire up EventBus listeners and track for clean disposal
        self._subscribed_events = [
            (EventType.LISTENING_STARTED, self._handle_listening_started),
            (EventType.SPEAKING_STARTED, self._handle_speaking_started),
            (EventType.SPEAKING_STOPPED, self._handle_speaking_stopped),
            (EventType.SPEAKING_INTERRUPTED, self._handle_speaking_interrupted),
        ]
        for ev_type, handler in self._subscribed_events:
            self.event_bus.subscribe(ev_type, handler)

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
        loop = self._main_loop
        if loop and loop.is_running():
            loop.call_soon_threadsafe(self.start_listening, True)
        else:
            self.start_listening(play_chime=True)

    def _handle_listening_started(self, event: Event) -> None:
        """Handle listening request from EventBus."""
        loop = self._main_loop
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if loop and loop.is_running() and current_loop is not loop:
            loop.call_soon_threadsafe(self._start_from_event, event)
            return
        self._start_from_event(event)

    def _start_from_event(self, event: Event) -> None:
        if not self._is_listening:
            self.start_listening(play_chime=event.source == "wake_word")

    def _handle_speaking_started(self, event: Event) -> None:
        """Pause wake word detection while assistant speaks to prevent hearing its own voice."""
        self._is_speaking = True
        if self.wake_word_manager:
            self.wake_word_manager.stop()

    def _handle_speaking_stopped(self, event: Event) -> None:
        """Resume wake word detection after speech output with brief grace period for room echo."""
        self._is_speaking = False
        loop = self._main_loop
        if loop and loop.is_running():
            loop.call_later(0.6, self._resume_wake_word_if_idle)
        else:
            self._resume_wake_word_if_idle()

    def _resume_wake_word_if_idle(self) -> None:
        with self._state_lock:
            if not self._is_speaking and not self._is_listening:
                if self.wake_word_manager and self.wake_word_manager.is_enabled:
                    self.wake_word_manager.start()

    def _handle_speaking_interrupted(self, event: Event) -> None:
        """Handle speech interruption."""
        if event.source != "tts":
            self.tts.stop(publish_event=False)

    def _on_audio_chunk(self, chunk: AudioChunk) -> None:
        """Process real-time audio chunk through VAD."""
        with self._state_lock:
            if not self._is_listening:
                self._preroll_buffer.append(chunk.pcm_data)
                return

            self._active_utterance_chunks.append(chunk.pcm_data)
            now = time.time()
            elapsed = now - self._listening_start_time

            # Safeguard 1: Silence timeout (no speech started after 6 seconds)
            if elapsed > 6.0 and self.vad.current_state == VADState.SILENCE:
                logger.info("Voice listening turn timed out with no detected speech.")
                self.stop_listening()
                if self.wake_word_manager and self.wake_word_manager.is_enabled:
                    self.wake_word_manager.start()
                self.event_bus.publish(
                    Event(event_type=EventType.STATE_CHANGED, payload={"state": "idle", "message": "No speech detected."}, source="voice")
                )
                return

            # Safeguard 2: Hard maximum turn duration (continuous speech or noise cap at 15.0 seconds)
            if elapsed >= 15.0:
                logger.info(f"Hard maximum turn duration reached ({elapsed:.1f}s). Finalizing turn.")
                self._finalize_turn()
                return

            state = self.vad.process_chunk(chunk)
            if state == VADState.SPEECH_ENDED:
                logger.info("VAD detected end of user speech. Initiating transcription.")
                self._finalize_turn()

    def start_listening(self, play_chime: bool = False) -> None:
        """Begin listening for user voice command."""
        with self._state_lock:
            if self._is_muted:
                self.event_bus.publish(
                    Event(
                        event_type=EventType.STATE_CHANGED,
                        payload={"state": "muted", "message": "Unmute Prixy to use voice input."},
                        source="voice",
                    )
                )
                return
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
            # Prepend recent pre-roll buffer so words spoken with wake-word aren't clipped
            self._active_utterance_chunks = list(self._preroll_buffer)
            self._preroll_buffer.clear()
            self._listening_start_time = time.time()
            self.vad.reset()

            if not self.recorder._is_recording and not self.recorder.start():
                self._is_listening = False
                self._active_utterance_chunks.clear()
                message = "Microphone unavailable. Check Prixy’s microphone permission and input device."
                logger.error(message)
                self.event_bus.publish(
                    Event(event_type=EventType.ERROR_OCCURRED, payload={"error": message}, source="voice")
                )
                self.event_bus.publish(
                    Event(event_type=EventType.STATE_CHANGED, payload={"state": "idle", "message": message}, source="voice")
                )
                return

            logger.info("VoicePipeline is now LISTENING for voice input...")
            self.event_bus.publish(
                Event(event_type=EventType.STATE_CHANGED, payload={"state": "listening"}, source="voice")
            )

    def stop_listening(self) -> None:
        """Stop listening for speech utterance (keeps mic stream open for wake word)."""
        with self._state_lock:
            if not self._is_listening:
                return
            self._is_listening = False

        logger.info("VoicePipeline stopped listening for utterance.")
        self.event_bus.publish(
            Event(event_type=EventType.LISTENING_STOPPED, payload={}, source="voice")
        )

    def _finalize_turn(self) -> None:
        """Stop utterance recording, package WAV buffer, and dispatch transcription asynchronously."""
        with self._state_lock:
            if not self._is_listening:
                return
            self._is_listening = False

            if not self._active_utterance_chunks:
                logger.warning("Voice turn finalized but active utterance buffer was empty.")
                self.event_bus.publish(
                    Event(event_type=EventType.STATE_CHANGED, payload={"state": "idle"}, source="voice")
                )
                if self.wake_word_manager and self.wake_word_manager.is_enabled and not self._is_speaking:
                    self.wake_word_manager.start()
                return

            raw_pcm = b"".join(self._active_utterance_chunks)
            self._active_utterance_chunks.clear()

        wav_bytes = pcm_to_wav_bytes(raw_pcm, self.recorder.sample_rate)

        # Dispatch onto the main event loop safely across thread boundaries
        if self._main_loop and self._main_loop.is_running():
            asyncio.run_coroutine_threadsafe(self._transcribe_and_dispatch(wav_bytes), self._main_loop)
        else:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self._transcribe_and_dispatch(wav_bytes))
            except RuntimeError:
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
                await self.event_bus.publish_async(
                    Event(
                        event_type=EventType.SPEECH_TRANSCRIBED,
                        payload={"text": transcript},
                        source="voice",
                    )
                )
            else:
                logger.info("No audible speech recognized (silence).")
                self.event_bus.publish(
                    Event(
                        event_type=EventType.STATE_CHANGED,
                        payload={"state": "idle", "message": "No speech detected."},
                        source="voice",
                    )
                )
        except Exception as e:
            logger.error(f"Speech recognition failed: {e}")
            self.event_bus.publish(
                Event(
                    event_type=EventType.ERROR_OCCURRED,
                    payload={"error": f"Speech recognition failed: {e}"},
                    source="voice",
                )
            )
            # Ensure UI returns to ready state on error path with recovery message
            self.event_bus.publish(
                Event(
                    event_type=EventType.STATE_CHANGED,
                    payload={"state": "idle", "message": "Speech recognition failed. Please try again."},
                    source="voice",
                )
            )
        finally:
            with self._state_lock:
                if not self._is_speaking and not self._is_listening:
                    if self.wake_word_manager and self.wake_word_manager.is_enabled:
                        self.wake_word_manager.start()

    async def speak(self, text: str) -> None:
        """Speak out loud through TTS."""
        await self.tts.speak(text)

    async def trigger_listen_once(self) -> None:
        """Toggle a single voice turn from the desktop orb."""
        if self._is_listening:
            self._finalize_turn()
            return
        self.start_listening()

    def pause_wake_word(self) -> None:
        """Mute microphone capture from the system tray."""
        with self._state_lock:
            self._is_muted = True
            self._is_listening = False
            self._active_utterance_chunks.clear()
            self._preroll_buffer.clear()
            if self.wake_word_manager:
                self.wake_word_manager.stop()
        # Do not stop PortAudio while holding _state_lock: it can wait for an
        # in-flight audio callback that needs the same lock to return.
        self.recorder.stop()
        self.event_bus.publish(
            Event(event_type=EventType.STATE_CHANGED, payload={"state": "muted"}, source="voice")
        )

    def resume_wake_word(self) -> None:
        """Unmute microphone capture and resume ambient detection if enabled."""
        with self._state_lock:
            self._is_muted = False
            if self.wake_word_manager and self.wake_word_manager.is_enabled:
                if not self.recorder.start():
                    message = "Microphone unavailable. Check Prixy’s microphone permission and input device."
                    self.event_bus.publish(
                        Event(event_type=EventType.ERROR_OCCURRED, payload={"error": message}, source="voice")
                    )
                    self.event_bus.publish(
                        Event(event_type=EventType.STATE_CHANGED, payload={"state": "idle", "message": message}, source="voice")
                    )
                    return
                self.wake_word_manager.start()
        self.event_bus.publish(
            Event(event_type=EventType.STATE_CHANGED, payload={"state": "idle"}, source="voice")
        )

    def set_wake_word_enabled(self, enabled: bool) -> None:
        """Apply wake detection preference immediately."""
        if not self.wake_word_manager:
            return
        self.wake_word_manager.set_enabled(enabled)
        if not enabled:
            self.wake_word_manager.stop()
            if not self._is_listening:
                self.recorder.stop()
            return
        if self._is_muted or self._is_listening or self._is_speaking:
            return
        if self.recorder.start():
            self.wake_word_manager.start()
        else:
            self.event_bus.publish(
                Event(
                    event_type=EventType.ERROR_OCCURRED,
                    payload={"error": "Ambient listening could not start because the microphone is unavailable."},
                    source="voice",
                )
            )

    def start(self) -> None:
        """Start background listeners (hotkey and local wake word)."""
        try:
            self._main_loop = asyncio.get_running_loop()
        except RuntimeError:
            pass

        if self.hotkey_listener:
            self.hotkey_listener.start()
        if self.wake_word_manager and self.wake_word_manager.is_enabled:
            if self.recorder.start():
                self.wake_word_manager.start()
            else:
                message = "Ambient listening could not start because the microphone is unavailable."
                logger.error(message)
                self.event_bus.publish(
                    Event(event_type=EventType.ERROR_OCCURRED, payload={"error": message}, source="voice")
                )
        logger.info("VoicePipeline initialized and ready.")

    def stop(self) -> None:
        """Stop all audio streams, TTS, background listeners, and unregister callbacks."""
        logger.info("VoicePipeline shutting down...")

        # 1. Stop active listening
        try:
            self.stop_listening()
        except Exception as e:
            logger.warning(f"Error stopping listening during shutdown: {e}")

        with self._state_lock:
            self._is_muted = True
            self._active_utterance_chunks.clear()
            self._preroll_buffer.clear()

        # 2. Stop TTS output
        try:
            self.tts.stop()
        except Exception as e:
            logger.warning(f"Error stopping TTS during shutdown: {e}")

        # 3. Stop wake word manager
        if self.wake_word_manager:
            try:
                self.wake_word_manager.stop()
            except Exception as e:
                logger.warning(f"Error stopping wake word manager during shutdown: {e}")

        # 4. Stop hotkey listener
        if self.hotkey_listener:
            try:
                self.hotkey_listener.stop()
            except Exception as e:
                logger.warning(f"Error stopping hotkey listener during shutdown: {e}")

        # 5. Unregister audio callback from recorder
        try:
            self.recorder.unregister_callback(self._on_audio_chunk)
        except Exception as e:
            logger.warning(f"Error unregistering recorder callback: {e}")

        # 6. STOP the recorder hardware stream (ALWAYS guaranteed)
        try:
            self.recorder.stop()
        except Exception as e:
            logger.error(f"Error stopping microphone recorder: {e}")

        # 7. Unsubscribe all EventBus listeners
        for ev_type, handler in getattr(self, "_subscribed_events", []):
            try:
                self.event_bus.unsubscribe(ev_type, handler)
            except Exception as e:
                logger.warning(f"Error unsubscribing event listener: {e}")

        logger.info("VoicePipeline shutdown complete.")

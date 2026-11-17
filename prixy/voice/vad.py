"""Voice Activity Detection (VAD) for natural turn-taking in Prixy.

Monitors real-time audio streams to detect when the user begins speaking
and when they have completed their utterance, eliminating rigid recording timers.
"""

from __future__ import annotations

import time
from enum import Enum
from typing import Optional

from prixy.core.logging import get_logger
from prixy.voice.audio_io import AudioChunk

logger = get_logger("voice.vad")


class VADState(str, Enum):
    """Voice activity detection states."""

    SILENCE = "silence"
    SPEECH_STARTED = "speech_started"
    SPEAKING = "speaking"
    SPEECH_ENDED = "speech_ended"


class VoiceActivityDetector:
    """Robust, adaptive Voice Activity Detector based on energy and silence duration."""

    def __init__(
        self,
        energy_threshold: float = 0.015,
        silence_duration_seconds: float = 0.9,
        min_speech_duration_seconds: float = 0.3,
        max_speech_duration_seconds: float = 15.0,
    ) -> None:
        self.energy_threshold = energy_threshold
        self.silence_duration_seconds = silence_duration_seconds
        self.min_speech_duration_seconds = min_speech_duration_seconds
        self.max_speech_duration_seconds = max_speech_duration_seconds

        self._state = VADState.SILENCE
        self._speech_start_time: Optional[float] = None
        self._last_speech_time: Optional[float] = None
        self._speech_chunks_count: int = 0

    @property
    def current_state(self) -> VADState:
        return self._state

    def reset(self) -> None:
        """Reset the detector state for a new conversational turn."""
        self._state = VADState.SILENCE
        self._speech_start_time = None
        self._last_speech_time = None
        self._speech_chunks_count = 0

    def process_chunk(self, chunk: AudioChunk) -> VADState:
        """Evaluate an incoming audio chunk and return the updated detection state."""
        now = time.time()
        is_voice = chunk.rms_energy >= self.energy_threshold

        if self._state == VADState.SILENCE:
            if is_voice:
                self._speech_start_time = now
                self._last_speech_time = now
                self._speech_chunks_count = 1
                self._state = VADState.SPEECH_STARTED
                logger.debug(f"Speech onset detected (RMS={chunk.rms_energy:.4f})")
                return self._state
            return VADState.SILENCE

        elif self._state in (VADState.SPEECH_STARTED, VADState.SPEAKING):
            self._speech_chunks_count += 1
            speech_duration = now - (self._speech_start_time or now)

            # Check maximum recording duration on EVERY chunk to prevent infinite recording in continuous noise
            if speech_duration >= self.max_speech_duration_seconds:
                logger.info(
                    f"Speech cutoff: maximum recording duration reached ({speech_duration:.2f}s >= {self.max_speech_duration_seconds:.2f}s)."
                )
                self._state = VADState.SPEECH_ENDED
                return self._state

            if is_voice:
                self._last_speech_time = now
                self._state = VADState.SPEAKING
            else:
                # User might be pausing or finished speaking
                time_since_speech = now - (self._last_speech_time or now)

                # Check if silence threshold exceeded
                if time_since_speech >= self.silence_duration_seconds:
                    if speech_duration >= self.min_speech_duration_seconds:
                        logger.info(
                            f"Speech completion detected. (Duration={speech_duration:.2f}s, Silence={time_since_speech:.2f}s)"
                        )
                        self._state = VADState.SPEECH_ENDED
                        return self._state
                    else:
                        # Too short (e.g. noise spike or click), revert to silence
                        logger.debug("Sound discarded: shorter than minimum speech duration.")
                        self.reset()
                        return VADState.SILENCE

            return self._state

        elif self._state == VADState.SPEECH_ENDED:
            return VADState.SPEECH_ENDED

        return self._state


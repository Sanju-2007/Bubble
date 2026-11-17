"""Audio Input/Output subsystem for Prixy.

Captures microphone audio streams at 16kHz mono (standard for Whisper, VAD, and wake-words)
and handles audio playback with instant interruption support.
"""

from __future__ import annotations

import asyncio
import io
import math
import struct
import threading
import wave
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from prixy.core.logging import get_logger

try:
    import sounddevice as sd  # type: ignore
    HAS_SOUNDDEVICE = True
except (ImportError, OSError):
    HAS_SOUNDDEVICE = False

logger = get_logger("voice.audio_io")

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_CHANNELS = 1
DEFAULT_CHUNK_SIZE = 512  # ~32ms per chunk at 16kHz


@dataclass
class AudioChunk:
    """A slice of streaming audio data."""

    pcm_data: bytes
    numpy_data: np.ndarray
    rms_energy: float
    sample_rate: int = DEFAULT_SAMPLE_RATE


def compute_rms(samples: np.ndarray) -> float:
    """Compute the Root-Mean-Square (RMS) audio energy level."""
    if len(samples) == 0:
        return 0.0
    mean_sq = np.mean(np.square(samples, dtype=np.float64))
    if mean_sq <= 0.0:
        return 0.0
    return float(np.sqrt(mean_sq))


def pcm_to_wav_bytes(pcm_data: bytes, sample_rate: int = DEFAULT_SAMPLE_RATE, channels: int = 1) -> bytes:
    """Wrap raw 16-bit PCM bytes into an in-memory WAV file for API submission."""
    wav_io = io.BytesIO()
    with wave.open(wav_io, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_data)
    return wav_io.getvalue()


class AudioRecorder:
    """Manages microphone input capture and chunk streaming."""

    def __init__(
        self,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        mock_mode: bool = False,
        buffer_duration_seconds: float = 30.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self.mock_mode = mock_mode
        self.buffer_duration_seconds = max(1.0, buffer_duration_seconds)
        self._stream: Optional[sd.InputStream] = None
        self._is_recording = False
        self._chunk_callbacks: list[Callable[[AudioChunk], None]] = []
        self._callbacks_lock = threading.Lock()

        # Fixed bounded ring buffer prevents memory leak during prolonged ambient listening
        max_chunks = max(10, int(self.buffer_duration_seconds * self.sample_rate / self.chunk_size))
        self._buffer: deque[bytes] = deque(maxlen=max_chunks)

        if self.mock_mode:
            logger.info("AudioRecorder running in mock mode (no physical audio device required).")

    def register_callback(self, callback: Callable[[AudioChunk], None]) -> None:
        """Register a subscriber callback that receives each audio chunk."""
        with self._callbacks_lock:
            if callback not in self._chunk_callbacks:
                self._chunk_callbacks.append(callback)

    def unregister_callback(self, callback: Callable[[AudioChunk], None]) -> None:
        """Remove a chunk subscriber callback."""
        with self._callbacks_lock:
            if callback in self._chunk_callbacks:
                self._chunk_callbacks.remove(callback)

    def _audio_callback(
        self, indata: np.ndarray, frames: int, time_info: Any, status: sd.CallbackFlags
    ) -> None:
        """Internal callback invoked by sounddevice for each hardware audio buffer."""
        if status:
            logger.warning(f"Audio stream status flag: {status}")

        # Flatten to 1D mono float32 array
        samples = indata[:, 0] if indata.ndim > 1 else indata
        rms = compute_rms(samples)

        # Convert float32 [-1.0, 1.0] to 16-bit PCM bytes
        scaled = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
        pcm_bytes = scaled.tobytes()

        self._buffer.append(pcm_bytes)
        chunk = AudioChunk(
            pcm_data=pcm_bytes,
            numpy_data=samples,
            rms_energy=rms,
            sample_rate=self.sample_rate,
        )

        with self._callbacks_lock:
            callbacks = list(self._chunk_callbacks)

        for cb in callbacks:
            try:
                cb(chunk)
            except Exception as e:
                logger.error(f"Error in audio chunk callback: {e}")

    def start(self) -> bool:
        """Start capturing audio from the default microphone."""
        if self._is_recording:
            return True

        self._buffer.clear()
        if self.mock_mode:
            self._is_recording = True
            logger.info("AudioRecorder started (mock mode).")
            return True

        if not HAS_SOUNDDEVICE:
            logger.error("Microphone input is unavailable because sounddevice could not be loaded.")
            self._is_recording = False
            return False

        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=DEFAULT_CHANNELS,
                dtype="float32",
                blocksize=self.chunk_size,
                callback=self._audio_callback,
            )
            self._stream.start()
            self._is_recording = True
            logger.info(f"Microphone stream started (rate={self.sample_rate}Hz, chunk={self.chunk_size})")
            return True
        except Exception as e:
            logger.error(f"Failed to start microphone stream: {e}")
            if self._stream is not None:
                try:
                    self._stream.close()
                except Exception:
                    pass
                finally:
                    self._stream = None
            self._is_recording = False
            return False

    @property
    def is_recording(self) -> bool:
        """Return whether audio capture is actively running."""
        return self._is_recording

    def clear_buffer(self) -> None:
        """Clear recorded audio chunks from buffer to free memory."""
        self._buffer.clear()

    def stop(self, clear_buffer: bool = True) -> None:
        """Stop capturing audio and optionally release buffer."""
        if clear_buffer:
            self._buffer.clear()
        if not self._is_recording:
            return

        self._is_recording = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as e:
                logger.warning(f"Error closing audio stream: {e}")
            finally:
                self._stream = None
        logger.info("Microphone stream stopped.")

    def get_recorded_pcm(self) -> bytes:
        """Retrieve all accumulated PCM bytes since the stream started."""
        return b"".join(self._buffer)

    def get_recorded_wav(self) -> bytes:
        """Retrieve all accumulated audio encoded as WAV bytes."""
        return pcm_to_wav_bytes(self.get_recorded_pcm(), self.sample_rate, DEFAULT_CHANNELS)

    def feed_mock_chunk(self, chunk_samples: np.ndarray) -> None:
        """Simulate incoming audio frames (for automated testing)."""
        rms = compute_rms(chunk_samples)
        scaled = np.clip(chunk_samples * 32767.0, -32768, 32767).astype(np.int16)
        pcm_bytes = scaled.tobytes()
        self._buffer.append(pcm_bytes)
        chunk = AudioChunk(
            pcm_data=pcm_bytes,
            numpy_data=chunk_samples,
            rms_energy=rms,
            sample_rate=self.sample_rate,
        )
        for cb in self._chunk_callbacks:
            cb(chunk)


class AudioPlayer:
    """Manages audio playback with support for instant interruption."""

    def __init__(self, mock_mode: bool = False) -> None:
        self.mock_mode = mock_mode or not HAS_SOUNDDEVICE
        self._is_playing = False

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    def play_numpy(self, samples: np.ndarray, sample_rate: int = DEFAULT_SAMPLE_RATE) -> None:
        """Play in-memory audio samples."""
        if self.mock_mode:
            logger.info(f"AudioPlayer (mock) playing {len(samples)} samples at {sample_rate}Hz.")
            return

        try:
            self._is_playing = True
            sd.play(samples, samplerate=sample_rate)
            sd.wait()
        except Exception as e:
            logger.error(f"Error during audio playback: {e}")
        finally:
            self._is_playing = False

    def stop(self) -> None:
        """Interrupt and halt all active playback immediately."""
        if not self.mock_mode and HAS_SOUNDDEVICE:
            try:
                sd.stop()
            except Exception as e:
                logger.warning(f"Error stopping playback: {e}")
        self._is_playing = False
        logger.info("Audio playback interrupted/stopped.")


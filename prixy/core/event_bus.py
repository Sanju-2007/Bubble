"""Asynchronous, thread-safe Event Bus for Prixy.

Coordinates communication between Voice, Brain, UI, Integrations, and Action layers
without tight coupling.
"""

from __future__ import annotations

import asyncio
import inspect
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Coroutine, Union

from prixy.core.logging import get_logger

logger = get_logger("event_bus")


class EventType(str, Enum):
    """Enumeration of all system event types within Prixy."""

    # Voice / Audio Events
    WAKE_WORD_DETECTED = "wake_word_detected"
    LISTENING_STARTED = "listening_started"
    LISTENING_STOPPED = "listening_stopped"
    AUDIO_BUFFER_RECORDED = "audio_buffer_recorded"
    SPEECH_TRANSCRIBED = "speech_transcribed"

    # AI Reasoning Events
    THINKING_STARTED = "thinking_started"
    LLM_STREAM_TOKEN = "llm_stream_token"
    LLM_RESPONSE_READY = "llm_response_ready"

    # Speech Output Events
    SPEAKING_STARTED = "speaking_started"
    SPEAKING_STOPPED = "speaking_stopped"
    SPEAKING_INTERRUPTED = "speaking_interrupted"

    # Action & Tool Execution Events
    ACTION_REQUESTED = "action_requested"
    ACTION_CONFIRMATION_REQUIRED = "action_confirmation_required"
    ACTION_CONFIRMED = "action_confirmed"
    ACTION_CANCELLED = "action_cancelled"
    ACTION_EXECUTED = "action_executed"
    ACTION_FAILED = "action_failed"

    # UI / System State
    STATE_CHANGED = "state_changed"
    SYSTEM_NOTIFICATION = "system_notification"
    ERROR_OCCURRED = "error_occurred"


@dataclass
class Event:
    """An event dispatched through the Prixy Event Bus."""

    event_type: Union[EventType, str]
    payload: dict[str, Any] = field(default_factory=dict)
    source: str = "core"
    timestamp: float = field(default_factory=time.time)

    def get(self, key: str, default: Any = None) -> Any:
        """Convenience accessor for payload values."""
        return self.payload.get(key, default)


EventListener = Callable[[Event], Union[None, Coroutine[Any, Any, None]]]


class EventBus:
    """Thread-safe event bus supporting synchronous and asynchronous subscribers."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventListener]] = defaultdict(list)
        self._thread_lock = threading.RLock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def _get_loop(self) -> asyncio.AbstractEventLoop | None:
        """Safely fetch the active event loop if available."""
        try:
            return asyncio.get_running_loop()
        except RuntimeError:
            return None

    def subscribe(self, event_type: Union[EventType, str], listener: EventListener) -> None:
        """Register a callback for a specific event type."""
        key = event_type.value if isinstance(event_type, EventType) else str(event_type)
        with self._thread_lock:
            if listener not in self._subscribers[key]:
                self._subscribers[key].append(listener)
                logger.debug(f"Subscribed {listener.__name__ if hasattr(listener, '__name__') else listener} to '{key}'")

    def unsubscribe(self, event_type: Union[EventType, str], listener: EventListener) -> None:
        """Unregister a callback from an event type."""
        key = event_type.value if isinstance(event_type, EventType) else str(event_type)
        with self._thread_lock:
            if listener in self._subscribers[key]:
                self._subscribers[key].remove(listener)

    async def publish_async(self, event: Event) -> None:
        """Dispatch an event asynchronously to all registered listeners."""
        self._loop = asyncio.get_running_loop()
        key = event.event_type.value if isinstance(event.event_type, EventType) else str(event.event_type)
        with self._thread_lock:
            listeners = list(self._subscribers.get(key, []))

        for listener in listeners:
            try:
                if inspect.iscoroutinefunction(listener):
                    await listener(event)
                else:
                    listener(event)
            except Exception as e:
                logger.error(f"Error executing listener {listener} for event '{key}': {e}", exc_info=True)

    def publish(self, event: Event) -> None:
        """Dispatch an event synchronously to sync listeners and schedule async listeners."""
        key = event.event_type.value if isinstance(event.event_type, EventType) else str(event.event_type)
        with self._thread_lock:
            listeners = list(self._subscribers.get(key, []))

        current_loop = self._get_loop()
        if current_loop is not None:
            self._loop = current_loop
        loop = current_loop or self._loop

        for listener in listeners:
            try:
                if inspect.iscoroutinefunction(listener):
                    if loop and loop.is_running():
                        if loop is self._get_loop():
                            loop.create_task(listener(event))
                        else:
                            loop.call_soon_threadsafe(
                                lambda l=listener, ev=event: loop.create_task(l(ev))
                            )
                    else:
                        asyncio.run(listener(event))
                else:
                    listener(event)
            except Exception as e:
                logger.error(f"Error executing listener {listener} for event '{key}': {e}", exc_info=True)


_global_event_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    """Retrieve the singleton EventBus instance."""
    global _global_event_bus
    if _global_event_bus is None:
        _global_event_bus = EventBus()
    return _global_event_bus


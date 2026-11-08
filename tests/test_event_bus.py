"""Unit tests for the Prixy Event Bus."""

import asyncio
import unittest

from prixy.core.event_bus import Event, EventBus, EventType


class TestEventBus(unittest.IsolatedAsyncioTestCase):
    """Test suite for event bus pub/sub mechanics."""

    async def test_sync_subscriber(self) -> None:
        bus = EventBus()
        received = []

        def handle_event(evt: Event) -> None:
            received.append(evt.get("msg"))

        bus.subscribe(EventType.STATE_CHANGED, handle_event)
        await bus.publish_async(Event(event_type=EventType.STATE_CHANGED, payload={"msg": "hello"}))

        self.assertEqual(received, ["hello"])

    async def test_async_subscriber(self) -> None:
        bus = EventBus()
        received = []

        async def handle_event(evt: Event) -> None:
            await asyncio.sleep(0.01)
            received.append(evt.get("value"))

        bus.subscribe(EventType.SPEECH_TRANSCRIBED, handle_event)
        await bus.publish_async(Event(event_type=EventType.SPEECH_TRANSCRIBED, payload={"value": 42}))

        self.assertEqual(received, [42])

    async def test_unsubscription(self) -> None:
        bus = EventBus()
        counts = {"val": 0}

        def increment(evt: Event) -> None:
            counts["val"] += 1

        bus.subscribe(EventType.THINKING_STARTED, increment)
        await bus.publish_async(Event(event_type=EventType.THINKING_STARTED))
        self.assertEqual(counts["val"], 1)

        bus.unsubscribe(EventType.THINKING_STARTED, increment)
        await bus.publish_async(Event(event_type=EventType.THINKING_STARTED))
        self.assertEqual(counts["val"], 1)


if __name__ == "__main__":
    unittest.main()


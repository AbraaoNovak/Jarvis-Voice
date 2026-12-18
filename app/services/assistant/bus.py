"""Delivers assistant events to every connected client.

Each subscriber has its own bounded queue, so a slow client never slows the
assistant down. Microphone levels are disposable and are simply skipped when a
queue is full; losing any other event would leave the client with a wrong
picture, so the subscriber is marked as lagging and should reconnect (the
assistant sends a fresh snapshot on connection).
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterator

from app.services.assistant.events import Event, LevelEvent

DEFAULT_QUEUE_SIZE = 256


class Subscription:
    def __init__(self, queue_size: int) -> None:
        self._queue: asyncio.Queue[Event] = asyncio.Queue(queue_size)
        self.lagging = False

    def offer(self, event: Event) -> None:
        if self.lagging:
            return
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            if not isinstance(event, LevelEvent):
                self.lagging = True

    async def get(self) -> Event:
        return await self._queue.get()

    def get_nowait(self) -> Event | None:
        try:
            return self._queue.get_nowait()
        except asyncio.QueueEmpty:
            return None


class EventBus:
    def __init__(self, *, queue_size: int = DEFAULT_QUEUE_SIZE) -> None:
        if queue_size < 1:
            raise ValueError("queue_size must be positive")
        self._queue_size = queue_size
        self._subscribers: set[Subscription] = set()

    def publish(self, event: Event) -> None:
        """Hand ``event`` to every subscriber. Call from the event loop only."""
        for subscriber in tuple(self._subscribers):
            subscriber.offer(event)

    @contextlib.contextmanager
    def subscribe(self) -> Iterator[Subscription]:
        subscription = Subscription(self._queue_size)
        self._subscribers.add(subscription)
        try:
            yield subscription
        finally:
            self._subscribers.discard(subscription)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

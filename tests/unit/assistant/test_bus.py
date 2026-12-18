from __future__ import annotations

import asyncio

import pytest

from app.services.assistant import (
    AssistantState,
    ClearedEvent,
    EventBus,
    LevelEvent,
    StateEvent,
)

LEVEL = LevelEvent(rms_dbfs=-30.0, peak_dbfs=-20.0)
IDLE = StateEvent(state=AssistantState.IDLE)


def test_every_subscriber_gets_every_event_in_order() -> None:
    bus = EventBus()
    with bus.subscribe() as first, bus.subscribe() as second:
        bus.publish(IDLE)
        bus.publish(ClearedEvent())
        for subscription in (first, second):
            assert subscription.get_nowait() == IDLE
            assert subscription.get_nowait() == ClearedEvent()
            assert subscription.get_nowait() is None
    assert bus.subscriber_count == 0


def test_full_queue_drops_levels_but_marks_lost_events() -> None:
    bus = EventBus(queue_size=1)
    with bus.subscribe() as subscription:
        bus.publish(IDLE)
        bus.publish(LEVEL)  # disposable: skipped
        assert not subscription.lagging
        bus.publish(ClearedEvent())  # would be lost: the client must resync
        assert subscription.lagging
        bus.publish(IDLE)
        assert subscription.get_nowait() == IDLE
        assert subscription.get_nowait() is None


def test_get_waits_for_the_next_event() -> None:
    async def main() -> object:
        bus = EventBus()
        with bus.subscribe() as subscription:
            asyncio.get_running_loop().call_later(0.01, bus.publish, IDLE)
            return await subscription.get()

    assert asyncio.run(main()) == IDLE


def test_queue_size_must_be_positive() -> None:
    with pytest.raises(ValueError):
        EventBus(queue_size=0)

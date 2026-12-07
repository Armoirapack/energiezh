import asyncio

from energiezh.core.bus import EventBus
from energiezh.domain.events import Event, SourceState, SourceStatus
from tests.conftest import NOW


def status(n: int) -> SourceStatus:
    return SourceStatus(NOW, f"s{n}", SourceState.OK)


async def test_chaque_abonne_recoit_chaque_evenement() -> None:
    bus = EventBus()
    with bus.subscribe() as q1, bus.subscribe() as q2:
        bus.publish(status(1))
        assert await q1.get() == status(1)
        assert await q2.get() == status(1)
    assert bus.subscriber_count == 0


def test_abonne_lent_perd_les_plus_anciens() -> None:
    bus = EventBus(queue_size=2)
    with bus.subscribe() as queue:
        for n in range(3):
            bus.publish(status(n))
        assert [queue.get_nowait(), queue.get_nowait()] == [status(1), status(2)]


def test_listener_synchrone_et_isolation_des_erreurs() -> None:
    bus = EventBus()
    received: list[Event] = []

    def broken(_: Event) -> None:
        raise RuntimeError("boum")

    bus.add_listener(broken)
    bus.add_listener(received.append)
    bus.publish(status(1))
    assert received == [status(1)]


async def test_iteration_sur_les_evenements() -> None:
    bus = EventBus()
    received: list[Event] = []

    async def consume() -> None:
        async for event in bus.events():
            received.append(event)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0)
    bus.publish(status(1))
    await asyncio.sleep(0)
    task.cancel()
    assert received == [status(1)]

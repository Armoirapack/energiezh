import asyncio

from energiezh.core.live import LiveState
from energiezh.core.runtime import Runtime
from energiezh.domain.measurement import Measurement, Unit
from energiezh.ports.source import Publisher
from tests.conftest import NOW, wait_until


class OneShotSource:
    name = "test"

    def __init__(self) -> None:
        self.cancelled = False

    async def run(self, publisher: Publisher) -> None:
        publisher.publish(Measurement(NOW, "test", "x", 1, Unit.WATT))
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise


async def test_demarrage_et_arret_des_sources() -> None:
    source = OneShotSource()
    runtime = Runtime([source], LiveState())
    await runtime.start()
    await wait_until(lambda: "test" in runtime.live.snapshot(NOW).values)
    await runtime.stop()
    assert source.cancelled

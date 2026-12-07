import asyncio
import logging
from collections.abc import Sequence

import pytest

from energiezh.adapters.deye.source import DeyeSource
from energiezh.domain import metrics as m
from energiezh.domain.events import SourceState
from tests.conftest import Collector, deye_registers, fixed_clock, wait_until


class FakeReader:
    def __init__(self, *results: dict[int, int] | Exception) -> None:
        self.results = list(results)

    def read_blocks(self, blocks: Sequence[tuple[int, int]]) -> dict[int, int]:
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result


@pytest.mark.spec("DEY-01")
async def test_lecture_ok() -> None:
    out = Collector()
    await DeyeSource(FakeReader(deye_registers()), clock=fixed_clock).poll_once(out)
    assert [s.state for s in out.statuses] == [SourceState.OK]
    assert out.last(m.POWER_AC) == pytest.approx(47.4)


@pytest.mark.spec("DEY-02")
async def test_onduleur_eteint_la_nuit(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    out = Collector()
    source = DeyeSource(FakeReader(TimeoutError("timed out")), clock=fixed_clock)
    for _ in range(5):
        await source.poll_once(out)
    assert [s.state for s in out.statuses] == [SourceState.STANDBY]  # signalé une seule fois
    assert [x.value for x in out.measurements if x.metric == m.POWER_AC] == [0.0] * 5
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.spec("DEY-02")
async def test_retour_du_jour() -> None:
    out = Collector()
    source = DeyeSource(FakeReader(OSError("refusé"), deye_registers()), clock=fixed_clock)
    await source.poll_once(out)
    await source.poll_once(out)
    assert [s.state for s in out.statuses] == [SourceState.STANDBY, SourceState.OK]


async def test_reponse_incomplete() -> None:
    out = Collector()
    await DeyeSource(FakeReader({0x003B: 2}), clock=fixed_clock).poll_once(out)
    assert out.statuses[0].state is SourceState.ERROR
    assert out.measurements == []


async def test_boucle_d_interrogation() -> None:
    out = Collector()
    source = DeyeSource(FakeReader(deye_registers()), poll_interval_s=0.001, clock=fixed_clock)
    task = asyncio.create_task(source.run(out))
    await wait_until(lambda: len([x for x in out.measurements if x.metric == m.POWER_AC]) >= 3)
    task.cancel()

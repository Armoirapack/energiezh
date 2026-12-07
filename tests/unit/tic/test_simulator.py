import random

import pytest

from energiezh.adapters.tic.handler import TicStreamHandler
from energiezh.adapters.tic.protocol import TicMode, parse_frame
from energiezh.adapters.tic.simulator import Scenario, TicSimulator, TicSimulatorSource
from energiezh.domain import metrics as m
from energiezh.domain.events import SourceState
from tests.conftest import NOW, Collector, fixed_clock, wait_until


def run(scenario: Scenario, frames: int) -> Collector:
    sim = TicSimulator(scenario, random.Random(42))
    out = Collector()
    handler = TicStreamHandler("linky", out, fixed_clock)
    for _ in range(frames):
        assert handler.feed(sim.next_frame(NOW, 2.0)) == 1
    return out


@pytest.mark.spec("LNK-05")
@pytest.mark.parametrize("scenario", list(Scenario))
def test_trames_valides_pour_chaque_scenario(scenario: Scenario) -> None:
    sim = TicSimulator(scenario, random.Random(1))
    frame = parse_frame(sim.next_frame(NOW, 2.0)[1:-1])
    assert frame.mode is TicMode.STANDARD
    assert frame.invalid_groups == 0
    assert {"ADSC", "DATE", "SINSTS", "SINSTI", "EAST", "EAIT", "URMS1", "IRMS1"} <= set(
        frame.groups
    )


@pytest.mark.spec("LNK-05")
def test_scenario_nuit_soutire_sans_injecter() -> None:
    out = run(Scenario.NUIT, 5)
    assert out.last(m.POWER_IMPORT) > 0
    assert out.last(m.POWER_EXPORT) == 0


@pytest.mark.spec("LNK-05")
def test_scenario_injection_injecte_et_fait_progresser_l_index() -> None:
    out = run(Scenario.INJECTION, 50)
    assert out.last(m.POWER_EXPORT) > 0
    assert out.last(m.POWER_IMPORT) == 0
    exports = [x.value for x in out.measurements if x.metric == m.ENERGY_EXPORT_TOTAL]
    assert exports[-1] > exports[0]


@pytest.mark.spec("LNK-05")
def test_scenario_cycle_alterne_soutirage_et_injection() -> None:
    out = run(Scenario.CYCLE, 30)  # 30 trames x 2 s = une période
    exports = [x.value for x in out.measurements if x.metric == m.POWER_EXPORT]
    imports = [x.value for x in out.measurements if x.metric == m.POWER_IMPORT]
    assert max(exports) > 500
    assert max(imports) > 500


def test_horodate_ete() -> None:
    from datetime import UTC, datetime

    sim = TicSimulator(Scenario.JOUR, random.Random(1))
    frame = parse_frame(sim.next_frame(datetime(2026, 7, 1, 10, tzinfo=UTC), 2.0)[1:-1])
    assert frame.groups["DATE"].horodate == "E260701120000"


@pytest.mark.spec("LNK-05")
async def test_source_simulateur_publie_et_se_signale_comme_simulee() -> None:
    out = Collector()
    source = TicSimulatorSource(Scenario.NUIT, interval_s=0.001, rng=random.Random(3))
    import asyncio

    task = asyncio.create_task(source.run(out))
    await wait_until(lambda: len(out.measurements) >= 12)
    task.cancel()
    status = out.statuses[0]
    assert status.state is SourceState.OK
    assert "SIMULATEUR" in status.detail

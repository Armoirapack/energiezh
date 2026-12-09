"""Simulateur de volets (VLX-07)."""

import asyncio

import pytest

from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.domain.cover import CoverMotion, CoverState
from fluzh.ports.cover import CoverUnavailableError
from tests.conftest import wait_until


@pytest.mark.spec("VLX-07")
async def test_huit_volets_qui_mettent_30_s_pour_une_course() -> None:
    sim = SimulatedCovers({"SIM-2": "Bureau"})
    covers = sim.covers()
    assert len(covers) == 8
    assert covers[0].name == "Bureau"  # ordre de la configuration d'abord
    assert covers[1].name == "Volet simulé 1"
    changes: list[CoverState] = []
    sim._on_change = changes.append
    await sim.set_position("SIM-1", 100)
    assert sim._states["SIM-1"].motion is CoverMotion.OPENING
    sim.step(15)
    assert sim._states["SIM-1"].position == 50
    sim.step(15)
    first = sim._states["SIM-1"]
    assert (first.position, first.motion) == (100, CoverMotion.STOPPED)
    await sim.set_position("SIM-1", 0)
    sim.step(3)
    assert sim._states["SIM-1"].position == 90
    assert sim._states["SIM-1"].motion == CoverMotion.CLOSING  # type: ignore[comparison-overlap]
    assert changes[-1] == sim._states["SIM-1"]


@pytest.mark.spec("VLX-07")
async def test_rates_radio_simules() -> None:
    sim = SimulatedCovers()
    sim.fail_next(2)
    for _ in range(2):
        with pytest.raises(CoverUnavailableError):
            await sim.set_position("SIM-1", 100)
    await sim.set_position("SIM-1", 100)
    assert sim.covers()[0].target == 100


@pytest.mark.spec("VLX-07")
async def test_boucle_de_fond() -> None:
    sim = SimulatedCovers(count=2, travel_s=0.1, tick_s=0.01)
    changes: list[CoverState] = []
    task = asyncio.create_task(sim.run(changes.append))
    await wait_until(lambda: len(changes) == 2)  # état initial de chaque volet
    await sim.set_position("SIM-2", 100)
    await wait_until(lambda: sim.covers()[1].position == 100)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

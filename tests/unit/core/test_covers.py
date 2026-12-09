"""Service des volets : nouvelles tentatives, journal, diffusion (spec 007)."""

import asyncio
import logging

import pytest

from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.core.bus import EventBus
from fluzh.core.covers import CoverService, UnknownCoverError
from fluzh.core.live import LiveState
from fluzh.domain.cover import CoverChanged
from fluzh.ports.cover import CoverUnavailableError, with_retries
from tests.conftest import NOW, fixed_clock, wait_until


def service(sim: SimulatedCovers | None = None) -> tuple[CoverService, SimulatedCovers, EventBus]:
    sim = sim or SimulatedCovers()
    bus = EventBus()
    return CoverService(sim, bus, retry_delay_s=0, clock=fixed_clock), sim, bus


@pytest.mark.spec("VLX-04")
async def test_trois_essais_puis_echec() -> None:
    calls = []

    async def flaky() -> str:
        calls.append(1)
        if len(calls) < 3:
            raise CoverUnavailableError("radio")
        return "ok"

    assert await with_retries(flaky, delay_s=0) == "ok"
    calls.clear()

    async def never() -> None:
        calls.append(1)
        raise CoverUnavailableError("radio")

    with pytest.raises(CoverUnavailableError):
        await with_retries(never, delay_s=0)
    assert len(calls) == 3


@pytest.mark.spec("VLX-04")
@pytest.mark.spec("VLX-05")
async def test_commande_retentee_et_journalisee(caplog: pytest.LogCaptureFixture) -> None:
    svc, sim, _ = service(SimulatedCovers({"SIM-1": "Bureau"}))
    sim.fail_next(2)
    with caplog.at_level(logging.INFO):
        await svc.set_position("SIM-1", 60, "alice@exemple.fr")
    assert sim.covers()[0].target == 60
    assert "« Bureau » : 60 % demandé par alice@exemple.fr" in caplog.text
    sim.fail_next(3)
    with pytest.raises(CoverUnavailableError):
        await svc.set_position("SIM-1", 70, "alice@exemple.fr")
    assert "non prise par le hub" in caplog.text


@pytest.mark.spec("VLX-04")
async def test_position_deja_demandee_pas_renvoyee() -> None:
    svc, sim, _ = service()
    await svc.set_position("SIM-1", 40, "a")
    sim.fail_next(1)  # un envoi au hub échouerait
    await svc.set_position("SIM-1", 40, "a")


@pytest.mark.spec("VLX-05")
async def test_volet_inconnu_ou_position_invalide() -> None:
    svc, _, _ = service()
    with pytest.raises(UnknownCoverError):
        await svc.set_position("X", 10, "a")
    with pytest.raises(ValueError, match="0 à 100"):
        await svc.set_position("SIM-1", 101, "a")


@pytest.mark.spec("VLX-06")
async def test_tout_fermer() -> None:
    svc, sim, _ = service(SimulatedCovers(count=3))
    for c in sim.covers():
        await sim.set_position(c.id, 100)
    assert await svc.close_all("a") == []
    assert {c.target for c in sim.covers()} == {0}
    for c in sim.covers():
        await sim.set_position(c.id, 100)
    sim.fail_next(9)  # 3 essais ratés pour chacun des 3 volets
    assert await svc.close_all("a") == ["Volet simulé 1", "Volet simulé 2", "Volet simulé 3"]


@pytest.mark.spec("VLX-01")
@pytest.mark.spec("VLX-10")
async def test_changements_publies_sur_le_bus_sans_toucher_aux_mesures() -> None:
    sim = SimulatedCovers(count=1, travel_s=0.05, tick_s=0.01)
    svc, _, bus = service(sim)
    live = LiveState()
    bus.add_listener(live.apply)
    events: list[object] = []
    bus.add_listener(events.append)
    task = asyncio.create_task(svc.run())
    await wait_until(lambda: len(events) == 1)
    assert events[0] == CoverChanged(NOW, sim.covers()[0])
    await asyncio.sleep(0.05)
    assert len(events) == 1  # aucun mouvement sans commande (VLX-10)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert live.snapshot(NOW).values == {}

"""Adaptateur HomeKit du hub Velux (spec 007), avec un faux appairage."""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from fluzh.adapters.velux.homekit import (
    HomeKitCovers,
    Iid,
    Pairing,
    parse_covers,
    read_pairing_file,
    short_type,
)
from fluzh.domain.cover import CoverMotion, CoverState
from fluzh.ports.cover import CoverUnavailableError
from tests.conftest import wait_until

UUID = "{}-0000-1000-8000-0026BB765291"


def accessory(aid: int, serial: str, position: int = 0) -> dict[str, Any]:
    """Accessoire tel que le hub VELUX le décrit (relevé le 2026-12-09, valeurs fictives)."""
    return {
        "aid": aid,
        "services": [
            {
                "type": UUID.format("0000003E"),
                "iid": 1,
                "characteristics": [
                    {"type": UUID.format("00000023"), "iid": 2, "value": "VELUX External Cover"},
                    {"type": UUID.format("00000030"), "iid": 5, "value": serial},
                ],
            },
            {
                "type": UUID.format("0000008C"),
                "iid": 8,
                "characteristics": [
                    {"type": UUID.format("00000023"), "iid": 9, "value": "Roller Shutter"},
                    {"type": UUID.format("0000006D"), "iid": 10, "value": position},
                    {"type": UUID.format("0000007C"), "iid": 11, "value": position},
                    {"type": UUID.format("00000072"), "iid": 12, "value": 2},
                ],
            },
        ],
    }


GATEWAY = {
    "aid": 1,
    "services": [{"type": "3E", "iid": 1, "characteristics": [{"type": "30", "iid": 5}]}],
}
HUB = [GATEWAY, accessory(2, "SERIE-A"), accessory(3, "SERIE-B", 40)]


class FakePairing:
    def __init__(self, accessories: list[dict[str, Any]]) -> None:
        self.accessories = accessories
        self.values: dict[Iid, Any] = {
            (a["aid"], c["iid"]): c["value"]
            for a in accessories
            for s in a["services"]
            for c in s["characteristics"]
            if "value" in c
        }
        self.listeners: list[Callable[[dict[Iid, Any]], None]] = []
        self.subscribed: set[Iid] = set()
        self.puts: list[tuple[int, int, Any]] = []
        self.get_error: Exception | None = None
        self.put_error: Exception | None = None
        self.put_status: dict[Iid, dict[str, Any]] = {}
        self.gets = 0

    async def list_accessories_and_characteristics(self) -> list[dict[str, Any]]:
        return self.accessories

    async def get_characteristics(self, chars: Iterable[Iid]) -> dict[Iid, dict[str, Any]]:
        self.gets += 1
        if self.get_error:
            raise self.get_error
        return {k: {"value": self.values[k]} for k in chars}

    async def put_characteristics(
        self, chars: Iterable[tuple[int, int, Any]]
    ) -> dict[Iid, dict[str, Any]]:
        if self.put_error:
            raise self.put_error
        for aid, iid, value in chars:
            self.puts.append((aid, iid, value))
        return self.put_status

    async def subscribe(self, chars: Iterable[Iid]) -> None:
        self.subscribed |= set(chars)

    def dispatcher_connect(self, callback: Callable[[dict[Iid, Any]], None]) -> None:
        self.listeners.append(callback)

    def notify(self, event: dict[Iid, Any]) -> None:
        for listener in self.listeners:
            listener(event)


def opener(pairing: FakePairing, failures: int = 0) -> Callable[..., Any]:
    calls = {"n": 0}

    @contextlib.asynccontextmanager
    async def open_pairing() -> AsyncIterator[Pairing]:
        calls["n"] += 1
        if calls["n"] <= failures:
            raise OSError("hub injoignable")
        yield pairing

    return open_pairing


class Running:
    """Fait tourner l'adaptateur en tâche de fond pendant un test."""

    def __init__(self, driver: HomeKitCovers) -> None:
        self.driver = driver
        self.changes: list[CoverState] = []

    async def __aenter__(self) -> "Running":
        self.task = asyncio.create_task(self.driver.run(self.changes.append))
        return self

    async def __aexit__(self, *exc: object) -> None:
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)


def fast(pairing: FakePairing, failures: int = 0, **kw: Any) -> HomeKitCovers:
    kw.setdefault("poll_s", 0.01)
    return HomeKitCovers(
        opener(pairing, failures),
        kw.pop("names", None),
        min_backoff_s=0.01,
        retry_delay_s=0,
        **kw,
    )


def test_type_court() -> None:
    assert short_type(UUID.format("0000008C")) == "8C"
    assert short_type("8c") == "8C"
    assert short_type("0000006D") == "6D"


@pytest.mark.spec("VLX-03")
def test_repere_les_volets_par_numero_de_serie() -> None:
    found = parse_covers(HUB)
    assert [(c.aid, c.serial, c.current, c.target, c.state) for c, _ in found] == [
        (2, "SERIE-A", 10, 11, 12),
        (3, "SERIE-B", 10, 11, 12),
    ]
    assert found[1][1] == {10: 40, 11: 40, 12: 2}


def test_volet_sans_numero_de_serie_ni_etat() -> None:
    acc = accessory(4, "")
    acc["services"][1]["characteristics"].pop()  # pas d'état du mouvement
    ((cc, _),) = parse_covers([acc])
    assert cc.serial == "aid-4"
    assert cc.state is None


@pytest.mark.spec("VLX-02")
@pytest.mark.spec("VLX-03")
async def test_suit_les_volets_et_leurs_noms(caplog: pytest.LogCaptureFixture) -> None:
    pairing = FakePairing(HUB)
    driver = fast(pairing, names={"SERIE-B": "Bureau"}, poll_s=60)
    with caplog.at_level(logging.WARNING):
        async with Running(driver) as run:
            await wait_until(lambda: len(driver.covers()) == 2)
    covers = driver.covers()
    assert [(c.name, c.position, c.available) for c in covers] == [
        ("Bureau", 40, True),  # ordre de la configuration d'abord
        ("Volet n°2", 0, True),
    ]
    assert pairing.subscribed == {(2, 10), (2, 11), (2, 12), (3, 10), (3, 11), (3, 12)}
    assert run.changes  # chaque changement est signalé
    assert caplog.text.count("absent de velux.volets") == 1


@pytest.mark.spec("VLX-02")
async def test_notifications_en_direct() -> None:
    pairing = FakePairing(HUB)
    driver = fast(pairing, poll_s=60)
    async with Running(driver) as run:
        await wait_until(lambda: len(driver.covers()) == 2)
        pairing.notify({(2, 11): {"value": 100}, (2, 12): {"value": 1}})
        pairing.notify({(2, 10): {"value": 30}})
        pairing.notify({(9, 9): {"status": -70402}})  # ignoré
    a = next(c for c in driver.covers() if c.id == "SERIE-A")
    assert (a.position, a.target, a.motion) == (30, 100, CoverMotion.OPENING)
    assert run.changes[-1] == a


@pytest.mark.spec("VLX-02")
@pytest.mark.spec("VLX-04")
async def test_relecture_puis_hub_injoignable_puis_retour() -> None:
    pairing = FakePairing(HUB)
    driver = fast(pairing)
    async with Running(driver):
        await wait_until(lambda: pairing.gets >= 1)
        pairing.values[(3, 10)] = 70  # bougé à la télécommande, notification perdue
        await wait_until(lambda: driver.covers()[1].position == 70)
        pairing.get_error = TimeoutError()
        await wait_until(lambda: not any(c.available for c in driver.covers()))
        pairing.get_error = None
        await wait_until(lambda: all(c.available for c in driver.covers()))


@pytest.mark.spec("VLX-04")
async def test_lecture_sans_aucune_valeur_compte_comme_echec() -> None:
    pairing = FakePairing(HUB)
    driver = fast(pairing)

    async def statuses(chars: Iterable[Iid]) -> dict[Iid, dict[str, Any]]:
        return {k: {"status": -70402} for k in chars}

    async with Running(driver):
        await wait_until(lambda: len(driver.covers()) == 2)
        pairing.get_characteristics = statuses  # type: ignore[method-assign]
        await wait_until(lambda: not any(c.available for c in driver.covers()))


@pytest.mark.spec("VLX-02")
async def test_reconnexion_avec_essais_espaces(caplog: pytest.LogCaptureFixture) -> None:
    pairing = FakePairing(HUB)
    driver = fast(pairing, failures=2, poll_s=60)
    with caplog.at_level(logging.WARNING):
        async with Running(driver):
            await wait_until(lambda: len(driver.covers()) == 2, timeout=5)
    assert caplog.text.count("connexion impossible") == 2
    assert "dans 0 s" in caplog.text  # 0,01 puis 0,02 s


async def test_hub_sans_volet_est_une_erreur_de_connexion(
    caplog: pytest.LogCaptureFixture,
) -> None:
    driver = fast(FakePairing([GATEWAY]))
    with caplog.at_level(logging.WARNING):
        async with Running(driver):
            await wait_until(lambda: "aucun volet" in caplog.text)
    assert driver.covers() == []


@pytest.mark.spec("VLX-05")
async def test_commande_de_position() -> None:
    pairing = FakePairing(HUB)
    driver = fast(pairing, poll_s=60)
    with pytest.raises(CoverUnavailableError, match="non connecté"):
        await _not_connected(pairing)
    async with Running(driver):
        await wait_until(lambda: len(driver.covers()) == 2)
        await driver.set_position("SERIE-A", 50)
        assert pairing.puts == [(2, 11, 50)]
        pairing.put_status = {(2, 11): {"status": -70402, "description": "radio"}}
        with pytest.raises(CoverUnavailableError, match="radio"):
            await driver.set_position("SERIE-A", 60)
        pairing.put_error = OSError("coupé")
        with pytest.raises(CoverUnavailableError, match="coupé"):
            await driver.set_position("SERIE-A", 60)
        with pytest.raises(KeyError):
            await driver.set_position("INCONNU", 60)


async def _not_connected(pairing: FakePairing) -> None:
    driver = HomeKitCovers(opener(pairing))
    driver._chars = {"SERIE-A": parse_covers(HUB)[0][0]}
    await driver.set_position("SERIE-A", 50)


@pytest.mark.spec("VLX-08")
def test_fichier_d_appairage(tmp_path: Path) -> None:
    f = tmp_path / "pairing.json"
    f.write_text(json.dumps({"velux": {"iOSDeviceLTSK": "x", "AccessoryIP": "h"}}))
    assert read_pairing_file(f)["AccessoryIP"] == "h"
    bad: object
    for bad in ({}, {"velux": {}}, []):
        f.write_text(json.dumps(bad))
        with pytest.raises(ValueError, match="appairage"):
            read_pairing_file(f)

import asyncio
import logging
import random

import pytest

from energiezh.adapters.tic.protocol import TicMode
from energiezh.adapters.tic.serial_source import SerialPort, TicSerialSource, serial_opener
from energiezh.adapters.tic.simulator import Scenario, TicSimulator
from energiezh.domain.events import SourceState
from tests.conftest import NOW, Collector, wait_until

FRAME = TicSimulator(Scenario.NUIT, random.Random(0)).next_frame(NOW, 2.0)


class FakePort:
    """Port série simulé : renvoie des morceaux puis, une fois vide, des octets vides
    (``fail_when_empty=False``) ou une erreur (câble débranché)."""

    def __init__(self, chunks: list[bytes], fail_when_empty: bool) -> None:
        self.chunks = chunks
        self.fail_when_empty = fail_when_empty
        self.closed = False

    def read(self, size: int = 1) -> bytes:
        if self.chunks:
            return self.chunks.pop(0)
        if self.fail_when_empty:
            raise OSError("périphérique débranché")
        return b""

    def close(self) -> None:
        self.closed = True


class FakeOpener:
    def __init__(self, ports: list[FakePort | OSError]) -> None:
        self.ports = ports
        self.calls = 0

    def __call__(self) -> SerialPort:
        self.calls += 1
        item = self.ports.pop(0) if self.ports else FakePort([], fail_when_empty=False)
        if isinstance(item, OSError):
            raise item
        return item


def states(out: Collector) -> list[SourceState]:
    return [s.state for s in out.statuses]


@pytest.mark.spec("LNK-04")
async def test_reconnexion_automatique_apres_debranchement() -> None:
    first = FakePort([FRAME], fail_when_empty=True)
    second = FakePort([FRAME[:10], FRAME[10:]], fail_when_empty=False)
    opener = FakeOpener([OSError("absent"), first, second])
    out = Collector()
    source = TicSerialSource(opener, retry_delay_s=0, no_frame_timeout_s=60)
    task = asyncio.create_task(source.run(out))
    await wait_until(lambda: len(states(out)) >= 4)
    task.cancel()
    assert states(out)[:4] == [
        SourceState.ERROR,  # port absent au démarrage
        SourceState.OK,  # première trame
        SourceState.ERROR,  # débranchement
        SourceState.OK,  # reprise sans redémarrage
    ]
    assert first.closed
    assert opener.calls >= 3


@pytest.mark.spec("LNK-04")
async def test_absence_de_trames_signalee() -> None:
    opener = FakeOpener([FakePort([FRAME], fail_when_empty=False)])
    out = Collector()
    source = TicSerialSource(opener, retry_delay_s=0, no_frame_timeout_s=0.05)
    task = asyncio.create_task(source.run(out))
    await wait_until(lambda: SourceState.ERROR in states(out))
    task.cancel()
    assert out.statuses[-1].detail.startswith("aucune trame")


@pytest.mark.spec("LNK-06")
async def test_identifiant_compteur_jamais_journalise_ni_publie(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    out = Collector()
    task = asyncio.create_task(
        TicSerialSource(FakeOpener([FakePort([FRAME], fail_when_empty=True)])).run(out)
    )
    await wait_until(lambda: len(out.measurements) > 0)
    task.cancel()
    assert b"ADSC" in FRAME
    adsc = "000000000000"
    assert adsc not in caplog.text
    assert all(adsc not in repr(e) for e in out.events)


def test_ouverture_du_port_au_format_tic(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        "energiezh.adapters.tic.serial_source.serial.Serial",
        lambda device, **kw: captured.update(device=device, **kw),
    )
    serial_opener("/dev/ttyTIC", TicMode.HISTORIQUE)()
    assert captured["device"] == "/dev/ttyTIC"
    assert captured["baudrate"] == 1200
    assert captured["bytesize"] == 7
    assert captured["parity"] == "E"

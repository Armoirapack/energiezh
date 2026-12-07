import asyncio
import logging
import random
from typing import ClassVar

import pytest

from energiezh.adapters.tic.protocol import TicGroup, TicMode, encode_frame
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
        self.modes: list[TicMode] = []

    def __call__(self, mode: TicMode) -> SerialPort:
        self.calls += 1
        self.modes.append(mode)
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


HISTORIQUE_FRAME = encode_frame(
    [TicGroup("ADCO", "000000000000"), TicGroup("PAPP", "00420"), TicGroup("BASE", "000001000")],
    TicMode.HISTORIQUE,
)


@pytest.mark.spec("LNK-08")
async def test_detection_du_mode_historique_sans_erreur_intermediaire() -> None:
    opener = FakeOpener(
        [
            FakePort([b"\x00" * 64], fail_when_empty=False),  # standard : rien d'exploitable
            FakePort([HISTORIQUE_FRAME] * 3, fail_when_empty=False),  # historique : OK
        ]
    )
    out = Collector()
    source = TicSerialSource(opener, retry_delay_s=0, no_frame_timeout_s=0.05)
    task = asyncio.create_task(source.run(out))
    await wait_until(lambda: len(out.measurements) > 0)
    task.cancel()
    assert opener.modes[:2] == [TicMode.STANDARD, TicMode.HISTORIQUE]
    assert [(s.state, s.detail) for s in out.statuses] == [(SourceState.OK, "mode historique")]


@pytest.mark.spec("LNK-08")
async def test_bascule_historique_vers_standard() -> None:
    # Le compteur passe en standard pendant que l'application tourne.
    standard = FakePort([FRAME], fail_when_empty=False)
    opener = FakeOpener(
        [
            FakePort([HISTORIQUE_FRAME], fail_when_empty=False),  # mode historique : OK
            standard,  # silence en historique -> essai du standard
        ]
    )
    out = Collector()
    source = TicSerialSource(
        opener, [TicMode.HISTORIQUE, TicMode.STANDARD], retry_delay_s=0, no_frame_timeout_s=0.05
    )
    task = asyncio.create_task(source.run(out))
    await wait_until(lambda: len(out.statuses) >= 2)
    task.cancel()
    assert [s.detail for s in out.statuses[:2]] == ["mode historique", "mode standard"]
    assert SourceState.ERROR not in states(out)[:2]


def test_au_moins_un_mode() -> None:
    with pytest.raises(ValueError, match="mode"):
        TicSerialSource(FakeOpener([]), [])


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


class FakeSerial:
    """Simule serial.Serial ; ``probes`` : données renvoyées par la 1re lecture de
    chaque ouverture successive."""

    probes: ClassVar[list[bytes]] = []
    opened: ClassVar[list["FakeSerial"]] = []

    def __init__(self, device: str, **kwargs: object) -> None:
        self.device = device
        self.kwargs = kwargs
        self.flushed = False
        self.closed = False
        self.probe = FakeSerial.probes.pop(0) if FakeSerial.probes else b""
        FakeSerial.opened.append(self)

    def reset_input_buffer(self) -> None:
        self.flushed = True

    def read(self, size: int = 1) -> bytes:
        return self.probe[:size]

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_serial(monkeypatch: pytest.MonkeyPatch) -> type[FakeSerial]:
    monkeypatch.setattr("energiezh.adapters.tic.serial_source.serial.Serial", FakeSerial)
    monkeypatch.setattr("energiezh.adapters.tic.serial_source.SETTLE_DELAY_S", 0)
    FakeSerial.probes = []
    FakeSerial.opened = []
    return FakeSerial


def test_ouverture_du_port_au_format_tic(fake_serial: type[FakeSerial]) -> None:
    fake_serial.probes = [b"\x02\nPAPP 00420 *\r"]
    port = serial_opener("/dev/ttyTIC", TicMode.HISTORIQUE)()
    assert isinstance(port, FakeSerial)
    assert port.device == "/dev/ttyTIC"
    assert port.kwargs["baudrate"] == 1200
    assert port.kwargs["bytesize"] == 7
    assert port.kwargs["parity"] == "E"
    assert port.flushed
    assert len(fake_serial.opened) == 1


@pytest.mark.spec("LNK-04")
def test_port_bloque_sur_des_zeros_est_rouvert(fake_serial: type[FakeSerial]) -> None:
    fake_serial.probes = [b"\x00" * 32, b"\x00" * 32, b"\x02\nPAPP"]
    port = serial_opener("/dev/serial0", TicMode.HISTORIQUE)()
    assert len(fake_serial.opened) == 3
    assert fake_serial.opened[0].closed
    assert fake_serial.opened[1].closed
    assert port is fake_serial.opened[2]


def test_abandon_apres_trois_essais(fake_serial: type[FakeSerial]) -> None:
    # Vrais zéros (mauvaise vitesse) : on rend quand même le port au 3e essai.
    fake_serial.probes = [b"\x00" * 32] * 5
    port = serial_opener("/dev/serial0", TicMode.STANDARD)()
    assert len(fake_serial.opened) == 3
    assert port is fake_serial.opened[2]
    assert not fake_serial.opened[2].closed

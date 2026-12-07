import io
import itertools
import random

import pytest

from energiezh.adapters.tic.dump import anonymize, dump
from energiezh.adapters.tic.protocol import (
    FrameAssembler,
    TicGroup,
    TicMode,
    encode_frame,
    parse_frame,
)
from energiezh.adapters.tic.simulator import Scenario, TicSimulator
from tests.conftest import NOW

ADSC = "041876097582"


class ScriptedPort:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.closed = False

    def read(self, size: int = 1) -> bytes:
        chunk, self.data = self.data[:size], self.data[size:]
        return chunk

    def close(self) -> None:
        self.closed = True


def ticks(step: float = 1.0) -> "itertools.count[float]":
    return itertools.count(0.0, step)


def standard_frames(n: int) -> bytes:
    sim = TicSimulator(Scenario.INJECTION, random.Random(0))
    frames = [sim.next_frame(NOW, 2.0) for _ in range(n)]
    return b"".join(frames)


def historique_frame() -> bytes:
    groups = [TicGroup("ADCO", ADSC), TicGroup("PAPP", "00420"), TicGroup("BASE", "001234567")]
    return encode_frame(groups, TicMode.HISTORIQUE)


@pytest.mark.spec("LNK-07")
def test_detecte_le_mode_standard_et_l_injection() -> None:
    out = io.StringIO()
    port = ScriptedPort(standard_frames(3))
    clock = ticks(0.1)
    stats = dump(lambda mode: port, [TicMode.STANDARD], 10, out, monotonic=lambda: next(clock))
    assert stats.mode is TicMode.STANDARD
    assert stats.frames_ok == 3
    assert stats.has_export
    assert "Injection disponible" in out.getvalue()
    assert port.closed


@pytest.mark.spec("LNK-07")
def test_mode_auto_bascule_sur_historique() -> None:
    out = io.StringIO()
    ports = {
        TicMode.STANDARD: ScriptedPort(b"\x7f\x13 bruit illisible \x55" * 10),
        TicMode.HISTORIQUE: ScriptedPort(historique_frame() * 2),
    }
    clock = ticks(0.5)
    stats = dump(
        lambda mode: ports[mode],
        [TicMode.STANDARD, TicMode.HISTORIQUE],
        5,
        out,
        monotonic=lambda: next(clock),
    )
    assert stats.mode is TicMode.HISTORIQUE
    text = out.getvalue()
    assert "Mode historique" in text
    assert "PAPP=00420 VA" in text
    assert ADSC not in text


@pytest.mark.spec("LNK-07")
def test_aucune_trame() -> None:
    out = io.StringIO()
    clock = ticks()
    stats = dump(
        lambda mode: ScriptedPort(b""), [TicMode.STANDARD], 3, out, monotonic=lambda: next(clock)
    )
    assert stats.frames_ok == 0
    assert "Aucune trame valide" in out.getvalue()


@pytest.mark.spec("LNK-06")
def test_enregistrement_anonymise_et_relisible() -> None:
    out, record = io.StringIO(), io.BytesIO()
    clock = ticks(0.5)
    dump(
        lambda mode: ScriptedPort(historique_frame()),
        [TicMode.HISTORIQUE],
        5,
        out,
        record,
        monotonic=lambda: next(clock),
    )
    data = record.getvalue()
    assert ADSC.encode() not in data
    frames = FrameAssembler().feed(data)
    assert parse_frame(frames[0]).value("ADCO") == "000000000000"
    assert parse_frame(frames[0]).value("PAPP") == "00420"


def test_anonymize_preserve_les_autres_groupes() -> None:
    frame = parse_frame(historique_frame()[1:-1])
    assert anonymize(frame).value("BASE") == "001234567"

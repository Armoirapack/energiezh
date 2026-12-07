"""Trames réelles enregistrées sur l'installation (Linky en mode historique, PiTInfo,
Pi 3 B+) avec ``energiezh tic-dump --record`` ; identifiant du compteur anonymisé."""

import pytest

from energiezh.adapters.tic.mapping import frame_to_measurements
from energiezh.adapters.tic.protocol import FrameAssembler, TicMode, parse_frame
from energiezh.domain import metrics as m
from tests.conftest import FIXTURES, NOW

RECORD = FIXTURES / "linky_historique_2026-12-07.tic"


@pytest.mark.spec("LNK-02")
def test_toutes_les_trames_enregistrees_sont_valides() -> None:
    frames = [parse_frame(p) for p in FrameAssembler().feed(RECORD.read_bytes())]
    assert len(frames) >= 15
    assert all(f.mode is TicMode.HISTORIQUE and f.invalid_groups == 0 for f in frames)
    assert {"ADCO", "OPTARIF", "BASE", "PAPP", "IINST"} <= set(frames[-1].groups)


@pytest.mark.spec("LNK-02")
def test_mesures_issues_des_trames_reelles() -> None:
    payload = FrameAssembler().feed(RECORD.read_bytes())[-1]
    values = {x.metric: x.value for x in frame_to_measurements(parse_frame(payload), NOW, "l")}
    assert values[m.POWER_IMPORT] > 0
    assert values[m.ENERGY_IMPORT_TOTAL] > 100_000_000  # index BASE en Wh
    assert m.POWER_EXPORT not in values  # pas d'injection en mode historique


@pytest.mark.spec("LNK-06")
def test_enregistrement_anonymise() -> None:
    frame = parse_frame(FrameAssembler().feed(RECORD.read_bytes())[-1])
    assert frame.value("ADCO") == "000000000000"

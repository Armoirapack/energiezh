import pytest

from energiezh.adapters.tic.mapping import frame_to_measurements
from energiezh.adapters.tic.protocol import TicFrame, TicGroup, TicMode
from energiezh.domain import metrics as m
from energiezh.domain.measurement import Unit
from tests.conftest import NOW


def frame(mode: TicMode, **values: str) -> TicFrame:
    return TicFrame(mode, {k: TicGroup(k, v) for k, v in values.items()})


def as_dict(f: TicFrame) -> dict[str, tuple[float, Unit]]:
    return {x.metric: (x.value, x.unit) for x in frame_to_measurements(f, NOW, "linky")}


@pytest.mark.spec("LNK-03")
def test_mode_standard() -> None:
    f = frame(
        TicMode.STANDARD,
        ADSC="041876097582",
        SINSTS="01234",
        SINSTI="00000",
        EAST="012345678",
        EAIT="002345678",
        URMS1="231",
        IRMS1="005",
        LTARF="      BASE      ",
    )
    assert as_dict(f) == {
        m.POWER_IMPORT: (1234, Unit.VOLT_AMPERE),
        m.POWER_EXPORT: (0, Unit.VOLT_AMPERE),
        m.ENERGY_IMPORT_TOTAL: (12345678, Unit.WATT_HOUR),
        m.ENERGY_EXPORT_TOTAL: (2345678, Unit.WATT_HOUR),
        m.VOLTAGE: (231, Unit.VOLT),
        m.CURRENT: (5, Unit.AMPERE),
    }


@pytest.mark.spec("LNK-03")
def test_toutes_les_mesures_portent_source_et_horodatage() -> None:
    result = frame_to_measurements(frame(TicMode.STANDARD, SINSTS="00010"), NOW, "linky")
    assert [(x.source, x.ts) for x in result] == [("linky", NOW)]


@pytest.mark.spec("LNK-02")
def test_mode_historique_heures_creuses() -> None:
    f = frame(TicMode.HISTORIQUE, PAPP="00420", IINST="002", HCHC="001000000", HCHP="002000000")
    assert as_dict(f) == {
        m.POWER_IMPORT: (420, Unit.VOLT_AMPERE),
        m.CURRENT: (2, Unit.AMPERE),
        m.ENERGY_IMPORT_TOTAL: (3000000, Unit.WATT_HOUR),
    }


def test_mode_historique_sans_index() -> None:
    assert m.ENERGY_IMPORT_TOTAL not in as_dict(frame(TicMode.HISTORIQUE, PAPP="00420"))


def test_valeur_non_numerique_ignoree() -> None:
    assert as_dict(frame(TicMode.STANDARD, SINSTS="ABCDE", SINSTI="00012")) == {
        m.POWER_EXPORT: (12, Unit.VOLT_AMPERE)
    }

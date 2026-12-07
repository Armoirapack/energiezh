from datetime import UTC, datetime

import pytest

from energiezh.domain.measurement import Measurement, Unit

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def test_measurement_valide() -> None:
    m = Measurement(ts=NOW, source="deye", metric="power_ac", value=69.2, unit=Unit.WATT)
    assert m.value == pytest.approx(69.2)
    assert m.unit == "W"


def test_measurement_est_immuable() -> None:
    m = Measurement(ts=NOW, source="deye", metric="power_ac", value=1, unit=Unit.WATT)
    with pytest.raises(AttributeError):
        m.value = 2  # type: ignore[misc]


def test_measurement_refuse_datetime_sans_fuseau() -> None:
    with pytest.raises(ValueError, match="fuseau"):
        Measurement(ts=datetime(2026, 12, 7), source="deye", metric="p", value=1, unit=Unit.WATT)


@pytest.mark.parametrize(("source", "metric"), [("", "p"), ("  ", "p"), ("deye", ""), ("x", " ")])
def test_measurement_refuse_identifiants_vides(source: str, metric: str) -> None:
    with pytest.raises(ValueError, match="vide"):
        Measurement(ts=NOW, source=source, metric=metric, value=1, unit=Unit.WATT)

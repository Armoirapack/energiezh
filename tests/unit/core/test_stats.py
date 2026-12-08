"""Périodes en heure locale et grandeurs dérivées d'un bilan."""

import itertools
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from energiezh.core.stats import EnergyBalance, Period, periods

PARIS = ZoneInfo("Europe/Paris")


def balance(imp: float | None, exp: float | None, prod: float | None) -> EnergyBalance:
    t = datetime(2026, 6, 1, tzinfo=PARIS)
    return EnergyBalance(date(2026, 6, 1), t, t, imp, exp, prod)


@pytest.mark.spec("STA-04")
@pytest.mark.parametrize(
    ("day", "hours"),
    [(date(2026, 3, 29), 23), (date(2026, 10, 25), 25), (date(2026, 6, 1), 24)],
)
def test_duree_des_jours(day: date, hours: int) -> None:
    (bounds,) = periods(Period.DAY, day, day, PARIS)
    assert bounds.start == datetime(day.year, day.month, day.day, tzinfo=PARIS)
    # durée réelle : en UTC (entre deux heures locales, Python compte l'écart à l'horloge)
    assert bounds.end.astimezone(UTC) - bounds.start.astimezone(UTC) == timedelta(hours=hours)


def test_mois_et_annees() -> None:
    months = list(periods(Period.MONTH, date(2026, 11, 15), date(2027, 1, 3), PARIS))
    assert [p.label for p in months] == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]
    assert months[1].end == datetime(2027, 1, 1, tzinfo=PARIS)
    years = list(periods(Period.YEAR, date(2026, 5, 5), date(2027, 2, 1), PARIS))
    assert [p.label for p in years] == [date(2026, 1, 1), date(2027, 1, 1)]


def test_jours_consecutifs() -> None:
    days = list(periods(Period.DAY, date(2026, 12, 30), date(2027, 1, 1), PARIS))
    assert len(days) == 3
    assert all(a.end == b.start for a, b in itertools.pairwise(days))


@pytest.mark.spec("STA-03")
def test_grandeurs_derivees() -> None:
    b = balance(imp=6.0, exp=1.0, prod=5.0)
    assert b.self_consumption_kwh == 4.0
    assert b.house_kwh == 10.0
    assert b.self_consumption_rate == 0.8
    assert b.self_sufficiency_rate == 0.4


@pytest.mark.spec("STA-03")
def test_injection_inconnue() -> None:
    b = balance(imp=6.0, exp=None, prod=5.0)
    assert b.self_consumption_kwh is None
    assert b.house_kwh is None
    assert b.self_consumption_rate is None
    assert b.self_sufficiency_rate is None


@pytest.mark.spec("STA-03")
def test_sans_production_ni_consommation() -> None:
    b = balance(imp=0.0, exp=0.0, prod=0.0)
    assert b.self_consumption_kwh == 0.0
    assert b.self_consumption_rate is None
    assert b.self_sufficiency_rate is None
    assert balance(imp=None, exp=0.0, prod=1.0).house_kwh is None
    # injection mesurée un peu au-dessus de la production : pas de négatif, taux bornés
    assert balance(imp=1.0, exp=1.2, prod=1.0).self_consumption_kwh == 0.0

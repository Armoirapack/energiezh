"""Bilans d'énergie par période (STA-01 à 05)."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo


class Period(StrEnum):
    DAY = "day"
    MONTH = "month"
    YEAR = "year"


@dataclass(frozen=True, slots=True)
class PeriodBounds:
    label: date  # premier jour de la période
    start: datetime  # minuit local, avec fuseau
    end: datetime


def _local_midnight(d: date, tz: ZoneInfo) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=tz)


def _next(d: date, period: Period) -> date:
    match period:
        case Period.DAY:
            return d + timedelta(days=1)
        case Period.MONTH:
            return date(d.year + d.month // 12, d.month % 12 + 1, 1)
        case Period.YEAR:
            return date(d.year + 1, 1, 1)


def _align(d: date, period: Period) -> date:
    match period:
        case Period.DAY:
            return d
        case Period.MONTH:
            return d.replace(day=1)
        case Period.YEAR:
            return date(d.year, 1, 1)


def periods(period: Period, first: date, last: date, tz: ZoneInfo) -> Iterator[PeriodBounds]:
    """Périodes successives couvrant [first, last], bornées à minuit heure locale (STA-04)."""
    current = _align(first, period)
    while current <= last:
        following = _next(current, period)
        yield PeriodBounds(current, _local_midnight(current, tz), _local_midnight(following, tz))
        current = following


@dataclass(frozen=True, slots=True)
class EnergyBalance:
    """Bilan d'une période, en kWh ; ``None`` = inconnu (STA-03)."""

    label: date
    start: datetime
    end: datetime
    import_kwh: float | None
    export_kwh: float | None
    production_kwh: float | None
    partial: bool = False

    @property
    def self_consumption_kwh(self) -> float | None:
        if self.production_kwh is None or self.export_kwh is None:
            return None
        return max(self.production_kwh - self.export_kwh, 0.0)

    @property
    def house_kwh(self) -> float | None:
        auto = self.self_consumption_kwh
        if self.import_kwh is None or auto is None:
            return None
        return self.import_kwh + auto

    @property
    def self_consumption_rate(self) -> float | None:
        """Part de la production consommée sur place."""
        auto = self.self_consumption_kwh
        if auto is None or not self.production_kwh:
            return None
        return min(auto / self.production_kwh, 1.0)

    @property
    def self_sufficiency_rate(self) -> float | None:
        """Part de la consommation de la maison couverte par le solaire (autoproduction)."""
        auto, house = self.self_consumption_kwh, self.house_kwh
        if auto is None or not house:
            return None
        return min(auto / house, 1.0)

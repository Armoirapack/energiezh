"""Service d'historique : bilans par période et courbes, à partir du stockage."""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fluzh.core.stats import EnergyBalance, Period, PeriodBounds, periods
from fluzh.core.tariffs import Money, Tariff, Tariffs, segments
from fluzh.domain import metrics as m
from fluzh.domain.clock import Clock, utcnow
from fluzh.ports.store import HistoryStore, SamplePoint

_KWH_PER_UNIT = {"Wh": 0.001, "kWh": 1.0}


@dataclass(frozen=True, slots=True)
class _Delta:
    kwh: float | None
    partial: bool = False


class HistoryService:
    def __init__(
        self,
        store: HistoryStore,
        tz: ZoneInfo,
        *,
        linky_source: str = "linky",
        production_source: str = "deye",
        clock: Clock = utcnow,
    ) -> None:
        self._store = store
        self.tz = tz
        self._linky = linky_source
        self._production = production_source
        self._clock = clock

    def _delta(self, source: str, metric: str, bounds: PeriodBounds, now: datetime) -> _Delta:
        """Énergie d'un index sur la période (STA-01, 02, 05)."""
        if bounds.start >= now:
            return _Delta(None)
        end = min(bounds.end, now)
        last = self._store.reading_at_or_before(source, metric, end)
        first = self._store.reading_at_or_before(source, metric, bounds.start)
        partial = False
        if first is None:
            first = self._store.first_reading_between(source, metric, bounds.start, end)
            partial = True
        if first is None or last is None:
            return _Delta(None)
        factor = _KWH_PER_UNIT.get(last.unit)
        delta = last.value - first.value
        if factor is None or delta < 0:
            return _Delta(None)
        return _Delta(round(delta * factor, 3), partial)

    def balances(self, period: Period, first: date, last: date) -> list[EnergyBalance]:
        now = self._clock()
        result = []
        for bounds in periods(period, first, last, self.tz):
            imp = self._delta(self._linky, m.ENERGY_IMPORT_TOTAL, bounds, now)
            exp = self._delta(self._linky, m.ENERGY_EXPORT_TOTAL, bounds, now)
            prod = self._delta(self._production, m.ENERGY_TOTAL, bounds, now)
            result.append(
                EnergyBalance(
                    label=bounds.label,
                    start=bounds.start,
                    end=bounds.end,
                    import_kwh=imp.kwh,
                    export_kwh=exp.kwh,
                    production_kwh=prod.kwh,
                    partial=imp.partial or prod.partial or exp.partial,
                )
            )
        return result

    def money(self, period: Period, first: date, last: date, tariffs: Tariffs) -> list[Money]:
        """Bilans en euros (EUR-02 à EUR-04), découpés aux changements de tarif."""
        now = self._clock()

        def midnight(d: date) -> datetime:
            return datetime.combine(d, datetime.min.time(), self.tz)

        result = []
        for bounds in periods(period, first, last, self.tz):
            total: Money | None = None
            for start, end, tariff in segments(bounds.start, bounds.end, tariffs, midnight):
                part = self._money_part(PeriodBounds(bounds.label, start, end), tariff, now)
                total = part if total is None else total + part
            result.append((total or Money()).rounded())
        return result

    def _money_part(self, bounds: PeriodBounds, tariff: Tariff | None, now: datetime) -> Money:
        if tariff is None or bounds.start >= now:
            return Money()
        price = tariff.price
        imp = self._delta(self._linky, m.ENERGY_IMPORT_TOTAL, bounds, now).kwh
        exp = self._delta(self._linky, m.ENERGY_EXPORT_TOTAL, bounds, now).kwh
        prod = self._delta(self._production, m.ENERGY_TOTAL, bounds, now).kwh
        cost = None if imp is None else imp * price
        if prod is None:
            return Money(cost, priced=True)
        if exp is not None:
            exact = max(prod - exp, 0.0) * price
            return Money(cost, exact, exact, exact, True)
        # Injection non mesurée : quand la maison soutire, elle n'injecte pas (EUR-04).
        end = min(bounds.end, now)
        sure = self._store.energy_while_positive(
            self._production, m.POWER_AC, self._linky, m.POWER_IMPORT, bounds.start, end
        )
        low = None if sure is None else min(sure, prod) * price
        return Money(cost, None, low, prod * price, True)

    def curve(
        self, source: str, metric: str, start: datetime, end: datetime, step_s: int
    ) -> list[SamplePoint]:
        return self._store.samples(source, metric, start, end, step_s)

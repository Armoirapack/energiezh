"""Service d'historique : bilans par période et courbes, à partir du stockage."""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from energiezh.core.stats import EnergyBalance, Period, PeriodBounds, periods
from energiezh.domain import metrics as m
from energiezh.domain.clock import Clock, utcnow
from energiezh.ports.store import HistoryStore, SamplePoint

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

    def curve(
        self, source: str, metric: str, start: datetime, end: datetime, step_s: int
    ) -> list[SamplePoint]:
        return self._store.samples(source, metric, start, end, step_s)

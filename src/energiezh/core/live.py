"""État « en direct » : dernière valeur de chaque métrique et état des sources."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from energiezh.domain import metrics as m
from energiezh.domain.events import Event, SourceStatus
from energiezh.domain.measurement import Measurement


@dataclass(frozen=True, slots=True)
class LiveValue:
    value: float
    unit: str
    ts: datetime
    stale: bool


@dataclass(frozen=True, slots=True)
class LiveSnapshot:
    ts: datetime
    values: dict[str, dict[str, LiveValue]]  # source -> métrique -> valeur
    sources: dict[str, SourceStatus]
    house_consumption: float | None  # VA ≈ W, None si données incomplètes ou périmées


@dataclass
class LiveState:
    """Accumule les événements du bus pour l'affichage temps réel.

    ``max_age`` : âge au-delà duquel une valeur d'une source est déclarée périmée.
    """

    max_age: dict[str, timedelta] = field(default_factory=dict)
    default_max_age: timedelta = timedelta(minutes=2)
    linky_source: str = "linky"
    production_source: str = "deye"
    _values: dict[str, dict[str, Measurement]] = field(default_factory=dict)
    _sources: dict[str, SourceStatus] = field(default_factory=dict)

    def apply(self, event: Event) -> None:
        if isinstance(event, SourceStatus):
            self._sources[event.source] = event
        else:
            self._values.setdefault(event.source, {})[event.metric] = event

    def _is_stale(self, measurement: Measurement, now: datetime) -> bool:
        limit = self.max_age.get(measurement.source, self.default_max_age)
        return now - measurement.ts > limit

    def snapshot(self, now: datetime) -> LiveSnapshot:
        values = {
            source: {
                metric: LiveValue(meas.value, meas.unit.value, meas.ts, self._is_stale(meas, now))
                for metric, meas in metrics.items()
            }
            for source, metrics in self._values.items()
        }
        return LiveSnapshot(
            ts=now,
            values=values,
            sources=dict(self._sources),
            house_consumption=self._house_consumption(values),
        )

    def _house_consumption(self, values: dict[str, dict[str, LiveValue]]) -> float | None:
        """Consommation maison = soutirage + production - injection.

        Mélange VA (Linky) et W (onduleur) : approximation acceptable pour l'affichage.
        """
        linky = values.get(self.linky_source, {})
        prod = values.get(self.production_source, {})
        parts = [linky.get(m.POWER_IMPORT), linky.get(m.POWER_EXPORT), prod.get(m.POWER_AC)]
        if any(p is None or p.stale for p in parts):
            return None
        imp, exp, ac = (p.value for p in parts if p is not None)
        return max(imp + ac - exp, 0.0)

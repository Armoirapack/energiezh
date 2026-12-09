"""État « en direct » : dernière valeur de chaque métrique et état des sources."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from fluzh.domain import metrics as m
from fluzh.domain.events import Event, SourceStatus
from fluzh.domain.measurement import Measurement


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
        elif isinstance(event, Measurement):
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
        Sans mesure d'injection (Linky en mode historique) : si l'on soutire, on
        n'injecte pas (injection = 0) ; si le soutirage est nul, la consommation
        est inconnue (le surplus injecté n'est pas mesuré).
        """
        linky = values.get(self.linky_source, {})
        imp = linky.get(m.POWER_IMPORT)
        exp = linky.get(m.POWER_EXPORT)
        ac = values.get(self.production_source, {}).get(m.POWER_AC)
        if imp is None or imp.stale or ac is None or ac.stale:
            return None
        if exp is None or exp.stale:
            if imp.value <= 0:
                return None
            exported = 0.0
        else:
            exported = exp.value
        return max(imp.value + ac.value - exported, 0.0)

"""Port « historique » : stockage des mesures minute par minute et des relevés d'index."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Sample:
    """Agrégat d'une métrique sur une minute (``ts`` = début de la minute, UTC)."""

    ts: datetime
    source: str
    metric: str
    avg: float
    min: float
    max: float
    count: int
    unit: str


@dataclass(frozen=True, slots=True)
class Reading:
    """Relevé d'un index (compteur cumulé) à un instant donné."""

    ts: datetime
    source: str
    metric: str
    value: float
    unit: str


@dataclass(frozen=True, slots=True)
class SamplePoint:
    """Point d'une courbe, regroupé sur un pas de temps (``ts`` = début du pas)."""

    ts: datetime
    avg: float
    min: float
    max: float


class SupportsBackup(Protocol):
    def backup(self, dest: Path) -> None:
        """Copie cohérente de toute la base dans ``dest``, sans bloquer les écritures."""
        ...


class HistoryStore(Protocol):
    def write(self, samples: Sequence[Sample], readings: Sequence[Reading]) -> None:
        """Écrit en une transaction. Une minute déjà présente est fusionnée (moyenne pondérée)."""
        ...

    def reading_at_or_before(self, source: str, metric: str, ts: datetime) -> Reading | None: ...

    def first_reading_between(
        self, source: str, metric: str, start: datetime, end: datetime
    ) -> Reading | None: ...

    def samples(
        self, source: str, metric: str, start: datetime, end: datetime, step_s: int
    ) -> list[SamplePoint]: ...

    def purge_samples_before(self, ts: datetime) -> int: ...

    def energy_while_positive(
        self,
        source: str,
        metric: str,
        condition_source: str,
        condition_metric: str,
        start: datetime,
        end: datetime,
    ) -> float | None:
        """Énergie (kWh) d'une puissance (W) pendant les minutes où une autre puissance est
        restée positive toute la minute ; ``None`` sans aucune mesure (EUR-04)."""
        ...

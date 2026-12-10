"""Tarifs datés et bilans en euros (spec 010, EUR-01 à EUR-05)."""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise
from typing import Any


@dataclass(frozen=True, slots=True)
class Tariff:
    start: date
    price: float  # € TTC par kWh
    label: str = ""


@dataclass(frozen=True, slots=True)
class Tariffs:
    """Tarifs successifs : chacun vaut jusqu'au début du suivant."""

    items: tuple[Tariff, ...] = ()

    @classmethod
    def from_setting(cls, rows: Sequence[dict[str, Any]]) -> "Tariffs":
        items = (
            Tariff(date.fromisoformat(str(r["start"])), float(r["price"]), str(r.get("label", "")))
            for r in rows
        )
        return cls(tuple(sorted(items, key=lambda t: t.start)))

    @classmethod
    def from_value(cls, value: object) -> "Tariffs":
        """Depuis la valeur du réglage ``tarifs.liste`` (déjà contrôlée)."""
        rows = value if isinstance(value, list) else []
        return cls.from_setting([r for r in rows if isinstance(r, dict)])

    def on(self, day: date) -> Tariff | None:
        current = None
        for t in self.items:
            if t.start <= day:
                current = t
        return current

    def changes_between(self, start: date, end: date) -> list[date]:
        """Dates de changement de tarif strictement dans ]start, end[."""
        return [t.start for t in self.items if start < t.start < end]


@dataclass(frozen=True, slots=True)
class Money:
    """Bilan en euros d'une période ; ``None`` = inconnu.

    Économie due aux panneaux : exacte si l'injection est mesurée, sinon fourchette
    (EUR-04). ``priced`` est faux si une partie de la période n'a pas de tarif.
    """

    cost: float | None = None  # électricité achetée
    savings: float | None = None  # économie exacte
    savings_min: float | None = None
    savings_max: float | None = None
    priced: bool = False

    def __add__(self, other: "Money") -> "Money":
        def add(a: float | None, b: float | None) -> float | None:
            return None if a is None or b is None else a + b

        return Money(
            add(self.cost, other.cost),
            add(self.savings, other.savings),
            add(self.savings_min, other.savings_min),
            add(self.savings_max, other.savings_max),
            self.priced and other.priced,
        )

    def rounded(self) -> "Money":
        def r(x: float | None) -> float | None:
            return None if x is None else round(x, 2)

        return Money(
            r(self.cost), r(self.savings), r(self.savings_min), r(self.savings_max), self.priced
        )


def segments(
    start: datetime, end: datetime, tariffs: Tariffs, midnight: Callable[[date], datetime]
) -> Iterator[tuple[datetime, datetime, Tariff | None]]:
    """Découpe [start, end) aux changements de tarif ; ``midnight(day)`` : minuit local."""
    cuts = [midnight(d) for d in tariffs.changes_between(start.date(), end.date())]
    cuts = [c for c in cuts if start < c < end]
    bounds = [start, *cuts, end]
    for a, b in pairwise(bounds):
        yield a, b, tariffs.on(a.date())  # bornes en heure locale

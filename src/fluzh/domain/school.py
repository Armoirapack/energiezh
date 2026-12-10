"""Vacances scolaires (spec 009, CSL-03)."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Holiday:
    """Vacances : du premier jour (inclus) au jour de la reprise (exclu), dates locales."""

    start: date
    end: date
    label: str

    def __contains__(self, day: date) -> bool:
        return self.start <= day < self.end

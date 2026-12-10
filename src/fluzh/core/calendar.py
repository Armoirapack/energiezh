"""Jours d'école et jours sans école (spec 009, CSL-02, CSL-03, règle T4)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache

from fluzh.domain.school import Holiday


def easter(year: int) -> date:
    """Dimanche de Pâques (calendrier grégorien, algorithme anonyme)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ll = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ll) // 451
    month, day = divmod(h + ll - 7 * m + 114, 31)
    return date(year, month, day + 1)


@cache
def public_holidays(year: int) -> dict[date, str]:
    """Jours fériés de France métropolitaine (hors Alsace-Moselle)."""
    e = easter(year)
    return {
        date(year, 1, 1): "Jour de l'an",
        e + timedelta(days=1): "Lundi de Pâques",
        date(year, 5, 1): "Fête du Travail",
        date(year, 5, 8): "Victoire 1945",
        e + timedelta(days=39): "Ascension",
        e + timedelta(days=50): "Lundi de Pentecôte",
        date(year, 7, 14): "Fête nationale",
        date(year, 8, 15): "Assomption",
        date(year, 11, 1): "Toussaint",
        date(year, 11, 11): "Armistice",
        date(year, 12, 25): "Noël",
    }


@dataclass(frozen=True, slots=True)
class SchoolCalendar:
    """Vacances connues ; ``known_until`` : premier jour dont on ne sait plus rien."""

    holidays: tuple[Holiday, ...] = ()
    known_from: date | None = None
    known_until: date | None = None

    @classmethod
    def of(cls, holidays: Iterable[Holiday]) -> "SchoolCalendar":
        hs = tuple(sorted(set(holidays), key=lambda h: (h.start, h.end)))
        if not hs:
            return cls()
        first = hs[0].start  # connu depuis la rentrée qui précède les premières vacances
        known_from = date(first.year if first.month >= 9 else first.year - 1, 9, 1)
        return cls(hs, known_from, max(h.end for h in hs))

    def knows(self, day: date) -> bool:
        return (
            self.known_from is not None
            and self.known_until is not None
            and self.known_from <= day < self.known_until
        )

    def holiday(self, day: date) -> Holiday | None:
        for h in self.holidays:
            if day in h:
                return h
        return None


WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


@dataclass(frozen=True, slots=True)
class DayInfo:
    """Le jour est-il « sans école » pour le profil chambre (P2) ? Avec la raison."""

    school: bool
    reason: str  # ex. « samedi », « Toussaint (férié) », « vacances de Noël »
    calendar_unknown: bool = False  # T4 : vacances inconnues pour ce jour


def day_info(day: date, calendar: SchoolCalendar, kinds: Sequence[str]) -> DayInfo:
    """``kinds`` : jours sans école retenus dans les réglages (week-end, feries, vacances)."""
    weekday = WEEKDAYS[day.weekday()]
    if "week-end" in kinds and day.weekday() >= 5:
        return DayInfo(False, weekday)
    if "feries" in kinds and (name := public_holidays(day.year).get(day)):
        return DayInfo(False, f"{name}, férié")
    if "vacances" in kinds:
        if not calendar.knows(day):
            return DayInfo(False, "calendrier scolaire inconnu", calendar_unknown=True)
        if (h := calendar.holiday(day)) is not None:
            return DayInfo(False, h.label[:1].lower() + h.label[1:])
    return DayInfo(True, f"{weekday}, jour d'école")

"""Soleil (CSL-01), jours fériés (CSL-02) et calendrier scolaire (CSL-03)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from fluzh.core import sun
from fluzh.core.calendar import SchoolCalendar, day_info, easter, public_holidays
from fluzh.domain.school import Holiday

TZ = ZoneInfo("Europe/Paris")
PARIS = (48.8566, 2.3522)
BREST = (48.39, -4.49)
ALL = ("week-end", "feries", "vacances")

# Éphéméride de référence (bibliothèque astral, contrôlée avec les tables publiées pour Paris).
REFERENCE = [
    (PARIS, date(2026, 3, 20), "06:53:57", "19:03:00"),
    (PARIS, date(2026, 6, 21), "05:47:16", "21:57:32"),
    (PARIS, date(2026, 10, 25), "07:26:30", "17:42:01"),
    (PARIS, date(2026, 12, 21), "08:41:35", "16:55:44"),
    (BREST, date(2026, 6, 21), "06:16:51", "22:22:42"),
    (BREST, date(2026, 12, 21), "09:06:55", "17:25:09"),
    (BREST, date(2030, 3, 29), "07:02:35", "19:43:41"),
]


def _at(day: date, hms: str) -> datetime:
    h, m, s = (int(x) for x in hms.split(":"))
    return datetime(day.year, day.month, day.day, h, m, s, tzinfo=TZ)


@pytest.mark.spec("CSL-01")
@pytest.mark.parametrize(("place", "day", "rise", "set_"), REFERENCE)
def test_lever_et_coucher_a_moins_de_2_minutes(
    place: tuple[float, float], day: date, rise: str, set_: str
) -> None:
    got_rise = sun.sunrise(day, *place)
    got_set = sun.sunset(day, *place)
    assert got_rise is not None
    assert got_set is not None
    assert abs(got_rise - _at(day, rise)) < timedelta(minutes=2)
    assert abs(got_set - _at(day, set_)) < timedelta(minutes=2)


@pytest.mark.spec("CSL-01")
def test_position_du_soleil() -> None:
    p = sun.position(datetime(2026, 6, 21, 15, 0, tzinfo=TZ), *PARIS)
    assert p.azimuth == pytest.approx(213.72, abs=0.2)
    assert p.elevation == pytest.approx(61.3, abs=0.2)
    p = sun.position(datetime(2026, 12, 21, 9, 30, tzinfo=TZ), *PARIS)
    assert p.azimuth == pytest.approx(135.4, abs=0.2)
    assert p.elevation == pytest.approx(5.24, abs=0.2)
    night = sun.position(datetime(2026, 12, 21, 23, 0, tzinfo=TZ), *PARIS)
    assert night.elevation < 0


@pytest.mark.spec("CSL-01")
def test_pas_de_lever_au_dela_du_cercle_polaire() -> None:
    assert sun.sunrise(date(2026, 12, 21), 78.2, 15.6) is None  # Svalbard, nuit polaire
    assert sun.sunset(date(2026, 6, 21), 78.2, 15.6) is None


@pytest.mark.spec("CSL-02")
def test_paques_2026_a_2035() -> None:
    expected = {
        2026: date(2026, 4, 5),
        2027: date(2027, 3, 28),
        2028: date(2028, 4, 16),
        2029: date(2029, 4, 1),
        2030: date(2030, 4, 21),
        2031: date(2031, 4, 13),
        2032: date(2032, 3, 28),
        2033: date(2033, 4, 17),
        2034: date(2034, 4, 9),
        2035: date(2035, 3, 25),
    }
    assert {y: easter(y) for y in expected} == expected
    for year in expected:
        days = public_holidays(year)
        assert len(days) == 11
        e = easter(year)
        assert days[e + timedelta(days=1)] == "Lundi de Pâques"
        assert days[e + timedelta(days=39)] == "Ascension"
        assert days[e + timedelta(days=50)] == "Lundi de Pentecôte"
        assert (e + timedelta(days=39)).weekday() == 3  # un jeudi


@pytest.mark.spec("CSL-02")
def test_jours_feries_2026() -> None:
    days = public_holidays(2026)
    assert date(2026, 5, 14) in days  # Ascension
    assert date(2026, 5, 25) in days  # Pentecôte
    assert date(2026, 7, 14) in days
    assert date(2026, 11, 11) in days


TOUSSAINT = Holiday(date(2026, 10, 17), date(2026, 11, 2), "Vacances de la Toussaint")
NOEL = Holiday(date(2026, 12, 19), date(2027, 1, 4), "Vacances de Noël")
CAL = SchoolCalendar.of([NOEL, TOUSSAINT, TOUSSAINT])


@pytest.mark.spec("CSL-03")
def test_vacances_du_debut_inclus_a_la_reprise_exclue() -> None:
    assert CAL.holidays == (TOUSSAINT, NOEL)  # triées, sans doublon
    assert CAL.known_until == date(2027, 1, 4)
    assert day_info(date(2026, 10, 16), CAL, ALL).school  # vendredi : école
    assert day_info(date(2026, 10, 19), CAL, ALL).reason == "vacances de la Toussaint"
    assert day_info(date(2026, 11, 2), CAL, ALL).school  # lundi de la reprise
    assert day_info(date(2026, 12, 24), CAL, ALL).school is False


@pytest.mark.spec("CSL-03")
def test_jours_sans_ecole_selon_les_reglages() -> None:
    saturday = date(2026, 12, 12)
    assert day_info(saturday, CAL, ALL) == day_info(saturday, CAL, ("week-end",))
    assert day_info(saturday, CAL, ALL).reason == "samedi"
    assert day_info(saturday, CAL, ("vacances",)).school  # week-end non coché
    armistice = date(2026, 11, 11)
    assert day_info(armistice, CAL, ALL).reason == "Armistice, férié"
    assert day_info(armistice, CAL, ("week-end",)).school
    assert day_info(date(2026, 12, 8), CAL, ALL) == day_info(date(2026, 12, 8), CAL, ())
    assert day_info(date(2026, 12, 8), CAL, ALL).reason == "mardi, jour d'école"


@pytest.mark.spec("CSL-03")
def test_calendrier_inconnu_jour_sans_ecole_t4() -> None:
    later = date(2027, 3, 9)  # mardi, au-delà des vacances connues
    info = day_info(later, CAL, ALL)
    assert (info.school, info.calendar_unknown) == (False, True)
    assert day_info(later, SchoolCalendar(), ALL).calendar_unknown
    assert day_info(later, CAL, ("week-end",)).school  # vacances non cochées : rien d'inconnu
    assert not SchoolCalendar().knows(later)

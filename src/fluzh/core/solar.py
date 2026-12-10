"""Prévision de la production solaire (spec 010, PRD-03 à PRD-07).

Modèle simple et vérifiable : rayonnement reçu par le plan des panneaux, rendement,
température, plafond de l'onduleur ; puis une correction apprise heure par heure
d'après la production réelle des 30 derniers jours.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fluzh.domain.weather import HourForecast, Irradiance, IrradianceHour

YIELD = 0.95  # rendement global de départ (pic d'environ 1 900 W constaté)
TEMP_COEF = -0.004  # par degré de cellule au-dessus de 25 °C
CELL_HEATING = 0.025  # °C par W/m² reçu
CORRECTION_DAYS = 30
CORRECTION_MIN_DAYS = 7
CORRECTION_BOUNDS = (0.3, 1.5)
MIN_FORECAST_W = 50.0  # heures retenues pour la correction (PRD-04)
SUSPECT_FORECAST_W = 500.0  # PRD-07 : production nulle malgré ce qui était prévu
SUSPECT_HOURS = 2


@dataclass(frozen=True, slots=True)
class PanelSettings:
    peak_kw: float = 2.0
    tilt: int = 45
    azimuth: int = 136  # 0 = nord, 90 = est, 180 = sud
    inverter_w: int = 2000

    @classmethod
    def from_values(cls, v: Mapping[str, Any]) -> "PanelSettings":
        return cls(
            float(v["panneaux.puissance_crete"]),
            int(v["panneaux.inclinaison"]),
            int(v["panneaux.orientation"]),
            int(v["panneaux.onduleur_max"]),
        )


def model_power(hour: IrradianceHour, p: PanelSettings) -> float:
    """Puissance moyenne prévue sur l'heure (W), sans correction (PRD-03)."""
    g = max(hour.tilted_w_m2, 0.0)
    if g == 0:
        return 0.0
    cell = hour.temperature + CELL_HEATING * g
    temp_factor = 1 + TEMP_COEF * (cell - 25)
    watts = p.peak_kw * 1000 * g / 1000 * YIELD * temp_factor
    return max(0.0, min(watts, float(p.inverter_w)))


@dataclass(frozen=True, slots=True)
class HourPair:
    """Une heure passée : ce qui était prévu la veille et ce qui a été produit."""

    start: datetime
    forecast_w: float
    actual_w: float | None


def suspect_hours(pairs: Sequence[HourPair], tz: ZoneInfo) -> set[datetime]:
    """PRD-07 : production nulle 2 heures de suite malgré plus de 500 W prévus, 10 h à 16 h."""
    flagged: set[datetime] = set()
    run: list[datetime] = []
    for pair in sorted(pairs, key=lambda x: x.start):
        local = pair.start.astimezone(tz)
        bad = (
            10 <= local.hour < 16
            and pair.forecast_w > SUSPECT_FORECAST_W
            and pair.actual_w is not None
            and pair.actual_w < 1
        )
        if bad and run and pair.start - run[-1] == timedelta(hours=1):
            run.append(pair.start)
        elif bad:
            run = [pair.start]
        else:
            run = []
        if len(run) >= SUSPECT_HOURS:
            flagged.update(run)
    return flagged


def learn_correction(pairs: Sequence[HourPair], tz: ZoneInfo, today: date) -> dict[int, float]:
    """Rapport réel / prévu par heure locale de la journée, sur 30 jours glissants (PRD-04).

    Neutre (1) avec moins de 7 jours de données ; heures suspectes écartées ; borné.
    """
    since = today - timedelta(days=CORRECTION_DAYS)
    suspect = suspect_hours(pairs, tz)
    days: set[date] = set()
    sums: dict[int, tuple[float, float]] = {}
    for pair in pairs:
        local = pair.start.astimezone(tz)
        if not since <= local.date() < today or pair.actual_w is None:
            continue
        if pair.start in suspect or pair.forecast_w < MIN_FORECAST_W:
            continue
        days.add(local.date())
        actual, forecast = sums.get(local.hour, (0.0, 0.0))
        sums[local.hour] = (actual + pair.actual_w, forecast + pair.forecast_w)
    if len(days) < CORRECTION_MIN_DAYS:
        return {}
    lo, hi = CORRECTION_BOUNDS
    return {h: min(hi, max(lo, a / f)) for h, (a, f) in sums.items() if f > 0}


def forecast_hours(
    irradiance: Irradiance,
    p: PanelSettings,
    correction: Mapping[int, float],
    tz: ZoneInfo,
) -> list[HourForecast]:
    out = []
    for h in irradiance.hours:
        factor = correction.get(h.start.astimezone(tz).hour, 1.0)
        watts = min(model_power(h, p) * factor, float(p.inverter_w))
        out.append(HourForecast(h.start, round(watts, 1)))
    return out


@dataclass(frozen=True, slots=True)
class DayForecast:
    day: date
    kwh: float
    best_start: datetime | None  # meilleur créneau de 3 heures
    best_kwh: float
    hours: tuple[HourForecast, ...]


BEST_WINDOW = 3


def by_day(hours: Sequence[HourForecast], tz: ZoneInfo) -> list[DayForecast]:
    days: dict[date, list[HourForecast]] = {}
    for h in hours:
        days.setdefault(h.start.astimezone(tz).date(), []).append(h)
    out = []
    for d, hs in sorted(days.items()):
        hs.sort(key=lambda x: x.start)
        best_start, best = None, 0.0
        for i in range(len(hs) - BEST_WINDOW + 1):
            window = hs[i : i + BEST_WINDOW]
            if window[-1].start - window[0].start != timedelta(hours=BEST_WINDOW - 1):
                continue
            kwh = sum(x.watts for x in window) / 1000
            if kwh > best:
                best_start, best = window[0].start, kwh
        total = round(sum(x.watts for x in hs) / 1000, 2)
        out.append(DayForecast(d, total, best_start, round(best, 2), tuple(hs)))
    return out

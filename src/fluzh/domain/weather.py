"""Météo prévue et mesurée (spec 009, CSL-04, CSL-05)."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum

SLOT = timedelta(minutes=15)

# Codes météo de l'OMS (WMO 4677) utilisés par les règles.
STORM_CODES = frozenset({95, 96, 99})  # orage, avec ou sans grêle (C2)
HEAVY_RAIN_CODES = frozenset({63, 65, 66, 67, 81, 82})  # pluie ou averse moyenne ou forte (C3)
SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})  # neige (C1)


@dataclass(frozen=True, slots=True)
class WeatherSlot:
    """Un quart d'heure, de ``start`` (UTC) à ``start + 15 min``."""

    start: datetime
    rain_mm_h: float  # pluie et averses, en mm par heure
    precipitation_mm: float  # toutes précipitations du quart d'heure (pluie, neige fondue)
    snowfall_cm: float
    code: int  # code météo OMS
    temperature: float  # °C


@dataclass(frozen=True, slots=True)
class DailyWeather:
    day: date  # date locale
    tmax: float  # °C
    sunshine_h: float  # ensoleillement prévu, en heures


@dataclass(frozen=True, slots=True)
class Forecast:
    fetched: datetime  # UTC
    slots: tuple[WeatherSlot, ...]  # triés, du passé récent aux heures à venir
    daily: tuple[DailyWeather, ...]
    snow_depth_m: float = 0.0  # neige au sol, maintenant

    def slot_at(self, t: datetime) -> WeatherSlot | None:
        for s in self.slots:
            if s.start <= t < s.start + SLOT:
                return s
        return None

    def between(self, start: datetime, end: datetime) -> list[WeatherSlot]:
        """Quarts d'heure qui chevauchent [start, end)."""
        return [s for s in self.slots if s.start < end and s.start + SLOT > start]

    def day(self, d: date) -> DailyWeather | None:
        for x in self.daily:
            if x.day == d:
                return x
        return None


class SensorKind(StrEnum):
    RAIN = "pluie"  # mm/h
    SUNSHINE = "soleil"  # W/m²
    TEMPERATURE = "temperature"  # °C


@dataclass(frozen=True, slots=True)
class SensorReading:
    kind: SensorKind
    value: float
    ts: datetime  # UTC
    name: str = ""


@dataclass(frozen=True, slots=True)
class SensorReadings:
    readings: dict[SensorKind, SensorReading] = field(default_factory=dict)

    def fresh(self, kind: SensorKind, now: datetime, max_age: timedelta) -> float | None:
        r = self.readings.get(kind)
        if r is None or now - r.ts > max_age:
            return None
        return r.value


@dataclass(frozen=True, slots=True)
class IrradianceHour:
    """Une heure de prévision, de ``start`` (UTC) à ``start + 1 h`` (spec 010)."""

    start: datetime
    tilted_w_m2: float  # rayonnement reçu par le plan des panneaux
    temperature: float  # °C, air


@dataclass(frozen=True, slots=True)
class Irradiance:
    fetched: datetime
    hours: tuple[IrradianceHour, ...]


@dataclass(frozen=True, slots=True)
class HourForecast:
    """Production prévue (W, moyenne) de ``start`` (UTC) à ``start + 1 h``."""

    start: datetime
    watts: float


# ---- pluie dans l'heure (spec 011) ---------------------------------------------------

NOWCAST_STEP = timedelta(minutes=5)
DRY_MM_H = 0.1  # en dessous : sec
STRONG_MM_H = 7.5  # pluie forte


def rain_level(mm_h: float, moderate: float = 2.5) -> str:
    """Mot affiché, comme Météo-France ; « modérée » suit le seuil de la règle C3."""
    if mm_h < DRY_MM_H:
        return "sec"
    if mm_h < moderate:
        return "pluie faible"
    if mm_h < max(STRONG_MM_H, moderate):
        return "pluie modérée"
    return "pluie forte"


@dataclass(frozen=True, slots=True)
class RainStep:
    """Cinq minutes, de ``start`` (UTC) à ``start + 5 min`` ; pluie en mm/h."""

    start: datetime
    mm_h: float


@dataclass(frozen=True, slots=True)
class RainNowcast:
    """Prévision immédiate de la pluie à la maison (PIAF de Météo-France, PLU-03).

    ``run`` : heure de la prévision (UTC) ; ``steps`` : triés, par pas de 5 minutes.
    """

    run: datetime
    fetched: datetime
    steps: tuple[RainStep, ...]

    def at(self, t: datetime) -> RainStep | None:
        for s in self.steps:
            if s.start <= t < s.start + NOWCAST_STEP:
                return s
        return None

    def between(self, start: datetime, end: datetime) -> list[RainStep]:
        """Pas de 5 minutes qui chevauchent [start, end)."""
        return [s for s in self.steps if s.start < end and s.start + NOWCAST_STEP > start]

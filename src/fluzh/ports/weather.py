"""Ports « météo », « capteurs », « calendrier scolaire » (spec 009) et « pluie dans
l'heure » (spec 011)."""

from typing import Protocol

from fluzh.domain.school import Holiday
from fluzh.domain.weather import Forecast, Irradiance, RainNowcast, SensorReadings


class WeatherUnavailableError(Exception):
    """Prévisions illisibles ou service injoignable."""


class WeatherProvider(Protocol):
    async def fetch(self, latitude: float, longitude: float) -> Forecast: ...


class Sensors(Protocol):
    """Capteurs locaux (EX-13) : pluie, ensoleillement, température. Aucun en 0.10.0."""

    def readings(self) -> SensorReadings: ...


class SchoolCalendarProvider(Protocol):
    async def fetch(self) -> list[Holiday]: ...


class IrradianceProvider(Protocol):
    """Rayonnement prévu sur le plan des panneaux (spec 010, PRD-02)."""

    async def fetch(
        self, latitude: float, longitude: float, tilt: int, azimuth: int
    ) -> Irradiance: ...


class RainNowcastProvider(Protocol):
    """Prévision immédiate de la pluie (spec 011) : dernière prévision PIAF de Météo-France
    au point de grille le plus proche."""

    async def fetch(self, latitude: float, longitude: float) -> RainNowcast: ...

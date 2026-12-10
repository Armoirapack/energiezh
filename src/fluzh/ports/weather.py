"""Ports « météo », « capteurs » et « calendrier scolaire » (spec 009)."""

from typing import Protocol

from fluzh.domain.school import Holiday
from fluzh.domain.weather import Forecast, Irradiance, SensorReadings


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

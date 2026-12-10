"""Prévisions Open-Meteo (spec 009, CSL-04) : gratuit, sans compte ni clé.

Seules les coordonnées arrondies de la maison sont envoyées. Les quarts d'heure
(« minutely_15 ») donnent la pluie de chaque quart d'heure, convertie ici en mm/h.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fluzh.adapters.http import JsonGetter, json_getter
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.weather import DailyWeather, Forecast, Irradiance, IrradianceHour, WeatherSlot
from fluzh.ports.weather import WeatherUnavailableError

BASE_URL = "https://api.open-meteo.com/v1/forecast"
QUARTER = ("precipitation", "rain", "showers", "snowfall", "weather_code", "temperature_2m")


def forecast_url(latitude: float, longitude: float, timezone: str) -> str:
    query = {
        "latitude": f"{latitude:.2f}",
        "longitude": f"{longitude:.2f}",
        "minutely_15": ",".join(QUARTER),
        "hourly": "snow_depth",
        "daily": "temperature_2m_max,sunshine_duration",
        "timezone": timezone,
        "timeformat": "unixtime",
        "past_days": 1,
        "forecast_days": 2,
    }
    return f"{BASE_URL}?{urlencode(query, safe=',')}"


def _num(values: list[Any], i: int) -> float:
    v = values[i] if i < len(values) else None
    return 0.0 if v is None else float(v)


def parse_forecast(data: Any, fetched: datetime) -> Forecast:
    """Réponse Open-Meteo → prévisions. Une valeur de quart d'heure couvre le quart
    d'heure qui précède son horodatage."""
    try:
        q = data["minutely_15"]
        times = q["time"]
        slots = []
        for i, t in enumerate(times):
            code = q["weather_code"][i]
            temp = q["temperature_2m"][i]
            if code is None or temp is None:
                continue
            slots.append(
                WeatherSlot(
                    datetime.fromtimestamp(t, UTC) - timedelta(minutes=15),
                    round((_num(q["rain"], i) + _num(q["showers"], i)) * 4, 2),
                    _num(q["precipitation"], i),
                    _num(q["snowfall"], i),
                    int(code),
                    float(temp),
                )
            )
        offset = timedelta(seconds=int(data.get("utc_offset_seconds", 0)))
        d = data["daily"]
        daily = []
        for i, t in enumerate(d["time"]):
            tmax, sunshine = d["temperature_2m_max"][i], d["sunshine_duration"][i]
            if tmax is None or sunshine is None:
                continue
            day = (datetime.fromtimestamp(t, UTC) + offset).date()
            daily.append(DailyWeather(day, float(tmax), round(float(sunshine) / 3600, 2)))
        h = data.get("hourly", {})
        depth = 0.0
        for i, t in enumerate(h.get("time", [])):
            if datetime.fromtimestamp(t, UTC) <= fetched:
                depth = _num(h["snow_depth"], i)
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise WeatherUnavailableError(f"réponse Open-Meteo inattendue : {exc}") from exc
    if not slots:
        raise WeatherUnavailableError("réponse Open-Meteo sans prévision")
    return Forecast(fetched, tuple(slots), tuple(daily), depth)


class OpenMeteo:
    """Implémente ``WeatherProvider``."""

    def __init__(
        self, timezone: str, *, get: JsonGetter | None = None, clock: Clock = utcnow
    ) -> None:
        self._timezone = timezone
        self._get = get or json_getter()
        self._clock = clock

    async def fetch(self, latitude: float, longitude: float) -> Forecast:
        url = forecast_url(round(latitude, 2), round(longitude, 2), self._timezone)
        try:
            data = await self._get(url)
        except OSError as exc:
            raise WeatherUnavailableError(f"Open-Meteo injoignable : {exc}") from exc
        except ValueError as exc:
            raise WeatherUnavailableError(f"réponse Open-Meteo illisible : {exc}") from exc
        return parse_forecast(data, self._clock())


# ---- rayonnement sur le plan des panneaux (spec 010, PRD-02) ------------------------


def irradiance_url(latitude: float, longitude: float, tilt: int, azimuth: int) -> str:
    """``azimuth`` en degrés depuis le nord ; Open-Meteo compte depuis le sud (-90 = est)."""
    om_azimuth = azimuth % 360 - 180
    query = {
        "latitude": f"{latitude:.2f}",
        "longitude": f"{longitude:.2f}",
        "hourly": "global_tilted_irradiance,temperature_2m",
        "tilt": tilt,
        "azimuth": om_azimuth,
        "timeformat": "unixtime",
        "forecast_days": 4,
    }
    return f"{BASE_URL}?{urlencode(query, safe=',')}"


def parse_irradiance(data: Any, fetched: datetime) -> Irradiance:
    """Une valeur horaire de rayonnement est la moyenne de l'heure qui précède."""
    try:
        h = data["hourly"]
        hours = []
        for i, t in enumerate(h["time"]):
            g, temp = h["global_tilted_irradiance"][i], h["temperature_2m"][i]
            if g is None or temp is None:
                continue
            start = datetime.fromtimestamp(t, UTC) - timedelta(hours=1)
            hours.append(IrradianceHour(start, float(g), float(temp)))
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise WeatherUnavailableError(f"réponse Open-Meteo inattendue : {exc}") from exc
    if not hours:
        raise WeatherUnavailableError("réponse Open-Meteo sans rayonnement")
    return Irradiance(fetched, tuple(hours))


class OpenMeteoIrradiance:
    """Implémente ``IrradianceProvider``."""

    def __init__(self, *, get: JsonGetter | None = None, clock: Clock = utcnow) -> None:
        self._get = get or json_getter()
        self._clock = clock

    async def fetch(self, latitude: float, longitude: float, tilt: int, azimuth: int) -> Irradiance:
        url = irradiance_url(round(latitude, 2), round(longitude, 2), tilt, azimuth)
        try:
            data = await self._get(url)
        except OSError as exc:
            raise WeatherUnavailableError(f"Open-Meteo injoignable : {exc}") from exc
        except ValueError as exc:
            raise WeatherUnavailableError(f"réponse Open-Meteo illisible : {exc}") from exc
        return parse_irradiance(data, self._clock())

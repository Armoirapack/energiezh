"""Position du soleil, lever et coucher (spec 009, CSL-01), calculés localement.

Algorithme de la NOAA (Solar Calculator), précis à la minute près pour les
latitudes de la France. Angles en degrés ; azimut compté depuis le nord, vers l'est.
"""

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

_J2000 = 2451545.0
_SUNRISE_ZENITH = 90.833  # réfraction et rayon du disque solaire


@dataclass(frozen=True, slots=True)
class SunPosition:
    azimuth: float  # 0 = nord, 90 = est, 180 = sud
    elevation: float  # hauteur au-dessus de l'horizon


def _julian_century(t: datetime) -> float:
    jd = t.timestamp() / 86400.0 + 2440587.5
    return (jd - _J2000) / 36525.0


def _declination_and_eq_time(jc: float) -> tuple[float, float]:
    """Déclinaison du soleil (degrés) et équation du temps (minutes)."""
    mean_long = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360
    mean_anom = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    ecc = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    m = math.radians(mean_anom)
    center = (
        math.sin(m) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
        + math.sin(2 * m) * (0.019993 - 0.000101 * jc)
        + math.sin(3 * m) * 0.000289
    )
    omega = math.radians(125.04 - 1934.136 * jc)
    app_long = mean_long + center - 0.00569 - 0.00478 * math.sin(omega)
    mean_obliq = 23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60
    obliq = math.radians(mean_obliq + 0.00256 * math.cos(omega))
    decl = math.degrees(math.asin(math.sin(obliq) * math.sin(math.radians(app_long))))
    y = math.tan(obliq / 2) ** 2
    lng = math.radians(mean_long)
    eq_time = 4 * math.degrees(
        y * math.sin(2 * lng)
        - 2 * ecc * math.sin(m)
        + 4 * ecc * y * math.sin(m) * math.cos(2 * lng)
        - 0.5 * y * y * math.sin(4 * lng)
        - 1.25 * ecc * ecc * math.sin(2 * m)
    )
    return decl, eq_time


def position(t: datetime, latitude: float, longitude: float) -> SunPosition:
    """Azimut et hauteur du soleil à l'instant ``t`` (avec fuseau)."""
    utc = t.astimezone(UTC)
    decl, eq_time = _declination_and_eq_time(_julian_century(utc))
    minutes = utc.hour * 60 + utc.minute + utc.second / 60
    solar_time = (minutes + eq_time + 4 * longitude) % 1440
    hour_angle = math.radians(solar_time / 4 - 180)
    lat, dec = math.radians(latitude), math.radians(decl)
    cos_zenith = math.sin(lat) * math.sin(dec) + math.cos(lat) * math.cos(dec) * math.cos(
        hour_angle
    )
    zenith = math.acos(max(-1.0, min(1.0, cos_zenith)))
    denom = math.cos(lat) * math.sin(zenith)
    if abs(denom) < 1e-9:
        azimuth = 180.0
    else:
        cos_az = (math.sin(lat) * math.cos(zenith) - math.sin(dec)) / denom
        az = math.degrees(math.acos(max(-1.0, min(1.0, cos_az))))
        azimuth = (az + 180) % 360 if hour_angle > 0 else (540 - az) % 360
    return SunPosition(azimuth, 90 - math.degrees(zenith))


def _event(day: date, latitude: float, longitude: float, rising: bool) -> datetime | None:
    """Lever (``rising``) ou coucher, en UTC ; ``None`` si le soleil ne se lève ou ne se
    couche pas ce jour-là. Deux passes : la seconde recalcule au moment trouvé."""
    guess = datetime.combine(day, time(12), UTC) - timedelta(hours=longitude / 15)
    for _ in range(2):
        decl, eq_time = _declination_and_eq_time(_julian_century(guess))
        lat, dec = math.radians(latitude), math.radians(decl)
        cos_ha = math.cos(math.radians(_SUNRISE_ZENITH)) / (
            math.cos(lat) * math.cos(dec)
        ) - math.tan(lat) * math.tan(dec)
        if not -1 <= cos_ha <= 1:
            return None
        ha = math.degrees(math.acos(cos_ha))
        noon = 720 - 4 * longitude - eq_time
        minutes = noon - 4 * ha if rising else noon + 4 * ha
        guess = datetime.combine(day, time(0), UTC) + timedelta(minutes=minutes)
    return guess


def sunrise(day: date, latitude: float, longitude: float) -> datetime | None:
    """Lever du soleil (UTC) du jour civil ``day`` (date UTC, proche de la date locale)."""
    return _event(day, latitude, longitude, rising=True)


def sunset(day: date, latitude: float, longitude: float) -> datetime | None:
    """Coucher du soleil (UTC) du jour ``day``."""
    return _event(day, latitude, longitude, rising=False)

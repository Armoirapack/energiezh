"""Pluie dans l'heure : prévision immédiate PIAF de Météo-France (spec 011).

API « Modèle AROME Prévision Immédiate Agrégée Fusionnée » du portail des API de
Météo-France, service WCS 2.0.1. Pour un seul point de grille, ``GetCoverage`` répond en
XML avec la valeur écrite en clair : aucun GRIB2 à décoder (PLU-09). L'heure doit toujours
être fixée : une requête par pas de 5 minutes (PLU-02).

La clé n'est envoyée que dans l'en-tête ``apikey`` : jamais dans l'URL, les journaux ni
les messages d'erreur (PLU-01).
"""

import base64
import binascii
import json
import math
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from fluzh.adapters.http import HttpStatusError, TextGetter, text_getter
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.weather import NOWCAST_STEP, RainNowcast, RainStep
from fluzh.ports.weather import WeatherUnavailableError

BASE_URL = (
    "https://api.meteofrance.fr/pro/piaf/1.0/wcs/MF-NWP-HIGHRES-PIAF-001-FRANCE-WCS/GetCoverage"
)
COVERAGE = "TOTAL_PRECIPITATION_RATE__GROUND_OR_WATER_SURFACE___{run}Z_PT5M"
PUBLISH_DELAY = timedelta(minutes=10)  # une prévision paraît ~10 min après son heure
RUN_TRIES = 3  # prévisions de -10, -15 puis -20 minutes
STEPS = 17  # +5 à +85 minutes : l'heure qui vient, même avec une prévision de 20 minutes

_VALUE = re.compile(r"<gml:tupleList>\s*([^<]*?)\s*</gml:tupleList>")


def _floor_step(t: datetime) -> datetime:
    t = t.astimezone(UTC).replace(second=0, microsecond=0)
    return t - timedelta(minutes=t.minute % 5)


def coverage_url(run: datetime, at: datetime, latitude: float, longitude: float) -> str:
    """Pluie tombée au point (``latitude``, ``longitude``) dans les 5 minutes avant ``at``,
    d'après la prévision de ``run`` (heures UTC)."""
    query = [
        ("service", "WCS"),
        ("version", "2.0.1"),
        ("coverageid", COVERAGE.format(run=f"{run:%Y-%m-%dT%H.%M.%S}")),
        ("format", "application/wmo-grib"),  # pour un point, la réponse est du XML
        ("subset", f"lat({latitude:.2f})"),
        ("subset", f"long({longitude:.2f})"),
        ("subset", f"time({at:%Y-%m-%dT%H:%M:%S}Z)"),
    ]
    return f"{BASE_URL}?{urlencode(query, safe='(),:')}"


def parse_point(text: str) -> float:
    """Réponse ``GetCoverage`` pour un point → millimètres en 5 minutes (PLU-03)."""
    m = _VALUE.search(text)
    if m is None:
        raise WeatherUnavailableError("réponse Météo-France inattendue : pas de valeur")
    try:
        value = float(m.group(1))
    except ValueError as exc:
        raise WeatherUnavailableError(f"réponse Météo-France illisible : {exc}") from exc
    if not math.isfinite(value) or value < 0:
        raise WeatherUnavailableError(f"valeur Météo-France invalide : {value}")
    return value


def key_expiry(key: str) -> datetime | None:
    """Date d'expiration inscrite dans la clé (un jeton JWT), sans la vérifier (PLU-10) ;
    ``None`` si elle est illisible."""
    parts = key.split(".")
    if len(parts) != 3:
        return None
    payload = parts[1].rstrip("=")
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return datetime.fromtimestamp(int(data["exp"]), UTC)
    except (binascii.Error, ValueError, KeyError, TypeError, OverflowError, OSError):
        return None


class _NotPublishedError(Exception):
    """Prévision pas (encore) disponible : HTTP 404."""


def _error(exc: OSError) -> WeatherUnavailableError:
    if isinstance(exc, HttpStatusError):
        if exc.status in (401, 403):
            return WeatherUnavailableError("clé Météo-France refusée ou expirée")
        if exc.status == 429:
            return WeatherUnavailableError("trop de requêtes vers Météo-France")
        return WeatherUnavailableError(f"Météo-France : erreur {exc}")
    return WeatherUnavailableError(f"Météo-France injoignable : {exc}")


class PiafNowcast:
    """Implémente ``RainNowcastProvider``."""

    def __init__(self, key: str, *, get: TextGetter | None = None, clock: Clock = utcnow) -> None:
        key = key.strip()
        if not key or any(c.isspace() or not c.isprintable() for c in key):
            raise ValueError("clé Météo-France vide ou mal formée")
        self.expires = key_expiry(key)
        self._get = get or text_getter({"apikey": key})
        self._clock = clock

    async def _value(self, run: datetime, at: datetime, lat: float, lon: float) -> float:
        try:
            text = await self._get(coverage_url(run, at, lat, lon))
        except HttpStatusError as exc:
            if exc.status == 404:
                raise _NotPublishedError from exc
            raise _error(exc) from exc
        except OSError as exc:
            raise _error(exc) from exc
        except UnicodeDecodeError as exc:
            raise WeatherUnavailableError("réponse Météo-France illisible") from exc
        return parse_point(text)

    async def fetch(self, latitude: float, longitude: float) -> RainNowcast:
        lat, lon = round(latitude, 2), round(longitude, 2)  # PLU-08
        now = self._clock()
        newest = _floor_step(now - PUBLISH_DELAY)
        for i in range(RUN_TRIES):
            run = newest - i * NOWCAST_STEP
            try:
                first = await self._value(run, run + NOWCAST_STEP, lat, lon)
            except _NotPublishedError:
                continue
            break
        else:
            raise WeatherUnavailableError(
                f"pas de prévision Météo-France publiée depuis {run:%H:%M} UTC"
            )
        values = [first]
        for k in range(2, STEPS + 1):
            try:
                values.append(await self._value(run, run + k * NOWCAST_STEP, lat, lon))
            except _NotPublishedError as exc:
                raise WeatherUnavailableError(
                    f"prévision Météo-France de {run:%H:%M} UTC incomplète"
                ) from exc
        steps = tuple(
            RainStep(run + k * NOWCAST_STEP, round(v * 12, 2)) for k, v in enumerate(values)
        )
        return RainNowcast(run, now, steps)

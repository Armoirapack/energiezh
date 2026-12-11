"""Pluie dans l'heure (spec 011) : prévision immédiate PIAF de Météo-France, relue toutes
les 5 minutes, avec repli sur la prévision Open-Meteo au quart d'heure (PLU-04)."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fluzh.core.rules import hm
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.weather import (
    DRY_MM_H,
    NOWCAST_STEP,
    SLOT,
    Forecast,
    RainNowcast,
    RainStep,
    rain_level,
)
from fluzh.ports.advisor import AdvisorStore
from fluzh.ports.weather import RainNowcastProvider

log = logging.getLogger(__name__)

FRESH = timedelta(minutes=20)  # PLU-04 : une prévision vaut 20 minutes après son heure
INTERVAL = timedelta(minutes=5)  # PLU-02
BACKOFF_MAX = timedelta(minutes=30)
HISTORY = timedelta(hours=3)  # pas passés gardés en mémoire (réouverture après la pluie)
HORIZON = timedelta(hours=1)
RENEW_NOTICE = timedelta(days=30)  # PLU-10
CACHE_KEY = "pluie"
SOURCE_PIAF = "Météo-France"
SOURCE_OPEN_METEO = "Open-Meteo"


def nowcast_to_json(n: RainNowcast) -> str:
    return json.dumps(
        {
            "run": n.run.timestamp(),
            "fetched": n.fetched.timestamp(),
            "steps": [[s.start.timestamp(), s.mm_h] for s in n.steps],
        }
    )


def nowcast_from_json(raw: str) -> RainNowcast:
    d = json.loads(raw)
    return RainNowcast(
        datetime.fromtimestamp(d["run"], UTC),
        datetime.fromtimestamp(d["fetched"], UTC),
        tuple(RainStep(datetime.fromtimestamp(t, UTC), float(v)) for t, v in d["steps"]),
    )


class RainNowcastService:
    """Garde la dernière prévision PIAF (en mémoire et dans la base, PLU-07) et les pas
    déjà passés des prévisions précédentes, pour savoir quand la pluie a cessé."""

    name = "pluie"

    def __init__(
        self,
        provider: RainNowcastProvider,
        store: AdvisorStore,
        latitude: float,
        longitude: float,
        *,
        clock: Clock = utcnow,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        expires: datetime | None = None,
    ) -> None:
        self._provider = provider
        self.expires = expires  # fin de validité de la clé Météo-France (PLU-10)
        self._store = store
        # PLU-08 : coordonnées arrondies à 0,01°, la résolution de la grille PIAF
        self._lat = round(latitude, 2)
        self._lon = round(longitude, 2)
        self._clock = clock
        self._sleep = sleep
        self.latest: RainNowcast | None = None
        self._steps: dict[datetime, float] = {}
        self.error: str | None = None
        cached = store.cache_get(CACHE_KEY)
        if cached is not None:
            try:
                self._merge(nowcast_from_json(cached[1]))
            except (ValueError, KeyError, TypeError) as exc:
                log.warning("Pluie dans l'heure en cache illisible (%s)", exc)

    def _merge(self, n: RainNowcast) -> None:
        self.latest = n
        for s in n.steps:
            self._steps[s.start] = s.mm_h  # la prévision la plus récente l'emporte
        oldest = n.run - HISTORY
        for t in [t for t in self._steps if t < oldest]:
            del self._steps[t]

    def renew_by(self, now: datetime) -> datetime | None:
        """Date limite de renouvellement de la clé, à partir de 30 jours avant (PLU-10)."""
        if self.expires is not None and self.expires - now <= RENEW_NOTICE:
            return self.expires
        return None

    def current(self, now: datetime) -> RainNowcast | None:
        """Prévision à jour (moins de 20 minutes), complétée des pas déjà passés ; sinon
        ``None`` : les règles reprennent Open-Meteo (PLU-04)."""
        n = self.latest
        if n is None or now - n.run > FRESH:
            return None
        steps = tuple(RainStep(t, v) for t, v in sorted(self._steps.items()))
        return RainNowcast(n.run, n.fetched, steps)

    async def refresh(self) -> bool:
        try:
            n = await self._provider.fetch(self._lat, self._lon)
        except Exception as exc:
            if self.error is None:
                log.warning("Pluie dans l'heure : lecture impossible (%s)", exc)
            self.error = str(exc)
            return False
        if self.error is not None:
            log.info("Pluie dans l'heure : Météo-France répond de nouveau")
        self.error = None
        self._merge(n)
        self._store.cache_put(CACHE_KEY, n.fetched, nowcast_to_json(n))
        return True

    async def run(self) -> None:
        """Toutes les 5 minutes ; après une erreur, attente doublée jusqu'à 30 minutes
        (PLU-02)."""
        delay = INTERVAL
        while True:
            ok = await self.refresh()
            delay = INTERVAL if ok else min(delay * 2, BACKOFF_MAX)
            await self._sleep(delay.total_seconds())


# ---- ce qu'affiche la page (PLU-06) ------------------------------------------------


@dataclass(frozen=True, slots=True)
class RainHour:
    """La pluie de l'heure qui vient, par pas de 5 minutes (le pas en cours et les 11
    suivants), et sa source."""

    source: str | None  # SOURCE_PIAF, SOURCE_OPEN_METEO, ou None si rien n'est connu
    run: datetime | None  # heure de la prévision utilisée
    steps: list[RainStep]  # +5 à +60 minutes
    summary: str


def _from_open_meteo(forecast: Forecast, start: datetime, end: datetime) -> list[RainStep]:
    steps = []
    for slot in forecast.between(start, end):
        for k in range(SLOT // NOWCAST_STEP):
            t = slot.start + k * NOWCAST_STEP
            if start <= t < end:
                steps.append(RainStep(t, slot.rain_mm_h))
    return steps


def rain_hour(
    now: datetime,
    nowcast: RainNowcast | None,
    forecast: Forecast | None,
    tz: ZoneInfo,
    moderate: float = 2.5,
) -> RainHour:
    """Pluie de l'heure qui vient : PIAF si elle est à jour, sinon Open-Meteo."""
    first = now - (now - datetime.min.replace(tzinfo=UTC)) % NOWCAST_STEP
    end = first + HORIZON
    if nowcast is not None:
        source, run = SOURCE_PIAF, nowcast.run
        steps = nowcast.between(first, end)
    elif forecast is not None:
        source, run = SOURCE_OPEN_METEO, forecast.fetched
        steps = _from_open_meteo(forecast, first, end)
    else:
        return RainHour(None, None, [], "Pluie dans l'heure inconnue")
    rainy = [s for s in steps if s.mm_h >= DRY_MM_H]
    if not rainy:
        summary = "Pas de pluie dans l'heure"
    else:
        head = rainy[0]
        when = "en ce moment" if head.start <= now else f"à {hm(head.start, tz)}"
        summary = f"{rain_level(head.mm_h, moderate).capitalize()} {when}"
        peak = max(rainy, key=lambda s: s.mm_h)
        if rain_level(peak.mm_h, moderate) != rain_level(head.mm_h, moderate):
            summary += f", {rain_level(peak.mm_h, moderate)} à {hm(peak.start, tz)}"
    return RainHour(source, run, steps, summary)

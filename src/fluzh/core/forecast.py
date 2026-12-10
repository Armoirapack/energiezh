"""Service de prévision de la production (spec 010, PRD-02 à PRD-08)."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from fluzh.core.history import HistoryService
from fluzh.core.rules import Place
from fluzh.core.settings import SettingsService
from fluzh.core.solar import (
    CORRECTION_DAYS,
    DayForecast,
    HourPair,
    PanelSettings,
    by_day,
    forecast_hours,
    learn_correction,
    suspect_hours,
)
from fluzh.core.stats import Period
from fluzh.core.tariffs import Tariffs
from fluzh.domain import metrics as m
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.weather import HourForecast, Irradiance, IrradianceHour
from fluzh.ports.forecast import ForecastStore
from fluzh.ports.weather import IrradianceProvider

log = logging.getLogger(__name__)

REFRESH = timedelta(hours=1)
SNAPSHOT_AT = time(20)  # PRD-05 : prévision du lendemain gardée chaque soir à 20 h
SNAPSHOTS_KEEP = timedelta(days=730)
CACHE_KEY = "rayonnement"
TICK_S = 60.0


def _irradiance_to_json(i: Irradiance) -> str:
    return json.dumps(
        {
            "fetched": i.fetched.timestamp(),
            "hours": [[h.start.timestamp(), h.tilted_w_m2, h.temperature] for h in i.hours],
        }
    )


def _irradiance_from_json(raw: str) -> Irradiance:
    d = json.loads(raw)
    return Irradiance(
        datetime.fromtimestamp(d["fetched"], UTC),
        tuple(IrradianceHour(datetime.fromtimestamp(t, UTC), g, temp) for t, g, temp in d["hours"]),
    )


@dataclass(frozen=True, slots=True)
class PanelCurve:
    """Production d'un panneau (tension fois courant de son entrée du Deye), PRD-11."""

    panel: int
    points: list[tuple[datetime, float]]


def panel_curves(
    history: HistoryService,
    day: date,
    *,
    source: str = "deye",
    inputs: int = 4,
    step_s: int = 600,
) -> list[PanelCurve]:
    """Courbe de chaque panneau sur la journée ; les entrées sans mesure sont omises."""
    start = datetime.combine(day, time(0), history.tz)
    end = datetime.combine(day + timedelta(days=1), time(0), history.tz)
    curves = []
    for n in range(1, inputs + 1):
        volts = {p.ts: p.avg for p in history.curve(source, m.pv_voltage(n), start, end, step_s)}
        amps = {p.ts: p.avg for p in history.curve(source, m.pv_current(n), start, end, step_s)}
        points = [(ts, round(volts[ts] * amps[ts], 1)) for ts in sorted(volts.keys() & amps.keys())]
        if points:
            curves.append(PanelCurve(n, points))
    return curves


@dataclass(frozen=True, slots=True)
class Comparison:
    """Prévision de la veille et réalité, pour un jour passé (PRD-06)."""

    day: date
    forecast_kwh: float | None
    actual_kwh: float | None
    error_pct: float | None
    hours: list[HourPair]
    notes: list[str]


class ProductionForecastService:
    """Relit le rayonnement chaque heure, garde la prévision du lendemain chaque soir,
    apprend la correction chaque jour."""

    name = "previsions"

    def __init__(
        self,
        provider: IrradianceProvider,
        store: ForecastStore,
        settings: SettingsService,
        place: Place,
        history: HistoryService | None,
        *,
        production_source: str = "deye",
        clock: Clock = utcnow,
    ) -> None:
        self._provider = provider
        self._store = store
        self._settings = settings
        self.place = place
        self._history = history
        self._production = production_source
        self._clock = clock
        self.irradiance: Irradiance | None = None
        self._fetched_for: tuple[int, int] | None = None
        self._correction: dict[int, float] = {}
        self._correction_day: date | None = None
        cached = store.cache_get(CACHE_KEY)
        if cached is not None:
            try:
                self.irradiance = _irradiance_from_json(cached[1])
            except (ValueError, KeyError, TypeError) as exc:
                log.warning("Rayonnement en cache illisible (%s)", exc)

    # -- réglages -------------------------------------------------------------------

    def panels(self) -> PanelSettings:
        return PanelSettings.from_values(self._settings.values())

    def tariffs(self) -> Tariffs:
        return Tariffs.from_value(self._settings.get("tarifs.liste"))

    # -- données réelles ---------------------------------------------------------------

    def _actual_hours(self, start: datetime, end: datetime) -> dict[datetime, float]:
        if self._history is None:
            return {}
        points = self._history.curve(self._production, m.POWER_AC, start, end, 3600)
        return {p.ts: p.avg for p in points}

    def _pairs(self, first: date, last: date) -> list[HourPair]:
        snaps = self._store.snapshot_days(first, last)
        if not snaps:
            return []
        tz = self.place.tz
        start = datetime.combine(first, time(0), tz)
        end = datetime.combine(last + timedelta(days=1), time(0), tz)
        actual = self._actual_hours(start, end)
        pairs = []
        for hours in snaps.values():
            for h in hours:
                real = actual.get(h.start)
                if real is None and h.watts == 0:
                    real = 0.0  # nuit : l'onduleur dort, rien n'était prévu
                pairs.append(HourPair(h.start, h.watts, real))
        return pairs

    def correction(self) -> dict[int, float]:
        today = self._clock().astimezone(self.place.tz).date()
        if self._correction_day != today:
            first = today - timedelta(days=CORRECTION_DAYS)
            pairs = self._pairs(first, today - timedelta(days=1))
            self._correction = learn_correction(pairs, self.place.tz, today)
            self._correction_day = today
        return self._correction

    # -- prévisions -------------------------------------------------------------------

    def value(self, day: DayForecast) -> float | None:
        """Valeur en euros de la production prévue, au tarif du jour (``None`` sans tarif)."""
        tariff = self.tariffs().on(day.day)
        return None if tariff is None else round(day.kwh * tariff.price, 2)

    def hours(self) -> list[HourForecast]:
        if self.irradiance is None:
            return []
        return forecast_hours(self.irradiance, self.panels(), self.correction(), self.place.tz)

    def days(self) -> list[DayForecast]:
        today = self._clock().astimezone(self.place.tz).date()
        return [d for d in by_day(self.hours(), self.place.tz) if d.day >= today]

    def comparison(self, day: date) -> Comparison:
        tz = self.place.tz
        pairs = sorted(self._pairs(day, day), key=lambda p: p.start)
        notes = []
        suspect = suspect_hours(pairs, tz)
        if suspect:
            first = min(suspect).astimezone(tz)
            notes.append(
                f"Production nulle malgré le soleil prévu à partir de {first.hour} h : "
                "panneaux couverts (neige, feuilles) ou onduleur arrêté ?"
            )
        forecast_kwh = round(sum(p.forecast_w for p in pairs) / 1000, 2) if pairs else None
        actual_kwh = None
        if self._history is not None:
            balance = self._history.balances(Period.DAY, day, day)
            actual_kwh = balance[0].production_kwh if balance else None
        if not pairs:
            notes.append("Pas de prévision gardée pour ce jour (gardée chaque soir à 20 h).")
        error = None
        if forecast_kwh and actual_kwh is not None:
            error = round((actual_kwh - forecast_kwh) / forecast_kwh * 100, 1)
        return Comparison(day, forecast_kwh, actual_kwh, error, pairs, notes)

    def mean_error(self, days: int = 30) -> float | None:
        """Écart moyen absolu (%) des jours passés ayant une prévision gardée (PRD-06)."""
        today = self._clock().astimezone(self.place.tz).date()
        errors = []
        for k in range(1, days + 1):
            c = self.comparison(today - timedelta(days=k))
            if c.error_pct is not None:
                errors.append(abs(c.error_pct))
        return round(sum(errors) / len(errors), 1) if errors else None

    # -- tâches de fond -----------------------------------------------------------------

    async def refresh(self) -> None:
        p = self.panels()
        try:
            irr = await self._provider.fetch(
                self.place.latitude, self.place.longitude, p.tilt, p.azimuth
            )
        except Exception as exc:
            log.warning("Prévision de production : rayonnement illisible (%s)", exc)
            return
        self.irradiance = irr
        self._fetched_for = (p.tilt, p.azimuth)
        self._store.cache_put(CACHE_KEY, irr.fetched, _irradiance_to_json(irr))

    def snapshot_if_due(self) -> None:
        now = self._clock()
        local = now.astimezone(self.place.tz)
        if local.time() < SNAPSHOT_AT:
            return
        tomorrow = local.date() + timedelta(days=1)
        if self._store.snapshot(tomorrow):
            return
        hours = [h for h in self.hours() if h.start.astimezone(self.place.tz).date() == tomorrow]
        if not hours:
            return
        self._store.save_snapshot(tomorrow, hours, now, keep_since=(local - SNAPSHOTS_KEEP).date())
        log.info(
            "Prévision de production du %s gardée : %.1f kWh",
            tomorrow,
            sum(h.watts for h in hours) / 1000,
        )

    def due(self) -> bool:
        if self.irradiance is None:
            return True
        p = self.panels()
        changed = self._fetched_for is not None and self._fetched_for != (p.tilt, p.azimuth)
        return changed or self._clock() - self.irradiance.fetched >= REFRESH

    async def run(self, sleep: Callable[[float], Any] = asyncio.sleep) -> None:
        while True:
            try:
                if self.due():
                    await self.refresh()
                self.snapshot_if_due()
            except Exception:
                log.exception("Prévision de production : erreur")
            await sleep(TICK_S)

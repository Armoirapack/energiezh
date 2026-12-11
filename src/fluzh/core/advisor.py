"""Mode conseil des volets (spec 009) : météo, calendrier, et journal des décisions.

Trois services de fond :
- ``WeatherService`` relit les prévisions toutes les 15 minutes (CSL-04) ;
- ``SchoolCalendarService`` relit les vacances une fois par semaine (CSL-03) ;
- ``CoverAdvisor`` évalue les règles chaque minute et note les décisions (CSL-11).
En 0.10.0, rien ne commande un volet (CSL-12) : ``CoverAdvisor`` n'a pas de pilote.
"""

import asyncio
import json
import logging
import re
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fluzh.core.calendar import SchoolCalendar
from fluzh.core.covers import CoverService, UnknownCoverError
from fluzh.core.nowcast import RainNowcastService
from fluzh.core.rules import (
    Action,
    CoverInput,
    CoverMemory,
    Decision,
    Place,
    Planned,
    RuleSettings,
    Schedule,
    active_protection,
    assess_climate,
    count_move,
    decide,
    hm,
    manual_move,
    next_planned,
    schedule,
    settle,
    track_protection,
)
from fluzh.core.settings import SettingsService
from fluzh.domain import metrics as m
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.cover import CoverChanged
from fluzh.domain.events import Event
from fluzh.domain.measurement import Measurement
from fluzh.domain.notification import Notification, Priority
from fluzh.domain.school import Holiday
from fluzh.domain.weather import (
    DailyWeather,
    Forecast,
    SensorKind,
    SensorReadings,
    WeatherSlot,
)
from fluzh.ports.advisor import AdvisorStore, DecisionRecord
from fluzh.ports.cover import CoverUnavailableError
from fluzh.ports.notifier import Notifier
from fluzh.ports.weather import SchoolCalendarProvider, Sensors, WeatherProvider

log = logging.getLogger(__name__)

WEATHER_INTERVAL = timedelta(minutes=15)
CALENDAR_INTERVAL = timedelta(days=7)
CALENDAR_RETRY = timedelta(hours=6)
DECISIONS_KEEP = timedelta(days=365)  # CSL-11
ALL_COVERS = "*"
WEATHER_KEY = "meteo"
CALENDAR_KEY = "calendrier"


# ---- sérialisation du cache ------------------------------------------------------


def forecast_to_json(f: Forecast) -> str:
    return json.dumps(
        {
            "fetched": f.fetched.timestamp(),
            "snow_depth_m": f.snow_depth_m,
            "slots": [
                [
                    s.start.timestamp(),
                    s.rain_mm_h,
                    s.precipitation_mm,
                    s.snowfall_cm,
                    s.code,
                    s.temperature,
                ]
                for s in f.slots
            ],
            "daily": [[d.day.isoformat(), d.tmax, d.sunshine_h] for d in f.daily],
        }
    )


def forecast_from_json(raw: str) -> Forecast:
    d = json.loads(raw)
    return Forecast(
        datetime.fromtimestamp(d["fetched"], UTC),
        tuple(
            WeatherSlot(datetime.fromtimestamp(t, UTC), r, p, sn, int(c), temp)
            for t, r, p, sn, c, temp in d["slots"]
        ),
        tuple(DailyWeather(date.fromisoformat(day), tx, sh) for day, tx, sh in d["daily"]),
        d.get("snow_depth_m", 0.0),
    )


def holidays_to_json(holidays: list[Holiday]) -> str:
    return json.dumps([[h.start.isoformat(), h.end.isoformat(), h.label] for h in holidays])


def holidays_from_json(raw: str) -> list[Holiday]:
    return [
        Holiday(date.fromisoformat(a), date.fromisoformat(b), label)
        for a, b, label in json.loads(raw)
    ]


# ---- météo ---------------------------------------------------------------------


class WeatherService:
    """Garde les dernières prévisions, en mémoire et dans la base (CSL-04)."""

    name = "meteo"

    def __init__(
        self,
        provider: WeatherProvider,
        store: AdvisorStore,
        latitude: float,
        longitude: float,
        *,
        clock: Clock = utcnow,
        interval: timedelta = WEATHER_INTERVAL,
    ) -> None:
        self._provider = provider
        self._store = store
        # CSL-14 : coordonnées arrondies à 0,01° avant tout envoi
        self._lat = round(latitude, 2)
        self._lon = round(longitude, 2)
        self._clock = clock
        self._interval = interval
        self.started = clock()
        self.forecast: Forecast | None = None
        cached = store.cache_get(WEATHER_KEY)
        if cached is not None:
            try:
                self.forecast = forecast_from_json(cached[1])
            except (ValueError, KeyError, TypeError) as exc:
                log.warning("Météo en cache illisible (%s)", exc)

    def age(self, now: datetime) -> timedelta:
        """Âge des prévisions ; depuis le démarrage si aucune n'a encore été lue."""
        return now - (self.forecast.fetched if self.forecast else self.started)

    async def refresh(self) -> None:
        try:
            forecast = await self._provider.fetch(self._lat, self._lon)
        except Exception as exc:
            log.warning("Météo : lecture impossible (%s)", exc)
            return
        self.forecast = forecast
        self._store.cache_put(WEATHER_KEY, forecast.fetched, forecast_to_json(forecast))
        log.debug("Météo à jour (%d quarts d'heure)", len(forecast.slots))

    async def run(self) -> None:
        while True:
            await self.refresh()
            await asyncio.sleep(self._interval.total_seconds())


# ---- calendrier scolaire ----------------------------------------------------------


class SchoolCalendarService:
    """Vacances de la zone B, relues une fois par semaine et gardées dans la base."""

    name = "calendrier"

    def __init__(
        self,
        provider: SchoolCalendarProvider,
        store: AdvisorStore,
        *,
        clock: Clock = utcnow,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._provider = provider
        self._store = store
        self._clock = clock
        self._sleep = sleep
        self.calendar = SchoolCalendar()
        self.fetched: datetime | None = None
        cached = store.cache_get(CALENDAR_KEY)
        if cached is not None:
            try:
                self.calendar = SchoolCalendar.of(holidays_from_json(cached[1]))
                self.fetched = cached[0]
            except (ValueError, TypeError) as exc:
                log.warning("Calendrier scolaire en cache illisible (%s)", exc)

    async def refresh(self) -> bool:
        try:
            holidays = await self._provider.fetch()
        except Exception as exc:
            log.warning("Calendrier scolaire : lecture impossible (%s)", exc)
            return False
        if not holidays:
            log.warning("Calendrier scolaire : aucune période reçue, cache conservé")
            return False
        now = self._clock()
        self.calendar = SchoolCalendar.of(holidays)
        self.fetched = now
        self._store.cache_put(CALENDAR_KEY, now, holidays_to_json(holidays))
        log.info(
            "Calendrier scolaire à jour : %d périodes, connu jusqu'au %s",
            len(self.calendar.holidays),
            self.calendar.known_until,
        )
        return True

    async def run(self) -> None:
        while True:
            due = self.fetched is None or self._clock() - self.fetched >= CALENDAR_INTERVAL
            wait = CALENDAR_INTERVAL
            if due and not await self.refresh():
                wait = CALENDAR_RETRY
            elif self.fetched is not None:
                wait = max(timedelta(minutes=1), self.fetched + CALENDAR_INTERVAL - self._clock())
            await self._sleep(wait.total_seconds())


# ---- ensoleillement mesuré par les panneaux -----------------------------------------

PV_WINDOW = timedelta(minutes=15)
PV_MAX_AGE = timedelta(minutes=5)  # au-delà, l'onduleur est muet (nuit, panne)
PANEL_METRIC = re.compile(r"^pv(\d+)_(voltage|current)$")


class PanelSunshine:
    """Production moyenne des panneaux sur 15 minutes (C4) ; lisse les nuages de passage."""

    def __init__(self) -> None:
        self._samples: deque[tuple[datetime, float]] = deque()

    def add(self, ts: datetime, watts: float) -> None:
        if self._samples and self._samples[-1][0] == ts:
            self._samples.pop()  # même relevé de l'onduleur : la dernière valeur l'emporte
        self._samples.append((ts, watts))
        while self._samples and ts - self._samples[0][0] > PV_WINDOW:
            self._samples.popleft()

    def average(self, now: datetime) -> float | None:
        recent = [w for ts, w in self._samples if now - ts <= PV_WINDOW]
        if not recent or now - self._samples[-1][0] > PV_MAX_AGE:
            return None
        return sum(recent) / len(recent)


# ---- conseil ---------------------------------------------------------------------


# ---- mode actif (spec 012) -------------------------------------------------------

OWN_MOVE_WINDOW = timedelta(minutes=5)  # ACT-04
MAX_RETRIES = 3  # ACT-05 : nouvelles tentatives après un refus du hub
ALERT_EVERY = timedelta(hours=1)  # ACT-05 : une alerte par volet et par heure au plus
FLUZH = "Fluzh"


@dataclass(slots=True)
class _Todo:
    """Commande à envoyer pour un volet automatique."""

    decision: Decision
    failures: int = 0


@dataclass(frozen=True, slots=True)
class Done:
    """Dernière action faite par Fluzh sur un volet (ACT-08)."""

    at: datetime
    decision: Decision


@dataclass(frozen=True, slots=True)
class Advice:
    """Ce que montre la page pour un volet (CSL-13)."""

    decision: Decision | None
    since: datetime | None  # depuis quand cette décision tient
    planned: Planned | None
    done: Done | None = None  # dernière action faite par Fluzh (mode actif)


class CoverAdvisor:
    """Évalue les règles chaque minute ; note chaque décision qui change (CSL-11)."""

    name = "conseil"

    def __init__(
        self,
        covers: CoverService,
        settings: SettingsService,
        weather: WeatherService,
        calendar: SchoolCalendarService,
        store: AdvisorStore,
        place: Place,
        *,
        sensors: Sensors | None = None,
        clock: Clock = utcnow,
        interval_s: float = 60.0,
        startup_wait_s: float = 30.0,
        production_source: str | None = None,
        notifier: Notifier | None = None,
        rain: RainNowcastService | None = None,
    ) -> None:
        self._covers = covers
        self.rain = rain  # pluie dans l'heure (spec 011), None sans clé Météo-France
        self._settings = settings
        self.weather = weather
        self.calendar = calendar
        self._store = store
        self.place = place
        self._sensors = sensors
        self._clock = clock
        self._interval = interval_s
        self._startup_wait_s = startup_wait_s
        self._production = production_source  # onduleur (source des mesures), ou None
        self.panels = PanelSunshine()
        # PRD-10 : tension et courant de chaque entrée du Deye (un panneau par entrée)
        self._dc: dict[int, tuple[datetime, float, float]] = {}
        self._per_panel_at: datetime | None = None
        self._memory: dict[str, CoverMemory] = {}
        self._last: dict[str, Decision] = {}
        self._since: dict[str, datetime] = {}
        self._planned: dict[str, Planned | None] = {}
        self._seen: dict[str, tuple[int | None, int | None]] = {}  # position, cible
        self._last_sensor_rain: datetime | None = None
        self.note = ""
        # Mode actif (spec 012)
        self._notifier = notifier
        self._todo: dict[str, _Todo] = {}
        self._expected: dict[str, tuple[int, datetime]] = {}  # cible commandée, quand
        self._eligible: set[str] = set()
        self._alerted: dict[str, datetime] = {}
        self._done: dict[str, Done] = {}
        # ACT-07 : au premier passage après un démarrage, Fluzh a oublié les mouvements
        # faits à la main ; il observe sans commander.
        self._baseline = False

    # -- mouvements à la main (T1) --------------------------------------------------

    def on_event(self, event: Event) -> None:
        if isinstance(event, Measurement):
            if event.source == self._production:
                self._on_production(event)
            return
        if not isinstance(event, CoverChanged):
            return
        c = event.cover
        prev = self._seen.get(c.id)
        self._seen[c.id] = (c.position, c.target)
        if prev is None or not c.available or c.target is None or prev[1] is None:
            return
        if c.target == prev[1]:
            return
        expected = self._expected.pop(c.id, None)
        if expected is not None:
            target, at = expected
            if c.target == target and event.ts - at <= OWN_MOVE_WINDOW:
                return  # ACT-04 : c'est la commande de Fluzh, pas une main
        s = RuleSettings.from_values(self._settings.values())
        mem = self._memory.get(c.id, CoverMemory())
        self._memory[c.id] = manual_move(mem, event.ts, prev[0], c.target, s)
        action = "ouvrir" if c.target == 100 else "fermer" if c.target == 0 else "position"
        self._record(
            DecisionRecord(
                event.ts, c.id, c.name, "main", action, c.target, "volet bougé à la main", True
            )
        )

    def _on_production(self, event: Measurement) -> None:
        """PRD-10 : le panneau le plus productif, multiplié par le nombre de panneaux ;
        sans mesure par panneau, la production totale (CSL-16)."""
        metric = event.metric
        if metric == m.POWER_AC:
            fresh = self._per_panel_at is not None and event.ts - self._per_panel_at < PV_MAX_AGE
            if not fresh:
                self.panels.add(event.ts, event.value)
            return
        match = PANEL_METRIC.match(metric)
        if match is None:
            return
        n, kind = int(match[1]), match[2]
        _, volts, amps = self._dc.get(n, (event.ts, 0.0, 0.0))
        if kind == "voltage":
            volts = event.value
        else:
            amps = event.value
        self._dc[n] = (event.ts, volts, amps)
        recent = [v * a for ts, v, a in self._dc.values() if event.ts - ts < PV_MAX_AGE]
        if recent:
            self._per_panel_at = event.ts
            self.panels.add(event.ts, max(recent) * len(self._dc))

    # -- évaluation --------------------------------------------------------------------

    def _record(self, record: DecisionRecord) -> None:
        try:
            self._store.add(record, keep_since=record.ts - DECISIONS_KEEP)
        except Exception:
            log.exception("Journal des volets : écriture impossible")

    def _note(self, now: datetime, note: str, rule: str) -> None:
        if note == self.note:
            return
        self.note = note
        if note:
            log.info("Conseil des volets : %s", note)
            self._record(
                DecisionRecord(now, ALL_COVERS, "Tous les volets", rule, "info", None, note, False)
            )

    def tick(self) -> None:
        now = self._clock()
        tz = self.place.tz
        s = RuleSettings.from_values(self._settings.values())
        readings = self._sensors.readings() if self._sensors else SensorReadings()
        rain = readings.fresh(SensorKind.RAIN, now, timedelta(minutes=15))
        if rain is not None and rain >= s.rain_mm_h:
            self._last_sensor_rain = now
        nowcast = self.rain.current(now) if self.rain is not None else None
        climate = assess_climate(
            now,
            self.place,
            self.weather.forecast,
            s,
            readings,
            self._last_sensor_rain,
            self.panels.average(now),
            nowcast,
        )
        cal = self.calendar.calendar
        today = now.astimezone(tz).date()
        days = (today - timedelta(days=1), today, today + timedelta(days=1))
        schedules: dict[str, tuple[Schedule, Schedule, Schedule]] = {}

        def plan(profile: str) -> tuple[Schedule, Schedule, Schedule]:
            if profile not in schedules:
                y, t, n = (schedule(d, self.place, s, profile, cal) for d in days)
                schedules[profile] = (y, t, n)
            return schedules[profile]

        notes = []
        if not climate.known:
            notes.append(f"{climate.note} : aucune règle climat")
        elif self.rain is not None and nowcast is None:
            latest = self.rain.latest
            since = f"depuis {hm(latest.run, tz)}" if latest else "pas encore reçue"
            notes.append(f"pluie dans l'heure Météo-France {since} : pluie d'après Open-Meteo")
        if "vacances" in s.no_school and not cal.knows(today):
            notes.append("calendrier scolaire inconnu : jour compté sans école (T4)")
        self._note(now, " ; ".join(notes), "info")
        active = self._settings.get("volets.mode") == "actif"

        for cover in self._covers.covers():
            self._seen.setdefault(cover.id, (cover.position, cover.target))
            cs = self._settings.cover(cover.id, cover.name)
            yesterday, sched, tomorrow = plan(cs.profile)
            mem = self._memory.get(cover.id, CoverMemory())
            prot = active_protection(climate, cs.climate)
            mem = track_protection(mem, now, prot[0] if prot else None, cover.position)
            decision = decide(
                now,
                tz,
                CoverInput(cover.position, cs.programme, cs.climate, mem),
                climate,
                s,
                yesterday,
                sched,
                tomorrow,
            )
            mem = settle(mem, decision)
            previous = self._last.get(cover.id)
            eligible = active and cs.auto
            newly = eligible and cover.id not in self._eligible
            if eligible:
                self._eligible.add(cover.id)
            else:
                self._eligible.discard(cover.id)
                self._todo.pop(cover.id, None)  # ACT-06
            changed = not decision.same(previous)
            if eligible and decision.moves and (changed or newly) and self._baseline:
                self._todo[cover.id] = _Todo(decision)  # ACT-02, allumage (ACT-09 f)
            elif eligible and changed:
                self._todo.pop(cover.id, None)
            if changed:
                self._since[cover.id] = now
                if decision.moves:
                    mem = count_move(mem, today)
                if decision.action is not Action.NONE and not (eligible and decision.moves):
                    log.info(
                        "Conseil, volet « %s » : %s (%s : %s)",
                        cover.name,
                        decision.action.value,
                        decision.rule,
                        decision.reason,
                    )
                    self._record(
                        DecisionRecord(
                            now,
                            cover.id,
                            cover.name,
                            decision.rule,
                            decision.action.value,
                            decision.position,
                            decision.reason,
                            False,  # CSL-12 : mode conseil, rien n'est appliqué
                        )
                    )
            self._last[cover.id] = decision
            self._memory[cover.id] = mem
            self._planned[cover.id] = next_planned(now, sched, tomorrow) if cs.programme else None

        self._baseline = True

    def advice(self, cover_id: str) -> Advice:
        return Advice(
            self._last.get(cover_id),
            self._since.get(cover_id),
            self._planned.get(cover_id),
            self._done.get(cover_id),
        )

    def active(self, cover_id: str) -> bool:
        """Le volet bouge seul en ce moment (mode actif et volet automatique)."""
        return cover_id in self._eligible

    # -- mode actif : envoi des commandes (spec 012) -------------------------------------

    async def apply(self) -> None:
        """Envoie au hub les décisions des volets automatiques (ACT-02, ACT-05)."""
        for cover_id, todo in list(self._todo.items()):
            try:
                state = self._covers.get(cover_id)
            except UnknownCoverError:
                del self._todo[cover_id]
                continue
            d = todo.decision
            if not state.available or d.position is None:
                continue  # la décision attend que le volet réponde (ACT-07)
            now = self._clock()
            self._expected[cover_id] = (d.position, now)
            try:
                await self._covers.set_position(cover_id, d.position, f"{FLUZH} ({d.rule})")
            except CoverUnavailableError as exc:
                self._expected.pop(cover_id, None)
                await self._failed(cover_id, state.name, todo, str(exc))
                continue
            del self._todo[cover_id]
            self._done[cover_id] = Done(now, d)
            log.info(
                "Fluzh, volet « %s » : %s (%s : %s)", state.name, d.action.value, d.rule, d.reason
            )
            self._record(
                DecisionRecord(
                    now, cover_id, state.name, d.rule, d.action.value, d.position, d.reason, True
                )
            )

    async def _failed(self, cover_id: str, name: str, todo: _Todo, error: str) -> None:
        """ACT-05 : journal, nouvelle tentative à la minute suivante, alerte."""
        now = self._clock()
        todo.failures += 1
        d = todo.decision

        def note(reason: str) -> None:
            self._record(
                DecisionRecord(
                    now, cover_id, name, d.rule, d.action.value, d.position, reason, False
                )
            )

        if todo.failures == 1:
            note(f"{d.reason} ; commande refusée par le hub, nouvel essai dans une minute")
        if todo.failures > MAX_RETRIES:
            del self._todo[cover_id]
            log.warning("Volet « %s » : commande abandonnée après %d refus", name, todo.failures)
            note(f"{d.reason} ; commande abandonnée : le hub l'a refusée {todo.failures} fois")
        last = self._alerted.get(cover_id)
        if self._notifier is None or (last is not None and now - last < ALERT_EVERY):
            return
        self._alerted[cover_id] = now
        verb = {"ouvrir": "s'ouvrir", "fermer": "se fermer"}.get(d.action.value, "bouger")
        alert = Notification(
            f"Volet « {name} » : pas de réponse",
            f"Il devait {verb} ({d.reason}), mais le hub n'a pas pris la commande ({error}).",
            Priority.HIGH,
            ("warning",),
        )
        try:
            await asyncio.to_thread(self._notifier.send, alert)
        except Exception:
            log.exception("Alerte du volet « %s » : envoi impossible", name)

    def journal(
        self, start: datetime, end: datetime, cover_id: str | None = None
    ) -> list[DecisionRecord]:
        return self._store.decisions(start, end, cover_id)

    def status(self) -> dict[str, Any]:
        cal = self.calendar.calendar
        forecast = self.weather.forecast
        return {
            "enabled": True,
            "message": self.note,
            "weather_updated": forecast.fetched if forecast else None,
            "calendar_until": cal.known_until,
        }

    def ready(self) -> bool:
        rain_ok = self.rain is None or self.rain.latest is not None
        return self.weather.forecast is not None and self.calendar.fetched is not None and rain_ok

    async def run(self) -> None:
        # Premier démarrage : laisser à la météo et au calendrier le temps d'arriver,
        # pour ne pas noter une fausse « météo inconnue ».
        for _ in range(int(self._startup_wait_s / 0.5)):
            if self.ready():
                break
            await asyncio.sleep(0.5)
        while True:
            try:
                self.tick()
                await self.apply()
            except Exception:
                log.exception("Conseil des volets : évaluation impossible")
            await asyncio.sleep(self._interval)

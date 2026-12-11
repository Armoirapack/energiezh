"""Moteur de règles des volets (spec 009 ; règles : étude Velux, §6).

Tout est pur : l'heure, la météo, le soleil, le calendrier, les réglages et la mémoire
du volet entrent ; une décision sort. Aucun accès réseau, aucune commande de volet.
Ordre de priorité (CSL-09) : C1, C2, C3, C4, T1, puis P1 à P3 ; T2 en dernier filtre.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from fluzh.core import sun
from fluzh.core.calendar import DayInfo, SchoolCalendar, day_info
from fluzh.domain.weather import (
    HEAVY_RAIN_CODES,
    NOWCAST_STEP,
    SLOT,
    SNOW_CODES,
    STORM_CODES,
    Forecast,
    RainNowcast,
    SensorKind,
    SensorReadings,
    WeatherSlot,
    rain_level,
)

WEATHER_MAX_AGE = timedelta(hours=3)  # CSL-04
SENSOR_MAX_AGE = timedelta(minutes=15)  # CSL-05
SUNNY_W_M2 = 120.0  # seuil d'ensoleillement de l'OMS
FROST_LOOKBACK = timedelta(hours=12)
RAIN_LOOKAHEAD = timedelta(hours=1)
_EDGE = timedelta(seconds=1)  # « dans l'heure » : borne comprise
OPEN = 100
CLOSED = 0


def hm(t: datetime, tz: ZoneInfo) -> str:
    """« 7 h 30 », en heure locale."""
    local = t.astimezone(tz)
    return f"{local.hour} h {local.minute:02d}"


# ---- réglages ------------------------------------------------------------------


def _t(value: Any) -> time:
    hours, minutes = str(value).split(":")
    return time(int(hours), int(minutes))


@dataclass(frozen=True, slots=True)
class RuleSettings:
    """Réglages utiles aux règles (spec 008), lus à chaque évaluation (REG-06)."""

    open_min: time = time(7, 30)
    open_bedroom: time = time(12)
    no_school: tuple[str, ...] = ("week-end", "feries", "vacances")
    close_offset: timedelta = timedelta(minutes=15)
    heat_c: float = 24.0
    sunshine_h: float = 4.0
    pv_sunny_w: float = 1200.0
    azimuth_start: float = 46.0
    azimuth_end: float = 226.0
    elevation_min: float = 5.0
    rain_mm_h: float = 2.5
    rain_delay: timedelta = timedelta(hours=1)
    storm_horizon: timedelta = timedelta(hours=3)
    frost_c: float = 1.0
    respect: timedelta = timedelta(hours=1)
    quota_summer: int = 6
    quota_winter: int = 4

    @classmethod
    def from_values(cls, v: Mapping[str, Any]) -> "RuleSettings":
        return cls(
            open_min=_t(v["horaires.ouverture_min"]),
            open_bedroom=_t(v["horaires.ouverture_chambre"]),
            no_school=tuple(v["horaires.jours_sans_ecole"]),
            close_offset=timedelta(minutes=v["horaires.decalage_fermeture"]),
            heat_c=float(v["climat.chaleur_seuil"]),
            sunshine_h=float(v["climat.ensoleillement_min"]),
            pv_sunny_w=float(v["climat.soleil_panneaux"]),
            azimuth_start=float(v["climat.azimut_debut"]),
            azimuth_end=float(v["climat.azimut_fin"]),
            elevation_min=float(v["climat.hauteur_min"]),
            rain_mm_h=float(v["climat.pluie_seuil"]),
            rain_delay=timedelta(minutes=v["climat.pluie_delai"]),
            storm_horizon=timedelta(hours=v["climat.orage_horizon"]),
            frost_c=float(v["climat.gel_seuil"]),
            respect=timedelta(minutes=v["climat.respect_main"]),
            quota_summer=int(v["batterie.quota_ete"]),
            quota_winter=int(v["batterie.quota_hiver"]),
        )

    def quota(self, day: date) -> int:
        return self.quota_summer if 4 <= day.month <= 9 else self.quota_winter


@dataclass(frozen=True, slots=True)
class Place:
    latitude: float
    longitude: float
    tz: ZoneInfo


# ---- climat (C1 à C4) ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Climate:
    """Conditions du moment, communes à tous les volets. Chaque champ : raison, ou None."""

    known: bool
    frost: str | None = None  # C1
    storm: str | None = None  # C2
    rain: str | None = None  # C3
    heat: str | None = None  # C4
    note: str = ""  # ex. « météo inconnue depuis 9 h 15 »


def _heavy(slot: WeatherSlot, threshold: float) -> bool:
    return slot.rain_mm_h >= threshold or slot.code in HEAVY_RAIN_CODES


RADAR = "radar Météo-France"


def _nowcast_rain(
    now: datetime, nowcast: RainNowcast, s: RuleSettings, tz: ZoneInfo
) -> tuple[str | None, datetime | None]:
    """C3 d'après la pluie dans l'heure (PLU-05) : en cours, puis prévue dans les 60
    minutes ; rend aussi la fin de la dernière pluie forte passée."""
    current = nowcast.at(now)
    past = [
        x
        for x in nowcast.between(now - s.rain_delay, now)
        if x.start + NOWCAST_STEP <= now and x.mm_h >= s.rain_mm_h
    ]
    last_end = past[-1].start + NOWCAST_STEP if past else None
    if current is not None and current.mm_h >= s.rain_mm_h:
        level = rain_level(current.mm_h, s.rain_mm_h)
        return f"{level} en cours ({current.mm_h:.1f} mm/h, {RADAR})", last_end
    for x in nowcast.between(now + _EDGE, now + RAIN_LOOKAHEAD + _EDGE):
        if x.start > now and x.mm_h >= s.rain_mm_h:
            level = rain_level(x.mm_h, s.rain_mm_h)
            return f"{level} prévue à {hm(x.start, tz)} ({RADAR})", last_end
    return None, last_end


def assess_climate(
    now: datetime,
    place: Place,
    forecast: Forecast | None,
    s: RuleSettings,
    sensors: SensorReadings | None = None,
    last_sensor_rain: datetime | None = None,
    pv_w: float | None = None,
    nowcast: RainNowcast | None = None,
) -> Climate:
    """Évalue C1 à C4. Météo absente ou trop ancienne : aucune règle climat (CSL-04).

    ``pv_w`` : production moyenne des panneaux sur 15 minutes (au sol, orientés
    comme les Velux), ``None`` sans mesure récente.
    Ensoleillement : capteur, sinon panneaux, sinon prévision.
    ``nowcast`` : pluie dans l'heure de Météo-France, à jour (spec 011) ; pour la pluie
    (C3), elle passe avant Open-Meteo, après un capteur.
    """
    tz = place.tz
    if forecast is None:
        return Climate(False, note="météo encore inconnue")
    if now - forecast.fetched > WEATHER_MAX_AGE:
        return Climate(False, note=f"météo inconnue depuis {hm(forecast.fetched, tz)}")
    readings = sensors or SensorReadings()
    slot = forecast.slot_at(now)
    sensor_temp = readings.fresh(SensorKind.TEMPERATURE, now, SENSOR_MAX_AGE)
    sensor_rain = readings.fresh(SensorKind.RAIN, now, SENSOR_MAX_AGE)
    sensor_sun = readings.fresh(SensorKind.SUNSHINE, now, SENSOR_MAX_AGE)
    temp = sensor_temp if sensor_temp is not None else (slot.temperature if slot else None)

    # C1 : neige, ou gel après des précipitations
    frost = None
    wet = any(x.precipitation_mm > 0 for x in forecast.between(now - FROST_LOOKBACK, now))
    if sensor_rain is not None and sensor_rain > 0:
        wet = True
    if forecast.snow_depth_m > 0:
        frost = "neige au sol"
    elif slot is not None and (slot.code in SNOW_CODES or slot.snowfall_cm > 0):
        frost = "neige"
    elif temp is not None and temp <= s.frost_c and wet:
        frost = f"gel ({temp:.0f} °C) après des précipitations"

    # C2 : orage ou grêle, en cours ou prévus
    storm = None
    for x in forecast.between(now, now + s.storm_horizon + _EDGE):
        if x.code in STORM_CODES:
            hail = "grêle" if x.code != 95 else "orage"
            storm = f"{hail} en cours" if x.start <= now else f"{hail} prévu à {hm(x.start, tz)}"
            break

    # C3 : pluie moyenne ou forte, en cours, prévue dans l'heure, ou finie depuis peu
    rain = None
    if sensor_rain is not None:
        if sensor_rain >= s.rain_mm_h:
            rain = f"pluie de {sensor_rain:.1f} mm/h (capteur)"
        last_heavy_end = last_sensor_rain
    elif nowcast is not None:
        rain, last_heavy_end = _nowcast_rain(now, nowcast, s, tz)
    else:
        if slot is not None and _heavy(slot, s.rain_mm_h):
            rain = f"pluie de {slot.rain_mm_h:.1f} mm/h"
        past = [x for x in forecast.between(now - s.rain_delay, now) if x.start + SLOT <= now]
        heavy_past = [x for x in past if _heavy(x, s.rain_mm_h)]
        last_heavy_end = heavy_past[-1].start + SLOT if heavy_past else None
    if rain is None and nowcast is None:
        for x in forecast.between(now + _EDGE, now + RAIN_LOOKAHEAD + _EDGE):
            if x.start > now and _heavy(x, s.rain_mm_h):
                rain = f"pluie de {x.rain_mm_h:.1f} mm/h prévue à {hm(x.start, tz)}"
                break
    if rain is None and last_heavy_end is not None and now < last_heavy_end + s.rain_delay:
        rain = (
            f"pluie finie à {hm(last_heavy_end, tz)}, "
            f"réouverture à {hm(last_heavy_end + s.rain_delay, tz)}"
        )

    # C4 : chaleur et soleil sur la façade
    heat = None
    local_day = now.astimezone(tz).date()
    daily = forecast.day(local_day)
    tmax = daily.tmax if daily else None
    hot = (tmax is not None and tmax >= s.heat_c) or (
        sensor_temp is not None and sensor_temp >= s.heat_c
    )
    if sensor_sun is not None:
        sunny, sun_text = sensor_sun >= SUNNY_W_M2, "soleil mesuré par le capteur"
    elif pv_w is not None:
        sunny = pv_w >= s.pv_sunny_w
        sun_text = f"panneaux en plein soleil ({pv_w:.0f} W)"
    else:
        sunny = daily is not None and daily.sunshine_h >= s.sunshine_h
        sun_text = f"{daily.sunshine_h:.0f} h de soleil prévues" if daily else ""
    if hot and sunny:
        pos = sun.position(now, place.latitude, place.longitude)
        on_facade = (
            s.azimuth_start <= pos.azimuth <= s.azimuth_end and pos.elevation > s.elevation_min
        )
        if on_facade:
            shown = tmax if tmax is not None else sensor_temp
            heat = f"chaleur ({shown:.0f} °C prévus), {sun_text}, soleil sur la façade"
    return Climate(True, frost, storm, rain, heat)


# ---- programme (P1 à P3) -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Schedule:
    """Horaires programmés d'un volet pour un jour local."""

    day: date
    open_at: datetime  # UTC
    open_rule: str  # P1 ou P2
    open_reason: str
    close_at: datetime
    close_reason: str
    day_info: DayInfo


def schedule(
    day: date, place: Place, s: RuleSettings, profile: str, calendar: SchoolCalendar
) -> Schedule:
    tz = place.tz
    info = day_info(day, calendar, s.no_school)
    rise = sun.sunrise(day, place.latitude, place.longitude)
    set_ = sun.sunset(day, place.latitude, place.longitude)
    if profile == "chambre" and not info.school:
        open_at = datetime.combine(day, s.open_bedroom, tz)
        rule, reason = "P2", f"chambre, {info.reason}"
    else:
        open_min = datetime.combine(day, s.open_min, tz)
        rule = "P1"
        if rise is not None and rise > open_min:
            open_at, reason = rise, f"lever du soleil à {hm(rise, tz)}"
        else:
            open_at, reason = open_min, "heure minimale d'ouverture"
        if profile == "chambre":
            reason = f"chambre, {info.reason} ; {reason}"
    if set_ is None:
        close_at, close_reason = datetime.combine(day, time(21), tz), "soirée"
    else:
        close_at = set_ + s.close_offset
        minutes = int(s.close_offset.total_seconds() // 60)
        close_reason = f"coucher du soleil à {hm(set_, tz)} {minutes:+d} min"
    return Schedule(day, open_at, rule, reason, close_at, close_reason, info)


@dataclass(frozen=True, slots=True)
class Planned:
    """Prochaine action programmée (CSL-13)."""

    at: datetime
    rule: str
    action: str  # ouvrir, fermer
    reason: str


def next_planned(now: datetime, today: Schedule, tomorrow: Schedule) -> Planned:
    for sch in (today, tomorrow):
        if now < sch.open_at:
            return Planned(sch.open_at, sch.open_rule, "ouvrir", sch.open_reason)
        if now < sch.close_at:
            return Planned(sch.close_at, "P3", "fermer", sch.close_reason)
    return Planned(tomorrow.close_at, "P3", "fermer", tomorrow.close_reason)  # pragma: no cover


# ---- mémoire d'un volet ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CoverMemory:
    """Ce dont les règles se souviennent pour un volet (tenu par le service de conseil)."""

    last_manual: datetime | None = None  # dernier mouvement fait à la main (T1)
    last_auto: datetime | None = None  # dernier mouvement fait par Fluzh (mode actif)
    protection: str | None = None  # protection en cours : C2, C3 ou C4
    protection_since: datetime | None = None
    before_protection: int | None = None  # position quand la protection a commencé
    ended_protection: str | None = None  # dernière protection finie, pour « rouvrir »
    override_until: datetime | None = None  # réouverture à la main respectée jusqu'à
    moves_day: date | None = None
    moves: int = 0  # mouvements automatiques du jour (T2)


PROTECTION_NAMES = {"C2": "l'orage", "C3": "la pluie", "C4": "la chaleur"}


def active_protection(climate: Climate, climate_enabled: bool) -> tuple[str, str] | None:
    """Protection en cours (C2 à C4) pour un volet, avec sa raison."""
    if not (climate.known and climate_enabled):
        return None
    for rule, reason in (("C2", climate.storm), ("C3", climate.rain), ("C4", climate.heat)):
        if reason is not None:
            return rule, reason
    return None


def track_protection(
    mem: CoverMemory, now: datetime, protection: str | None, position: int | None
) -> CoverMemory:
    """Note le début et la fin d'une protection."""
    if protection is not None and mem.protection is None:
        return replace(
            mem,
            protection=protection,
            protection_since=now,
            before_protection=position,
            ended_protection=None,
        )
    if protection is not None:
        return replace(mem, protection=protection)
    if mem.protection is not None:
        return replace(
            mem,
            protection=None,
            protection_since=None,
            ended_protection=mem.protection,
            override_until=None,
        )
    return mem


def manual_move(
    mem: CoverMemory, ts: datetime, old: int | None, new: int | None, s: RuleSettings
) -> CoverMemory:
    """Un mouvement fait à la main (télécommande ou Fluzh) : T1, et réouverture respectée."""
    mem = replace(mem, last_manual=ts, before_protection=None, ended_protection=None)
    reopening = old is not None and new is not None and new > old
    if mem.protection is not None and reopening and mem.protection != "C2":
        mem = replace(mem, override_until=ts + s.respect)
    return mem


def settle(mem: CoverMemory, decision: "Decision") -> CoverMemory:
    """Le volet est à sa place après une protection : on oublie la protection finie."""
    if decision.action is Action.NONE and mem.ended_protection is not None:
        return replace(mem, ended_protection=None, before_protection=None)
    return mem


def count_move(mem: CoverMemory, day: date) -> CoverMemory:
    if mem.moves_day != day:
        return replace(mem, moves_day=day, moves=1)
    return replace(mem, moves=mem.moves + 1)


def moves_today(mem: CoverMemory, day: date) -> int:
    return mem.moves if mem.moves_day == day else 0


# ---- décision -------------------------------------------------------------------


class Action(StrEnum):
    OPEN = "ouvrir"
    CLOSE = "fermer"
    MOVE = "position"
    HOLD = "attendre"  # une règle empêche un mouvement (C1, T1, T2, main respectée)
    NONE = "rien"  # rien à faire : le volet est déjà où il doit être


@dataclass(frozen=True, slots=True)
class Decision:
    rule: str
    action: Action
    position: int | None
    reason: str

    @property
    def moves(self) -> bool:
        return self.action in (Action.OPEN, Action.CLOSE, Action.MOVE)

    def same(self, other: "Decision | None") -> bool:
        return other is not None and (self.rule, self.action, self.position) == (
            other.rule,
            other.action,
            other.position,
        )


NOTHING = Decision("", Action.NONE, None, "")


def _toward(rule: str, target: int, position: int | None, reason: str) -> Decision:
    if position == target:
        return Decision(rule, Action.NONE, target, reason)
    if target == OPEN:
        action = Action.OPEN
    elif target == CLOSED:
        action = Action.CLOSE
    else:
        action = Action.MOVE
    return Decision(rule, action, target, reason)


def _programme_boundary(now: datetime, today: Schedule, yesterday: Schedule) -> datetime:
    """Dernière heure programmée passée (T1 : un mouvement à la main vaut jusqu'à la suivante)."""
    if now >= today.close_at:
        return today.close_at
    if now >= today.open_at:
        return today.open_at
    return yesterday.close_at


@dataclass(frozen=True, slots=True)
class CoverInput:
    position: int | None
    programme: bool
    climate: bool
    memory: CoverMemory


def decide(
    now: datetime,
    tz: ZoneInfo,
    cover: CoverInput,
    climate: Climate,
    s: RuleSettings,
    yesterday: Schedule,
    today: Schedule,
    tomorrow: Schedule,
) -> Decision:
    """Décision pour un volet, à l'instant ``now`` (CSL-06 à CSL-09)."""
    if not (cover.programme or cover.climate):
        return NOTHING  # manuel complet (EX-12)
    mem = cover.memory
    position = cover.position
    day_open = today.open_at <= now < today.close_at
    wanted = _wanted(now, tz, cover, climate, s, today, yesterday, tomorrow, day_open)

    # C1 : gel ou neige, aucun mouvement automatique, pour tous les volets
    if climate.known and climate.frost is not None and wanted.moves:
        return Decision("C1", Action.HOLD, wanted.position, f"{climate.frost} : {wanted.reason}")
    # T2 : quota du jour atteint, les ouvertures sont supprimées (les fermetures passent)
    if wanted.moves and position is not None and (wanted.position or 0) > position:
        local_day = now.astimezone(tz).date()
        quota = s.quota(local_day)
        if moves_today(mem, local_day) >= quota:
            return Decision(
                "T2",
                Action.HOLD,
                wanted.position,
                f"{quota} mouvements automatiques déjà faits aujourd'hui : le volet reste fermé",
            )
    return wanted


def _wanted(
    now: datetime,
    tz: ZoneInfo,
    cover: CoverInput,
    climate: Climate,
    s: RuleSettings,
    today: Schedule,
    yesterday: Schedule,
    tomorrow: Schedule,
    day_open: bool,
) -> Decision:
    mem = cover.memory
    position = cover.position
    protection = active_protection(climate, cover.climate)
    if protection is not None:
        rule, reason = protection
        if mem.override_until is not None and now < mem.override_until:
            if position == CLOSED:
                return Decision(rule, Action.NONE, CLOSED, reason)
            return Decision(
                rule,
                Action.HOLD,
                CLOSED,
                f"{reason} ; réouverture à la main respectée jusqu'à {hm(mem.override_until, tz)}",
            )
        return _toward(rule, CLOSED, position, reason)

    after = mem.ended_protection
    ended = f"fin de la protection contre {PROTECTION_NAMES[after]}" if after else ""
    if cover.programme:
        if day_open:
            target, rule, reason = OPEN, today.open_rule, today.open_reason
        else:
            target, rule, reason = CLOSED, "P3", today.close_reason
            if now < today.open_at:
                reason = yesterday.close_reason
        if ended:
            reason = f"{ended} : {reason}"
        boundary = _programme_boundary(now, today, yesterday)
        manual = mem.last_manual
        suspended = (
            manual is not None
            and manual >= boundary
            and (mem.last_auto is None or manual > mem.last_auto)
        )
        if suspended and manual is not None and position != target:
            nxt = next_planned(now, today, tomorrow)
            return Decision(
                "T1",
                Action.HOLD,
                target,
                f"volet bougé à la main à {hm(manual, tz)} : programme suspendu "
                f"jusqu'à {hm(nxt.at, tz)}",
            )
        return _toward(rule, target, position, reason)

    # Protection seule : après une protection, retour à la position d'avant, sauf la nuit
    if after is not None and mem.before_protection is not None:
        if not day_open:
            return Decision(after, Action.NONE, None, f"{ended} : la nuit, le volet reste fermé")
        return _toward(
            after,
            mem.before_protection,
            position,
            f"{ended} : retour à la position d'avant ({mem.before_protection} %)",
        )
    return NOTHING

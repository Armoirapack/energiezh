"""Alertes : règles, moteur anti-harcèlement et service d'envoi (spec 004)."""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from fluzh.core.live import LiveSnapshot, LiveState, LiveValue
from fluzh.domain import metrics as m
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.events import SourceState
from fluzh.domain.notification import Notification, Priority
from fluzh.ports.notifier import Notifier

log = logging.getLogger(__name__)

CHECK_INTERVAL_S = 15.0


# ---- règles ------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class AlertContext:
    now: datetime  # UTC
    local: datetime  # heure locale
    live: LiveSnapshot


@dataclass(frozen=True, slots=True)
class Check:
    """Résultat d'une règle. ``can_start=False`` : condition vraie, mais une alerte ne
    peut pas commencer maintenant (ex. onduleur la nuit) ; une alerte déjà en cours continue."""

    active: bool
    title: str = ""
    message: str = ""
    can_start: bool = True


@dataclass(frozen=True, slots=True)
class Policy:
    activate_after: timedelta = timedelta(0)
    clear_after: timedelta = timedelta(0)
    min_interval: timedelta = timedelta(0)
    repeat: timedelta | None = None
    priority: Priority = Priority.DEFAULT
    tags: tuple[str, ...] = ()
    resolved: str | None = None  # titre du message de fin


class Rule(Protocol):
    key: str
    policy: Policy

    def check(self, ctx: AlertContext) -> Check: ...


INACTIVE = Check(False)


def _fresh(ctx: AlertContext, source: str, metric: str) -> float | None:
    value = ctx.live.values.get(source, {}).get(metric)
    return None if value is None or value.stale else value.value


def _fr(x: float) -> str:
    return f"{x:,.0f}".replace(",", "\N{NARROW NO-BREAK SPACE}")  # 1 250 W


@dataclass
class SurplusRule:
    """ALR-04 : le surplus solaire part dans le réseau."""

    min_w: float = 100.0
    linky: str = "linky"
    production: str = "deye"
    key: str = "surplus"
    policy: Policy = Policy(
        activate_after=timedelta(minutes=3),
        clear_after=timedelta(minutes=15),
        min_interval=timedelta(hours=2),
        tags=("sunny",),
    )

    min_w_source: Callable[[], float] | None = None  # réglage modifiable à chaud (REG-06)

    def check(self, ctx: AlertContext) -> Check:
        min_w = self.min_w_source() if self.min_w_source is not None else self.min_w
        exported = _fresh(ctx, self.linky, m.POWER_EXPORT)
        imported = _fresh(ctx, self.linky, m.POWER_IMPORT)
        produced = _fresh(ctx, self.production, m.POWER_AC)
        hint = "Bon moment pour lancer le lave-linge, le lave-vaisselle ou une charge."
        if exported is not None:
            if exported <= min_w:
                return INACTIVE
            return Check(
                True,
                "Vous injectez dans le réseau",
                f"{_fr(exported)} VA partent dans le réseau. {hint}",
            )
        if imported == 0 and produced is not None and produced > min_w:
            return Check(
                True,
                "Surplus solaire",
                f"Vous ne tirez rien du réseau (production {_fr(produced)} W) : "
                f"le surplus part dans le réseau. {hint}",
            )
        return INACTIVE


def _all_stale(values: dict[str, LiveValue]) -> bool:
    return not values or all(v.stale for v in values.values())


@dataclass
class LinkyDownRule:
    """ALR-05 : plus de nouvelles du Linky."""

    source: str = "linky"
    key: str = "linky_muet"
    policy: Policy = Policy(
        activate_after=timedelta(minutes=5),
        clear_after=timedelta(minutes=2),
        priority=Priority.HIGH,
        tags=("warning",),
        resolved="Le Linky répond de nouveau",
    )

    def check(self, ctx: AlertContext) -> Check:
        status = ctx.live.sources.get(self.source)
        values = ctx.live.values.get(self.source, {})
        if status is not None and status.state is SourceState.ERROR:
            detail = status.detail or "erreur de lecture"
        elif _all_stale(values):
            detail = "plus aucune mesure reçue"
        else:
            return INACTIVE
        return Check(
            True,
            "Le Linky ne répond plus",
            f"Liaison avec le compteur : {detail}. Vérifiez le Raspberry Pi et le câble TIC.",
        )


@dataclass
class InverterDownRule:
    """ALR-06 : onduleur muet en pleine journée (la nuit, il s'éteint normalement)."""

    source: str = "deye"
    day_start: time = time(10)
    day_end: time = time(15)
    key: str = "onduleur_muet"
    policy: Policy = Policy(
        activate_after=timedelta(minutes=30),
        clear_after=timedelta(minutes=5),
        priority=Priority.HIGH,
        tags=("warning",),
        resolved="L'onduleur répond de nouveau",
    )

    def check(self, ctx: AlertContext) -> Check:
        status = ctx.live.sources.get(self.source)
        down = (
            status is None
            or status.state is not SourceState.OK
            or _all_stale(ctx.live.values.get(self.source, {}))
        )
        if not down:
            return INACTIVE
        daytime = self.day_start <= ctx.local.time() < self.day_end
        return Check(
            True,
            "L'onduleur ne répond plus",
            "Aucune donnée de l'onduleur en pleine journée : vérifiez son WiFi, "
            "ou le disjoncteur des panneaux.",
            can_start=daytime,
        )


@dataclass
class WeatherDownRule:
    """CSL-04 : prévisions météo de plus de 3 heures, les règles climat des volets s'arrêtent."""

    age: Callable[[datetime], timedelta]
    max_age: timedelta = timedelta(hours=3)
    key: str = "meteo"
    policy: Policy = Policy(
        repeat=timedelta(hours=24),
        tags=("cloud",),
        resolved="La météo est de nouveau à jour",
    )

    def check(self, ctx: AlertContext) -> Check:
        age = self.age(ctx.now)
        if age <= self.max_age:
            return INACTIVE
        hours = age // timedelta(hours=1)
        return Check(
            True,
            "Météo indisponible",
            f"Pas de prévisions depuis {hours} h : les volets ne sont plus protégés de la pluie, "
            "de l'orage ni de la chaleur. Vérifiez la connexion Internet du Pi.",
        )


DRIVE_MARKER = ".drive-ok"


@dataclass
class BackupRule:
    """ALR-07 : sauvegarde du Pi ou envoi sur Google Drive en retard."""

    directory: Path
    started_at: datetime  # référence tant qu'aucune sauvegarde n'existe
    max_age: timedelta = timedelta(hours=36)
    key: str = "sauvegarde"
    policy: Policy = Policy(
        repeat=timedelta(hours=24),
        priority=Priority.HIGH,
        tags=("warning",),
        resolved="Les sauvegardes sont de nouveau à jour",
    )

    def _age(self, path: Path, now: datetime) -> timedelta:
        return now - datetime.fromtimestamp(path.stat().st_mtime, now.tzinfo)

    def check(self, ctx: AlertContext) -> Check:
        problems = []
        backups = sorted(self.directory.glob("fluzh-*.sqlite.gz"))
        if backups:
            age = self._age(backups[-1], ctx.now)
            if age > self.max_age:
                problems.append(f"dernière sauvegarde du Pi il y a {age // timedelta(hours=1)} h")
        elif ctx.now - self.started_at > self.max_age:
            problems.append("aucune sauvegarde sur le Pi")
        marker = self.directory / DRIVE_MARKER
        if marker.exists():
            age = self._age(marker, ctx.now)
            if age > self.max_age:
                problems.append(
                    f"dernier envoi sur Google Drive il y a {age // timedelta(hours=1)} h"
                )
        if not problems:
            return INACTIVE
        text = "; ".join(problems)
        return Check(True, "Sauvegarde en retard", f"{text[0].upper()}{text[1:]}.")


# ---- moteur (ALR-02, ALR-03) --------------------------------------------------
@dataclass(frozen=True, slots=True)
class QuietHours:
    start: time = time(22)
    end: time = time(7)

    def __contains__(self, t: time) -> bool:
        if self.start <= self.end:
            return self.start <= t < self.end
        return t >= self.start or t < self.end


@dataclass
class _State:
    since: datetime | None = None  # condition vraie depuis
    clear_since: datetime | None = None  # condition fausse depuis (alerte en cours)
    firing: bool = False
    sent: bool = False
    last_sent: datetime | None = None
    pending_resolved: bool = False


@dataclass
class AlertEngine:
    rules: Sequence[Rule]
    _states: dict[str, _State] = field(default_factory=dict)

    def tick(self, ctx: AlertContext, *, quiet: bool = False) -> list[Notification]:
        out: list[Notification] = []
        for rule in self.rules:
            st = self._states.setdefault(rule.key, _State())
            try:
                check = rule.check(ctx)
            except Exception:
                log.exception("Règle %s : évaluation impossible", rule.key)
                continue
            if check.active and (check.can_start or st.firing or st.since is not None):
                self._on_active(rule, st, check, ctx.now, quiet, out)
            else:
                self._on_inactive(rule, st, ctx.now, quiet, out)
        return out

    @staticmethod
    def _on_active(
        rule: Rule, st: _State, check: Check, now: datetime, quiet: bool, out: list[Notification]
    ) -> None:
        p = rule.policy
        st.clear_since = None
        st.pending_resolved = False
        st.since = st.since or now
        if not st.firing and now - st.since >= p.activate_after:
            st.firing = True
        if not st.firing or quiet:
            return
        if st.last_sent is not None:
            elapsed = now - st.last_sent
            if st.sent and (p.repeat is None or elapsed < p.repeat):
                return
            if not st.sent and elapsed < p.min_interval:
                return
        out.append(Notification(check.title, check.message, p.priority, p.tags))
        st.sent = True
        st.last_sent = now

    @staticmethod
    def _on_inactive(
        rule: Rule, st: _State, now: datetime, quiet: bool, out: list[Notification]
    ) -> None:
        p = rule.policy
        st.since = None
        if st.firing:
            st.clear_since = st.clear_since or now
            if now - st.clear_since >= p.clear_after:
                st.pending_resolved = st.sent and p.resolved is not None
                st.firing = st.sent = False
                st.clear_since = None
        if st.pending_resolved and not quiet:
            st.pending_resolved = False
            title = p.resolved or ""
            out.append(
                Notification(
                    title, "Tout est rentré dans l'ordre.", Priority.LOW, ("white_check_mark",)
                )
            )


# ---- service -----------------------------------------------------------------
class AlertService:
    """Évalue les règles toutes les 15 s et envoie les notifications (ALR-08 au démarrage)."""

    name = "alertes"

    def __init__(
        self,
        engine: AlertEngine,
        notifier: Notifier,
        live: LiveState,
        tz: ZoneInfo,
        *,
        quiet: QuietHours | Callable[[], QuietHours | None] | None = QuietHours(),
        startup: Notification | None = None,
        startup_enabled: Callable[[], bool] = lambda: True,
        clock: Clock = utcnow,
        interval_s: float = CHECK_INTERVAL_S,
    ) -> None:
        self._engine = engine
        self._notifier = notifier
        self._live = live
        self._tz = tz
        self._quiet = quiet
        self._startup = startup
        self._startup_enabled = startup_enabled
        self._clock = clock
        self._interval = interval_s

    def tick(self, now: datetime) -> list[Notification]:
        local = now.astimezone(self._tz)
        ctx = AlertContext(now, local, self._live.snapshot(now))
        hours = self._quiet() if callable(self._quiet) else self._quiet
        quiet = hours is not None and local.time() in hours
        return self._engine.tick(ctx, quiet=quiet)

    async def _send(self, notifications: Sequence[Notification]) -> None:
        for n in notifications:
            try:
                await asyncio.to_thread(self._notifier.send, n)
                log.debug("Notification transmise : %s", n.title)
            except Exception:
                log.exception("Notification « %s » : envoi impossible", n.title)

    async def run(self) -> None:
        if self._startup is not None and self._startup_enabled():
            await self._send([self._startup])
        while True:
            await asyncio.sleep(self._interval)
            await self._send(self.tick(self._clock()))

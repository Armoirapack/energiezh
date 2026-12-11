"""Application FastAPI : page temps réel, API JSON et WebSocket."""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import (
    BackgroundTasks,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from fluzh import __version__
from fluzh.adapters.notify.webpush import (
    InvalidSubscriptionError,
    WebPushNotifier,
    check_subscription,
)
from fluzh.adapters.web.auth import (
    LOGOUT_URL,
    AccessMiddleware,
    AccessVerifier,
    CloudflareAccessVerifier,
    SecurityHeadersMiddleware,
)
from fluzh.core.advisor import Advice
from fluzh.core.config import AppConfig
from fluzh.core.covers import CoverService, UnknownCoverError
from fluzh.core.forecast import ProductionForecastService, panel_curves
from fluzh.core.history import HistoryService
from fluzh.core.live import LiveSnapshot
from fluzh.core.nowcast import SOURCE_PIAF, rain_hour
from fluzh.core.runtime import Runtime
from fluzh.core.settings import CoverSettings, SettingDef, SettingsError, SettingsService
from fluzh.core.stats import EnergyBalance, Period
from fluzh.core.tariffs import Money, Tariffs
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.cover import CoverState
from fluzh.domain.notification import Notification, Priority
from fluzh.domain.weather import rain_level
from fluzh.ports.cover import CoverUnavailableError
from fluzh.ports.push import PushSubscription

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
WS_REFRESH_S = 2.0  # envoi périodique même sans nouvel événement (détection « périmé »)
MAX_DAYS = 400  # API-01
MAX_HISTORY = timedelta(days=31)  # API-02


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str


class MeOut(BaseModel):
    """Personne connectée (FAM-05) ; ``null`` sans contrôle d'accès."""

    email: str | None
    logout_url: str | None
    alerts: bool = False  # les alertes peuvent être activées sur cet appareil (WPN-02)


class PushKeyOut(BaseModel):
    public_key: str


class PushKeysIn(BaseModel):
    p256dh: str
    auth: str


class SubscriptionIn(BaseModel):
    """Abonnement tel que le navigateur le donne (``PushSubscription.toJSON()``)."""

    endpoint: str
    keys: PushKeysIn


class UnsubscribeIn(BaseModel):
    endpoint: str


class LiveValueOut(BaseModel):
    value: float
    unit: str
    ts: datetime
    stale: bool


class SourceOut(BaseModel):
    state: str
    detail: str
    ts: datetime


class AdviceOut(BaseModel):
    """Dernière décision du mode conseil pour un volet (CSL-13)."""

    rule: str
    action: str  # ouvrir, fermer, position, attendre, rien
    position: int | None
    reason: str
    since: datetime | None


class PlannedOut(BaseModel):
    at: datetime
    rule: str
    action: str  # ouvrir, fermer
    reason: str


class DoneOut(BaseModel):
    at: datetime
    rule: str
    action: str
    reason: str


class CoverOut(BaseModel):
    """Un volet (VLX-01). Position : 0 = fermé, 100 = ouvert ; ``null`` = inconnue."""

    id: str
    name: str
    position: int | None
    target: int | None
    motion: str  # arret, ouverture, fermeture
    available: bool
    # Réglages du volet (REG-09) ; null sans réglages
    profile: str | None = None
    programme: bool | None = None
    climate: bool | None = None
    auto: bool | None = None  # interrupteur « Automatique » (ACT-01)
    active: bool = False  # bouge seul en ce moment : mode actif et volet automatique
    done: DoneOut | None = None  # dernière action faite par Fluzh (ACT-08)
    # Mode conseil (CSL-13) ; null sans mode conseil
    advice: AdviceOut | None = None
    planned: PlannedOut | None = None

    @classmethod
    def from_state(
        cls,
        s: CoverState,
        cs: CoverSettings | None = None,
        advice: Advice | None = None,
        active: bool = False,
    ) -> "CoverOut":
        d = advice.decision if advice else None
        done = advice.done if advice else None
        p = advice.planned if advice else None
        return cls(
            id=s.id,
            name=s.name,
            position=s.position,
            target=s.target,
            motion=s.motion.value,
            available=s.available,
            profile=cs.profile if cs else None,
            programme=cs.programme if cs else None,
            climate=cs.climate if cs else None,
            auto=cs.auto if cs else None,
            active=active,
            done=(
                DoneOut(
                    at=done.at,
                    rule=done.decision.rule,
                    action=done.decision.action.value,
                    reason=done.decision.reason,
                )
                if done
                else None
            ),
            advice=(
                AdviceOut(
                    rule=d.rule,
                    action=d.action.value,
                    position=d.position,
                    reason=d.reason,
                    since=advice.since if advice else None,
                )
                if d
                else None
            ),
            planned=(
                PlannedOut(at=p.at, rule=p.rule, action=p.action, reason=p.reason) if p else None
            ),
        )


class DecisionOut(BaseModel):
    ts: datetime
    cover_id: str  # « * » : note pour tous les volets
    cover_name: str
    rule: str
    action: str
    position: int | None
    reason: str
    applied: bool


class DecisionsOut(BaseModel):
    """Journal des volets d'un jour (CSL-13) et état du mode conseil."""

    enabled: bool
    message: str
    weather_updated: datetime | None = None
    calendar_until: date | None = None
    decisions: list[DecisionOut] = []


class CoverSettingsIn(BaseModel):
    """Réglages d'un volet (REG-04) ; seuls les champs fournis sont modifiés."""

    name: str | None = None
    profile: str | None = None
    programme: bool | None = None
    climate: bool | None = None
    auto: bool | None = None


class SettingDefOut(BaseModel):
    key: str
    group: str
    label: str
    kind: str
    default: Any
    unit: str
    min: float | None
    max: float | None
    step: float | None
    options: list[tuple[str, str]]
    disabled: list[str]
    help: str

    @classmethod
    def from_def(cls, d: SettingDef) -> "SettingDefOut":
        return cls(
            key=d.key,
            group=d.group,
            label=d.label,
            kind=d.kind,
            default=d.default,
            unit=d.unit,
            min=d.min,
            max=d.max,
            step=d.step,
            options=list(d.options),
            disabled=list(d.disabled),
            help=d.help,
        )


class SettingsOut(BaseModel):
    defs: list[SettingDefOut]
    values: dict[str, Any]


class SettingChangeOut(BaseModel):
    ts: datetime
    email: str
    key: str
    label: str
    old: Any  # null = valeur par défaut
    new: Any


class CoverIn(BaseModel):
    position: int = Field(ge=0, le=100)


class LiveOut(BaseModel):
    """Réponse de ``GET /api/live`` et messages du WebSocket ``/ws/live`` (WEB-05).

    ``covers`` : volets (VLX-06), ``null`` s'ils ne sont pas configurés.
    """

    ts: datetime
    house_consumption: float | None
    sources: dict[str, SourceOut]
    values: dict[str, dict[str, LiveValueOut]]
    covers: list[CoverOut] | None = None

    @classmethod
    def from_snapshot(cls, snap: LiveSnapshot, covers: list["CoverOut"] | None = None) -> "LiveOut":
        return cls(
            covers=covers,
            ts=snap.ts,
            house_consumption=snap.house_consumption,
            sources={
                name: SourceOut(state=s.state.value, detail=s.detail, ts=s.ts)
                for name, s in snap.sources.items()
            },
            values={
                source: {
                    metric: LiveValueOut(value=v.value, unit=v.unit, ts=v.ts, stale=v.stale)
                    for metric, v in metrics.items()
                }
                for source, metrics in snap.values.items()
            },
        )


class BalanceOut(BaseModel):
    """Bilan d'une période (kWh, taux entre 0 et 1 ; ``null`` = inconnu)."""

    period: str  # premier jour de la période
    start: datetime
    end: datetime
    import_kwh: float | None
    export_kwh: float | None
    production_kwh: float | None
    self_consumption_kwh: float | None
    house_kwh: float | None
    self_consumption_rate: float | None
    self_sufficiency_rate: float | None
    partial: bool
    # Euros (EUR-03, EUR-04) : ``priced`` faux si une partie de la période n'a pas de tarif
    priced: bool = False
    cost_eur: float | None = None
    savings_eur: float | None = None  # exacte, si l'injection est mesurée
    savings_min_eur: float | None = None  # sinon fourchette
    savings_max_eur: float | None = None

    @classmethod
    def from_balance(cls, b: EnergyBalance, money: Money | None = None) -> "BalanceOut":
        def r(x: float | None, n: int = 3) -> float | None:
            return None if x is None else round(x, n)

        euros = (money or Money()).rounded()
        return cls(
            priced=euros.priced,
            cost_eur=euros.cost,
            savings_eur=euros.savings,
            savings_min_eur=euros.savings_min,
            savings_max_eur=euros.savings_max,
            period=b.label.isoformat(),
            start=b.start,
            end=b.end,
            import_kwh=b.import_kwh,
            export_kwh=b.export_kwh,
            production_kwh=b.production_kwh,
            self_consumption_kwh=r(b.self_consumption_kwh),
            house_kwh=r(b.house_kwh),
            self_consumption_rate=r(b.self_consumption_rate, 4),
            self_sufficiency_rate=r(b.self_sufficiency_rate, 4),
            partial=b.partial,
        )


class PointOut(BaseModel):
    ts: datetime
    avg: float
    min: float
    max: float


class ForecastHourOut(BaseModel):
    start: datetime
    watts: float


class ForecastDayOut(BaseModel):
    day: date
    kwh: float
    euros: float | None  # au tarif du jour, ``null`` sans tarif
    best_start: datetime | None  # meilleur créneau de 3 heures
    best_kwh: float


class ProductionForecastOut(BaseModel):
    """Prévision de production (PRD-08) ; ``enabled`` faux sans coordonnées (PRD-09)."""

    enabled: bool
    message: str | None = None
    fetched: datetime | None = None
    days: list[ForecastDayOut] = []
    hours: list[ForecastHourOut] = []
    mean_error_pct: float | None = None  # écart moyen absolu sur 30 jours (PRD-06)


class ComparisonHourOut(BaseModel):
    start: datetime
    forecast_w: float
    actual_w: float | None


class ComparisonOut(BaseModel):
    day: date
    forecast_kwh: float | None
    actual_kwh: float | None
    error_pct: float | None
    hours: list[ComparisonHourOut]
    notes: list[str]


class PanelPointOut(BaseModel):
    ts: datetime
    watts: float


class PanelCurveOut(BaseModel):
    panel: int
    points: list[PanelPointOut]


class RainStepOut(BaseModel):
    start: datetime
    mm_h: float
    level: str  # sec, pluie faible, pluie modérée, pluie forte


class RainOut(BaseModel):
    """Pluie dans l'heure (spec 011, PLU-06) ; ``radar`` faux : repli sur Open-Meteo."""

    enabled: bool
    message: str | None = None
    summary: str | None = None
    source: str | None = None
    radar: bool = False
    run: datetime | None = None
    steps: list[RainStepOut] = []


FORECAST_OFF = (
    "Prévisions désactivées : coordonnées de la maison absentes (section location de fluzh.yaml)."
)


def create_app(
    config: AppConfig,
    runtime: Runtime,
    clock: Clock = utcnow,
    history: HistoryService | None = None,
    verifier: AccessVerifier | None = None,
    push: WebPushNotifier | None = None,
    settings: SettingsService | None = None,
) -> FastAPI:
    """Construit l'application web ; démarre et arrête les sources avec le serveur.

    Avec ``auth.mode: cloudflare_access``, chaque requête doit porter un jeton valide
    (spec 005) ; ``verifier`` remplace la vérification réelle dans les tests.
    ``push`` : notifications web (spec 006), ``None`` si elles sont désactivées.
    """

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="Fluzh", version=__version__, lifespan=lifespan)
    app.state.config = config
    app.state.runtime = runtime
    auth = config.auth
    protected = auth.mode == "cloudflare_access"
    if protected:
        if verifier is None:
            if not (auth.team_domain and auth.audience):  # déjà exigé par AuthConfig
                raise ValueError("auth : team_domain et audience sont obligatoires")
            verifier = CloudflareAccessVerifier(
                auth.team_domain, auth.audience, auth.allowed_emails
            )
        app.add_middleware(AccessMiddleware, verifier=verifier)
    else:
        log.warning(
            "Contrôle d'accès désactivé (auth.mode: none) : réservé au développement (FAM-04)."
        )
    app.add_middleware(SecurityHeadersMiddleware)  # ajouté en dernier : enveloppe aussi les refus

    def user_email(request: Request) -> str | None:
        email: str | None = getattr(request.state, "user_email", None)
        return email

    def cover_out(state: CoverState) -> CoverOut:
        cs = None
        if settings is not None and runtime.covers is not None:
            cs = settings.cover(state.id, runtime.covers.default_name(state.id))
        advisor = runtime.advisor
        advice = advisor.advice(state.id) if advisor is not None else None
        active = advisor is not None and advisor.active(state.id)
        return CoverOut.from_state(state, cs, advice, active)

    def covers_out() -> list[CoverOut] | None:
        if runtime.covers is None:
            return None
        return [cover_out(c) for c in runtime.covers.covers()]

    def live() -> LiveOut:
        return LiveOut.from_snapshot(runtime.live.snapshot(clock()), covers_out())

    @app.get("/health", response_model=HealthResponse, tags=["système"])
    def health() -> HealthResponse:
        """Indique que le service tourne (Docker, script de déploiement)."""
        return HealthResponse(status="ok", version=__version__)

    @app.get("/api/me", response_model=MeOut, tags=["système"])
    def api_me(request: Request) -> MeOut:
        """Adresse de la personne connectée et lien de déconnexion (FAM-05)."""
        email = user_email(request)
        return MeOut(
            email=email,
            logout_url=LOGOUT_URL if protected else None,
            alerts=push is not None,
        )

    def require_push() -> WebPushNotifier:
        if push is None:
            raise HTTPException(404, "Notifications désactivées")
        return push

    @app.get("/api/push/key", response_model=PushKeyOut, tags=["notifications"])
    def api_push_key() -> PushKeyOut:
        """Clé publique VAPID, pour l'abonnement du navigateur (WPN-03)."""
        return PushKeyOut(public_key=require_push().keys.public_key)

    @app.post("/api/push/subscriptions", status_code=201, tags=["notifications"])
    def api_subscribe(
        body: SubscriptionIn, request: Request, background: BackgroundTasks
    ) -> dict[str, bool]:
        """Enregistre l'abonnement de cet appareil, puis lui envoie un essai (WPN-03)."""
        notifier = require_push()
        email = user_email(request)
        try:
            check_subscription(body.endpoint, body.keys.p256dh, body.keys.auth)
        except InvalidSubscriptionError as exc:
            raise HTTPException(422, str(exc)) from exc
        sub = PushSubscription(body.endpoint, body.keys.p256dh, body.keys.auth, email or "")
        notifier.store.add(sub)
        log.info("Alertes activées sur un appareil de %s", email or "(développement)")
        background.add_task(
            notifier.deliver,
            sub,
            Notification(
                "Alertes activées",
                "Cet appareil recevra les alertes de Fluzh.",
                Priority.LOW,
                ("white_check_mark",),
            ),
        )
        return {"ok": True}

    @app.delete("/api/push/subscriptions", status_code=204, tags=["notifications"])
    def api_unsubscribe(body: UnsubscribeIn, request: Request) -> Response:
        """Arrête les envois vers cet appareil (WPN-03)."""
        notifier = require_push()
        email = user_email(request)
        notifier.store.remove(body.endpoint, email if protected else None)
        return Response(status_code=204)

    def require_covers() -> CoverService:
        if runtime.covers is None:
            raise HTTPException(404, "Volets non configurés")
        return runtime.covers

    def who(request: Request) -> str:
        return user_email(request) or "(développement)"

    def same_origin(request: Request) -> None:
        """Refuse une commande lancée depuis un autre site (le navigateur envoie ``Origin``)."""
        origin = request.headers.get("origin")
        if origin is None:
            return
        if origin.split("://", 1)[-1] != request.headers.get("host"):
            raise HTTPException(403, "Commande refusée : autre origine")

    @app.get("/api/covers", response_model=list[CoverOut], tags=["volets"])
    def api_covers() -> list[CoverOut]:
        """Volets et leur état (VLX-05)."""
        require_covers()
        return covers_out() or []

    @app.put("/api/covers/{cover_id}", status_code=202, tags=["volets"])
    async def api_cover_set(cover_id: str, body: CoverIn, request: Request) -> dict[str, bool]:
        """Demande une position : 0 = fermé, 100 = ouvert (VLX-05)."""
        service = require_covers()
        same_origin(request)
        try:
            await service.set_position(cover_id, body.position, who(request))
        except UnknownCoverError as exc:
            raise HTTPException(404, "Volet inconnu") from exc
        except CoverUnavailableError as exc:
            raise HTTPException(503, f"Hub Velux injoignable : {exc}") from exc
        return {"ok": True}

    @app.post("/api/covers/close-all", status_code=202, tags=["volets"])
    async def api_cover_close_all(request: Request) -> dict[str, bool]:
        """Ferme tous les volets (VLX-06)."""
        service = require_covers()
        same_origin(request)
        failed = await service.close_all(who(request))
        if failed:
            raise HTTPException(503, f"Hub Velux : commande non prise pour {', '.join(failed)}")
        return {"ok": True}

    @app.get("/api/covers/decisions", response_model=DecisionsOut, tags=["volets"])
    def api_cover_decisions(
        day: Annotated[date | None, Query(alias="date")] = None,
        cover: str | None = None,
    ) -> DecisionsOut:
        """Journal des volets pour un jour local, filtrable par volet (CSL-13)."""
        require_covers()
        advisor = runtime.advisor
        if advisor is None:
            return DecisionsOut(
                enabled=False,
                message="Mode conseil désactivé : coordonnées de la maison absentes "
                "(section location de fluzh.yaml).",
            )
        tz = config.tz
        local_day = day or clock().astimezone(tz).date()
        start = datetime.combine(local_day, datetime.min.time(), tz)
        end = datetime.combine(local_day + timedelta(days=1), datetime.min.time(), tz)
        status = advisor.status()
        return DecisionsOut(
            enabled=True,
            message=status["message"],
            weather_updated=status["weather_updated"],
            calendar_until=status["calendar_until"],
            decisions=[
                DecisionOut(
                    ts=r.ts,
                    cover_id=r.cover_id,
                    cover_name=r.cover_name,
                    rule=r.rule,
                    action=r.action,
                    position=r.position,
                    reason=r.reason,
                    applied=r.applied,
                )
                for r in advisor.journal(start, end, cover)
            ],
        )

    @app.get("/api/rain/nowcast", response_model=RainOut, tags=["volets"])
    def api_rain_nowcast() -> RainOut:
        """Pluie dans l'heure, par pas de 5 minutes (PLU-06)."""
        advisor = runtime.advisor
        if advisor is None:
            return RainOut(enabled=False, message="Coordonnées de la maison absentes.")
        if advisor.rain is None:
            return RainOut(
                enabled=False, message="Pluie dans l'heure désactivée : pas de clé Météo-France."
            )
        now = clock()
        moderate = float(settings.get("climat.pluie_seuil")) if settings else 2.5  # type: ignore[arg-type]
        hour = rain_hour(
            now, advisor.rain.current(now), advisor.weather.forecast, config.tz, moderate
        )
        radar = hour.source == SOURCE_PIAF
        message = None
        if not radar:
            latest = advisor.rain.latest
            message = (
                "Radar Météo-France indisponible : prévision Open-Meteo au quart d'heure."
                if latest
                else "Radar Météo-France pas encore reçu : prévision Open-Meteo au quart d'heure."
            )
        renew = advisor.rain.renew_by(now)
        if renew is not None:
            notice = (
                f"Clé Météo-France à renouveler avant le "
                f"{renew.astimezone(config.tz):%d/%m/%Y} (portail-api.meteofrance.fr)."
            )
            message = f"{message} {notice}" if message else notice
        return RainOut(
            enabled=True,
            message=message,
            summary=hour.summary,
            source=hour.source,
            radar=radar,
            run=hour.run,
            steps=[
                RainStepOut(
                    start=s.start, mm_h=round(s.mm_h, 1), level=rain_level(s.mm_h, moderate)
                )
                for s in hour.steps
            ],
        )

    def require_settings() -> SettingsService:
        if settings is None:
            raise HTTPException(404, "Réglages indisponibles")
        return settings

    @app.get("/api/settings", response_model=SettingsOut, tags=["réglages"])
    def api_settings() -> SettingsOut:
        """Catalogue des réglages et valeurs actuelles (REG-04)."""
        service = require_settings()
        return SettingsOut(
            defs=[SettingDefOut.from_def(d) for d in service.defs], values=service.values()
        )

    @app.put("/api/settings", response_model=SettingsOut, tags=["réglages"])
    def api_settings_update(body: dict[str, Any], request: Request) -> SettingsOut:
        """Modifie un ou plusieurs réglages, tous ou aucun (REG-01, REG-04)."""
        service = require_settings()
        same_origin(request)
        try:
            values = service.update(body, who(request))
        except SettingsError as exc:
            raise HTTPException(422, str(exc)) from exc
        return SettingsOut(defs=[SettingDefOut.from_def(d) for d in service.defs], values=values)

    @app.put("/api/covers/{cover_id}/settings", response_model=CoverOut, tags=["réglages"])
    def api_cover_settings(cover_id: str, body: CoverSettingsIn, request: Request) -> CoverOut:
        """Nom, profil et interrupteurs Programme et Climat d'un volet (REG-04)."""
        service = require_settings()
        covers = require_covers()
        same_origin(request)
        try:
            default = covers.default_name(cover_id)
        except UnknownCoverError as exc:
            raise HTTPException(404, "Volet inconnu") from exc
        try:
            service.update_cover(
                cover_id, body.model_dump(exclude_none=True), who(request), default
            )
        except SettingsError as exc:
            raise HTTPException(422, str(exc)) from exc
        return cover_out(covers.get(cover_id))

    @app.get("/api/settings/history", response_model=list[SettingChangeOut], tags=["réglages"])
    def api_settings_history() -> list[SettingChangeOut]:
        """Les 100 derniers changements de réglages (REG-03)."""
        service = require_settings()
        names = {c.id: c.name for c in runtime.covers.covers()} if runtime.covers else {}

        def decode(raw: str | None) -> Any:
            return None if raw is None else json.loads(raw)

        return [
            SettingChangeOut(
                ts=c.ts,
                email=c.email,
                key=c.key,
                label=service.label(c.key, names),
                old=decode(c.old),
                new=decode(c.new),
            )
            for c in service.history(100)
        ]

    @app.get("/api/live", response_model=LiveOut, tags=["temps réel"])
    def api_live() -> LiveOut:
        """Dernière valeur de chaque métrique, état des sources."""
        return live()

    @app.websocket("/ws/live")
    async def ws_live(websocket: WebSocket) -> None:
        """Pousse l'état à chaque nouvel événement, et au moins toutes les 2 s (WEB-03)."""
        await websocket.accept()
        with runtime.bus.subscribe() as queue:
            try:
                while True:
                    await websocket.send_text(live().model_dump_json())
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(queue.get(), WS_REFRESH_S)
                        await asyncio.sleep(0.1)  # regroupe les mesures d'une même trame
                        while not queue.empty():
                            queue.get_nowait()
            except WebSocketDisconnect:
                pass

    def require_history() -> HistoryService:
        if history is None:
            raise HTTPException(503, "Historique désactivé (storage.enabled: false)")
        return history

    @app.get("/api/stats", response_model=list[BalanceOut], tags=["historique"])
    def api_stats(
        period: Period,
        start: date,
        end: date,
    ) -> list[BalanceOut]:
        """Bilans d'énergie par jour, mois ou année, en heure locale (API-01)."""
        service = require_history()
        if end < start:
            raise HTTPException(422, "end doit être postérieur ou égal à start")
        if period is Period.DAY and (end - start).days >= MAX_DAYS:
            raise HTTPException(422, f"{MAX_DAYS} jours au plus par requête")
        balances = service.balances(period, start, end)
        tariffs = current_tariffs()
        if not tariffs.items:
            return [BalanceOut.from_balance(b) for b in balances]
        money = service.money(period, start, end, tariffs)
        return [BalanceOut.from_balance(b, e) for b, e in zip(balances, money, strict=True)]

    def current_tariffs() -> Tariffs:
        if settings is None:
            return Tariffs()
        return Tariffs.from_value(settings.get("tarifs.liste"))

    def require_forecast() -> ProductionForecastService:
        if runtime.forecast is None:
            raise HTTPException(503, FORECAST_OFF)
        return runtime.forecast

    @app.get("/api/forecast/production", response_model=ProductionForecastOut, tags=["prévisions"])
    def api_forecast_production() -> ProductionForecastOut:
        """Production prévue de J à J+3, heure par heure et par jour (PRD-08)."""
        forecast = runtime.forecast
        if forecast is None:
            return ProductionForecastOut(enabled=False, message=FORECAST_OFF)
        irr = forecast.irradiance
        days = forecast.days()
        return ProductionForecastOut(
            enabled=True,
            message=None if irr else "Météo pas encore reçue : nouvel essai dans une heure.",
            fetched=irr.fetched if irr else None,
            days=[
                ForecastDayOut(
                    day=d.day,
                    kwh=d.kwh,
                    euros=forecast.value(d),
                    best_start=d.best_start,
                    best_kwh=d.best_kwh,
                )
                for d in days
            ],
            hours=[ForecastHourOut(start=h.start, watts=h.watts) for d in days for h in d.hours],
            mean_error_pct=forecast.mean_error(),
        )

    @app.get("/api/forecast/comparison", response_model=ComparisonOut, tags=["prévisions"])
    def api_forecast_comparison(
        day: Annotated[date | None, Query(alias="date")] = None,
    ) -> ComparisonOut:
        """Prévision de la veille et production réelle d'un jour passé (PRD-06)."""
        forecast = require_forecast()
        local_day = day or clock().astimezone(config.tz).date() - timedelta(days=1)
        c = forecast.comparison(local_day)
        return ComparisonOut(
            day=c.day,
            forecast_kwh=c.forecast_kwh,
            actual_kwh=c.actual_kwh,
            error_pct=c.error_pct,
            hours=[
                ComparisonHourOut(start=h.start, forecast_w=h.forecast_w, actual_w=h.actual_w)
                for h in c.hours
            ],
            notes=c.notes,
        )

    @app.get("/api/forecast/panels", response_model=list[PanelCurveOut], tags=["prévisions"])
    def api_forecast_panels(
        day: Annotated[date | None, Query(alias="date")] = None,
    ) -> list[PanelCurveOut]:
        """Production de chaque panneau sur la journée, pour voir les ombres (PRD-11)."""
        service = require_history()
        local_day = day or clock().astimezone(config.tz).date()
        return [
            PanelCurveOut(panel=c.panel, points=[PanelPointOut(ts=t, watts=w) for t, w in c.points])
            for c in panel_curves(service, local_day)
        ]

    @app.get("/api/history", response_model=list[PointOut], tags=["historique"])
    def api_history(
        source: str,
        metric: str,
        start: datetime,
        end: datetime,
        step: Annotated[int, Query(ge=60, le=86_400)] = 60,
    ) -> list[PointOut]:
        """Courbe d'une métrique, regroupée par pas de ``step`` secondes (API-02)."""
        service = require_history()
        start, end = (t if t.tzinfo else t.replace(tzinfo=service.tz) for t in (start, end))
        if end <= start:
            raise HTTPException(422, "end doit être postérieur à start")
        if end - start > MAX_HISTORY:
            raise HTTPException(422, "31 jours au plus par requête")
        points = service.curve(source, metric, start, end, step)
        return [PointOut(ts=p.ts, avg=p.avg, min=p.min, max=p.max) for p in points]

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        """Service worker des notifications, à la racine pour couvrir tout le site (WPN-01)."""
        return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript")

    @app.get("/reglages", include_in_schema=False)
    def settings_page() -> FileResponse:
        """Page des réglages (REG-08)."""
        return FileResponse(STATIC_DIR / "reglages.html")

    @app.get("/volets/journal", include_in_schema=False)
    def journal_page() -> FileResponse:
        """Journal des volets (CSL-13)."""
        return FileResponse(STATIC_DIR / "journal.html")

    @app.get("/previsions", include_in_schema=False)
    def forecast_page() -> FileResponse:
        """Page des prévisions de production (PRD-08)."""
        return FileResponse(STATIC_DIR / "previsions.html")

    @app.get("/historique", include_in_schema=False)
    def history_page() -> FileResponse:
        """Page historique (PAG-01)."""
        return FileResponse(STATIC_DIR / "historique.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app

"""Application FastAPI : page temps réel, API JSON et WebSocket."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from fluzh import __version__
from fluzh.adapters.web.auth import (
    LOGOUT_URL,
    AccessMiddleware,
    AccessVerifier,
    CloudflareAccessVerifier,
    SecurityHeadersMiddleware,
)
from fluzh.core.config import AppConfig
from fluzh.core.history import HistoryService
from fluzh.core.live import LiveSnapshot
from fluzh.core.runtime import Runtime
from fluzh.core.stats import EnergyBalance, Period
from fluzh.domain.clock import Clock, utcnow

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


class LiveValueOut(BaseModel):
    value: float
    unit: str
    ts: datetime
    stale: bool


class SourceOut(BaseModel):
    state: str
    detail: str
    ts: datetime


class LiveOut(BaseModel):
    """Réponse de ``GET /api/live`` et messages du WebSocket ``/ws/live`` (WEB-05)."""

    ts: datetime
    house_consumption: float | None
    sources: dict[str, SourceOut]
    values: dict[str, dict[str, LiveValueOut]]

    @classmethod
    def from_snapshot(cls, snap: LiveSnapshot) -> "LiveOut":
        return cls(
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

    @classmethod
    def from_balance(cls, b: EnergyBalance) -> "BalanceOut":
        def r(x: float | None, n: int = 3) -> float | None:
            return None if x is None else round(x, n)

        return cls(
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


def create_app(
    config: AppConfig,
    runtime: Runtime,
    clock: Clock = utcnow,
    history: HistoryService | None = None,
    verifier: AccessVerifier | None = None,
) -> FastAPI:
    """Construit l'application web ; démarre et arrête les sources avec le serveur.

    Avec ``auth.mode: cloudflare_access``, chaque requête doit porter un jeton valide
    (spec 005) ; ``verifier`` remplace la vérification réelle dans les tests.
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

    def live() -> LiveOut:
        return LiveOut.from_snapshot(runtime.live.snapshot(clock()))

    @app.get("/health", response_model=HealthResponse, tags=["système"])
    def health() -> HealthResponse:
        """Indique que le service tourne (Docker, script de déploiement)."""
        return HealthResponse(status="ok", version=__version__)

    @app.get("/api/me", response_model=MeOut, tags=["système"])
    def api_me(request: Request) -> MeOut:
        """Adresse de la personne connectée et lien de déconnexion (FAM-05)."""
        email = getattr(request.state, "user_email", None)
        return MeOut(email=email, logout_url=LOGOUT_URL if protected else None)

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
        return [BalanceOut.from_balance(b) for b in service.balances(period, start, end)]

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

    @app.get("/historique", include_in_schema=False)
    def history_page() -> FileResponse:
        """Page historique (PAG-01)."""
        return FileResponse(STATIC_DIR / "historique.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app

"""Application FastAPI : page temps réel, API JSON et WebSocket."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from energiezh import __version__
from energiezh.core.config import AppConfig
from energiezh.core.live import LiveSnapshot
from energiezh.core.runtime import Runtime
from energiezh.domain.clock import Clock, utcnow

STATIC_DIR = Path(__file__).parent / "static"
WS_REFRESH_S = 2.0  # envoi périodique même sans nouvel événement (détection « périmé »)


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str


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


def create_app(config: AppConfig, runtime: Runtime, clock: Clock = utcnow) -> FastAPI:
    """Construit l'application web ; démarre et arrête les sources avec le serveur."""

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="energiezh", version=__version__, lifespan=lifespan)
    app.state.config = config
    app.state.runtime = runtime

    def live() -> LiveOut:
        return LiveOut.from_snapshot(runtime.live.snapshot(clock()))

    @app.get("/health", response_model=HealthResponse, tags=["système"])
    def health() -> HealthResponse:
        """Indique que le service tourne (Docker, script de déploiement)."""
        return HealthResponse(status="ok", version=__version__)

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

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app

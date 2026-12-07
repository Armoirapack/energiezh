"""Application FastAPI."""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from energiezh import __version__
from energiezh.core.config import AppConfig


class HealthResponse(BaseModel):
    """Réponse de ``GET /health``."""

    status: Literal["ok"]
    version: str


def create_app(config: AppConfig) -> FastAPI:
    """Construit l'application web à partir de la configuration."""
    app = FastAPI(title="energiezh", version=__version__)
    app.state.config = config

    @app.get("/health", response_model=HealthResponse, tags=["système"])
    def health() -> HealthResponse:
        """Indique que le service tourne (utilisé par Docker et le script de déploiement)."""
        return HealthResponse(status="ok", version=__version__)

    return app

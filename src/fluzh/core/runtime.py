"""Exécution des sources et alimentation de l'état en direct."""

import asyncio
import logging
from collections.abc import Sequence
from typing import Protocol

from fluzh.core.advisor import CoverAdvisor
from fluzh.core.bus import EventBus
from fluzh.core.covers import CoverService
from fluzh.core.forecast import ProductionForecastService
from fluzh.core.live import LiveState
from fluzh.ports.source import Source

log = logging.getLogger(__name__)


class Service(Protocol):
    """Tâche de fond (ex. enregistreur) ; doit gérer elle-même son arrêt (annulation)."""

    name: str

    async def run(self) -> None: ...


class Runtime:
    """Relie les sources au bus, et le bus à l'état en direct ; exécute les services."""

    def __init__(
        self,
        sources: Sequence[Source],
        live: LiveState,
        bus: EventBus | None = None,
        services: Sequence[Service] = (),
        covers: CoverService | None = None,
        advisor: CoverAdvisor | None = None,
        forecast: ProductionForecastService | None = None,
    ) -> None:
        self.bus = bus or EventBus()
        self.live = live
        self.sources = list(sources)
        self.services = list(services)
        self.covers = covers  # volets (spec 007), None s'ils ne sont pas configurés
        self.advisor = advisor  # mode conseil (spec 009), None sans coordonnées
        self.forecast = forecast  # prévisions de production (spec 010), None sans coordonnées
        if covers is not None:
            self.services.append(covers)
        self._tasks: list[asyncio.Task[None]] = []
        self.bus.add_listener(live.apply)

    async def start(self) -> None:
        for service in self.services:
            log.info("Démarrage du service %s", service.name)
            self._tasks.append(asyncio.create_task(service.run(), name=service.name))
        for source in self.sources:
            log.info("Démarrage de la source %s", source.name)
            self._tasks.append(asyncio.create_task(source.run(self.bus), name=source.name))

    async def stop(self) -> None:
        # Sources d'abord (plus de nouvelles mesures), puis services (écriture finale).
        for task in reversed(self._tasks):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._tasks.clear()

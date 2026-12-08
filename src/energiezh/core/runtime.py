"""Exécution des sources et alimentation de l'état en direct."""

import asyncio
import logging
from collections.abc import Sequence
from typing import Protocol

from energiezh.core.bus import EventBus
from energiezh.core.live import LiveState
from energiezh.ports.source import Source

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
    ) -> None:
        self.bus = bus or EventBus()
        self.live = live
        self.sources = list(sources)
        self.services = list(services)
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

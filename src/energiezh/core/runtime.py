"""Exécution des sources et alimentation de l'état en direct."""

import asyncio
import logging
from collections.abc import Sequence

from energiezh.core.bus import EventBus
from energiezh.core.live import LiveState
from energiezh.ports.source import Source

log = logging.getLogger(__name__)


class Runtime:
    """Relie les sources au bus, et le bus à l'état en direct."""

    def __init__(self, sources: Sequence[Source], live: LiveState, bus: EventBus | None = None):
        self.bus = bus or EventBus()
        self.live = live
        self.sources = list(sources)
        self._tasks: list[asyncio.Task[None]] = []
        self.bus.add_listener(live.apply)

    async def start(self) -> None:
        for source in self.sources:
            log.info("Démarrage de la source %s", source.name)
            self._tasks.append(asyncio.create_task(source.run(self.bus), name=source.name))

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

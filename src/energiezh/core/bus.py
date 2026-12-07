"""Bus d'événements asynchrone en mémoire (publication / abonnement)."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager

from energiezh.domain.events import Event

log = logging.getLogger(__name__)


class EventBus:
    """Diffuse chaque événement publié à tous les abonnés.

    Chaque abonné a sa propre file bornée : un abonné lent perd ses événements les
    plus anciens, mais ne bloque jamais les sources ni les autres abonnés.
    """

    def __init__(self, queue_size: int = 1000) -> None:
        self._queue_size = queue_size
        self._queues: set[asyncio.Queue[Event]] = set()
        self._listeners: list[Callable[[Event], None]] = []

    @property
    def subscriber_count(self) -> int:
        return len(self._queues)

    def add_listener(self, listener: Callable[[Event], None]) -> None:
        """Abonné synchrone, appelé immédiatement à chaque publication (ex. état en direct)."""
        self._listeners.append(listener)

    def publish(self, event: Event) -> None:
        for listener in self._listeners:
            try:
                listener(event)
            except Exception:
                log.exception("Erreur dans un abonné du bus")
        for queue in self._queues:
            if queue.full():
                queue.get_nowait()
                log.debug("Abonné lent : événement le plus ancien abandonné")
            queue.put_nowait(event)

    @contextmanager
    def subscribe(self) -> Iterator["asyncio.Queue[Event]"]:
        """Abonnement : ``with bus.subscribe() as queue: event = await queue.get()``."""
        queue: asyncio.Queue[Event] = asyncio.Queue(self._queue_size)
        self._queues.add(queue)
        try:
            yield queue
        finally:
            self._queues.discard(queue)

    async def events(self) -> AsyncIterator[Event]:
        """Itère sur les événements (abonnement pour toute la durée de l'itération)."""
        with self.subscribe() as queue:
            while True:
                yield await queue.get()

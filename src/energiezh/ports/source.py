"""Port « source de données »."""

from typing import Protocol

from energiezh.domain.events import Event


class Publisher(Protocol):
    """Ce qui reçoit les événements d'une source (en pratique : le bus)."""

    def publish(self, event: Event) -> None: ...


class Source(Protocol):
    """Une source publie des ``Measurement`` / ``SourceStatus``.

    ``run`` tourne jusqu'à annulation et gère elle-même ses erreurs et reconnexions :
    elle ne doit jamais lever d'exception (sauf ``CancelledError``).
    """

    name: str

    async def run(self, publisher: Publisher) -> None: ...

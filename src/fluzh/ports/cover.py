"""Port « volets roulants » (spec 007, VLX-01)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Protocol

from fluzh.domain.cover import CoverState

log = logging.getLogger(__name__)


class CoverUnavailableError(Exception):
    """Commande ou lecture impossible pour l'instant (hub injoignable, radio, délai)."""


async def with_retries[T](
    action: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    delay_s: float = 2.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Exécute ``action`` ; en cas d'échec passager, recommence (VLX-04)."""
    for attempt in range(1, attempts + 1):
        try:
            return await action()
        except CoverUnavailableError as exc:
            if attempt == attempts:
                raise
            log.info("Volets : essai %d/%d échoué (%s), nouvel essai", attempt, attempts, exc)
            await sleep(delay_s)
    raise AssertionError("inatteignable")  # pragma: no cover


class CoverDriver(Protocol):
    """Ce qui parle vraiment aux volets : le hub Velux en HomeKit, ou le simulateur."""

    name: str

    def covers(self) -> list[CoverState]:
        """Volets connus, dans l'ordre d'affichage (vide tant que le hub n'a pas répondu)."""
        ...

    async def run(self, on_change: Callable[[CoverState], None]) -> None:
        """Se connecte, suit les volets et appelle ``on_change`` à chaque changement.

        Tourne jusqu'à annulation, se reconnecte seul et ne lève jamais d'exception
        (sauf ``CancelledError``).
        """
        ...

    async def set_position(self, cover_id: str, position: int) -> None:
        """Envoie une seule fois la position voulue (0 à 100).

        Raises:
            KeyError: volet inconnu.
            CoverUnavailableError: le hub n'a pas pris la commande.
        """
        ...

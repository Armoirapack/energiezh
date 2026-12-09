"""Pilotage manuel des volets (spec 007) : nouvelles tentatives, journal, diffusion."""

import asyncio
import logging

from fluzh.core.bus import EventBus
from fluzh.domain.clock import Clock, utcnow
from fluzh.domain.cover import CoverChanged, CoverState
from fluzh.ports.cover import CoverDriver, CoverUnavailableError, with_retries

log = logging.getLogger(__name__)


class UnknownCoverError(KeyError):
    """Aucun volet ne porte cet identifiant."""


class CoverService:
    """Service de fond : suit les volets et exécute les commandes des personnes.

    En 0.8.0, Fluzh ne bouge jamais un volet de lui-même (VLX-10) : seules les
    méthodes ``set_position`` et ``close_all``, appelées par l'API, déplacent un volet.
    """

    name = "volets"

    def __init__(
        self,
        driver: CoverDriver,
        bus: EventBus,
        *,
        attempts: int = 3,
        retry_delay_s: float = 2.0,
        clock: Clock = utcnow,
    ) -> None:
        self.driver = driver
        self._bus = bus
        self._attempts = attempts
        self._delay = retry_delay_s
        self._clock = clock

    async def run(self) -> None:
        await self.driver.run(self._on_change)

    def _on_change(self, state: CoverState) -> None:
        self._bus.publish(CoverChanged(self._clock(), state))

    def covers(self) -> list[CoverState]:
        return self.driver.covers()

    def get(self, cover_id: str) -> CoverState:
        for state in self.driver.covers():
            if state.id == cover_id:
                return state
        raise UnknownCoverError(cover_id)

    async def set_position(self, cover_id: str, position: int, who: str) -> None:
        """Demande une position (VLX-05), avec nouvelles tentatives (VLX-04).

        Raises:
            UnknownCoverError: volet inconnu.
            ValueError: position hors de 0 à 100.
            CoverUnavailableError: le hub n'a pas pris la commande après 3 essais.
        """
        if not 0 <= position <= 100:
            raise ValueError(f"position hors de 0 à 100 : {position}")
        state = self.get(cover_id)
        log.info("Volet « %s » : %d %% demandé par %s", state.name, position, who)
        if state.available and state.target == position:
            log.debug("Volet « %s » : déjà demandé, rien n'est renvoyé au hub", state.name)
            return
        try:
            await with_retries(
                lambda: self.driver.set_position(cover_id, position),
                attempts=self._attempts,
                delay_s=self._delay,
            )
        except CoverUnavailableError as exc:
            log.warning("Volet « %s » : commande non prise par le hub (%s)", state.name, exc)
            raise

    async def close_all(self, who: str) -> list[str]:
        """Ferme tous les volets ; renvoie les noms de ceux que le hub n'a pas pris."""
        log.info("Tous les volets : fermeture demandée par %s", who)
        states = self.driver.covers()
        results = await asyncio.gather(
            *(self.set_position(s.id, 0, who) for s in states), return_exceptions=True
        )
        failed = [s.name for s, r in zip(states, results, strict=True) if r is not None]
        for r in results:
            if r is not None and not isinstance(r, CoverUnavailableError):
                raise r
        return failed

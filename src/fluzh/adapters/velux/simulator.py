"""Simulateur de volets (VLX-07) : développement et tests sans matériel ni réseau."""

import asyncio
from collections.abc import Callable
from dataclasses import replace

from fluzh.domain.cover import CoverMotion, CoverState
from fluzh.ports.cover import CoverUnavailableError

SIM_PREFIX = "SIM-"


class SimulatedCovers:
    """Volets fictifs : une course complète (0 à 100 %) dure ``travel_s`` secondes.

    ``fail_next(n)`` fait échouer les ``n`` prochaines commandes, comme un raté radio.
    """

    name = "simulateur de volets"

    def __init__(
        self,
        names: dict[str, str] | None = None,
        *,
        count: int = 8,
        travel_s: float = 30.0,
        tick_s: float = 0.5,
    ) -> None:
        names = names or {}
        self._names = list(names)
        self._states = {
            cid: CoverState(cid, names.get(cid, f"Volet simulé {n}"), 0, 0)
            for n in range(1, count + 1)
            for cid in [f"{SIM_PREFIX}{n}"]
        }
        self._exact = {cid: 0.0 for cid in self._states}
        self._speed = 100.0 / travel_s  # % par seconde
        self._tick = tick_s
        self._failures = 0
        self._on_change: Callable[[CoverState], None] = lambda _: None

    def covers(self) -> list[CoverState]:
        """Volets nommés dans la configuration d'abord, dans son ordre (VLX-03)."""
        order = {cid: i for i, cid in enumerate(self._names)}
        return sorted(self._states.values(), key=lambda c: order.get(c.id, len(order)))

    def fail_next(self, count: int) -> None:
        self._failures = count

    async def set_position(self, cover_id: str, position: int) -> None:
        state = self._states[cover_id]
        if self._failures:
            self._failures -= 1
            raise CoverUnavailableError("raté radio simulé")
        self._update(replace(state, target=position))

    def _update(self, state: CoverState) -> None:
        current = state.position or 0
        target = state.target if state.target is not None else current
        motion = (
            CoverMotion.STOPPED
            if target == current
            else CoverMotion.OPENING
            if target > current
            else CoverMotion.CLOSING
        )
        state = replace(state, motion=motion)
        if state != self._states[state.id]:
            self._states[state.id] = state
            self._on_change(state)

    def step(self, elapsed_s: float) -> None:
        """Fait avancer les volets en mouvement de ``elapsed_s`` secondes."""
        for cid, state in list(self._states.items()):
            if state.target is None or state.position == state.target:
                continue
            exact = self._exact[cid]
            delta = self._speed * elapsed_s
            exact = (
                min(exact + delta, state.target)
                if state.target > exact
                else max(exact - delta, state.target)
            )
            self._exact[cid] = exact
            self._update(replace(state, position=round(exact)))

    async def run(self, on_change: Callable[[CoverState], None]) -> None:
        self._on_change = on_change
        for state in self._states.values():
            on_change(state)
        while True:
            await asyncio.sleep(self._tick)
            self.step(self._tick)

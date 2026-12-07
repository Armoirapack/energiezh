"""Simulateur de compteur Linky : produit de vraies trames TIC en mode standard (LNK-05).

Les trames passent par le même décodage que le port série : tout le reste de
l'application fonctionne à l'identique, sans matériel.
"""

import asyncio
import math
import random
from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from energiezh.adapters.tic.handler import TicStreamHandler
from energiezh.adapters.tic.protocol import TicGroup, TicMode, encode_frame
from energiezh.domain.clock import Clock, utcnow
from energiezh.ports.source import Publisher

PARIS = ZoneInfo("Europe/Paris")


class Scenario(StrEnum):
    NUIT = "nuit"  # soutirage modéré, pas d'injection
    JOUR = "jour"  # autoconsommation : faible soutirage
    INJECTION = "injection"  # surplus solaire injecté
    CYCLE = "cycle"  # alterne soutirage / injection sur une minute (démo)


class TicSimulator:
    """Génère des trames TIC cohérentes (puissances et index qui progressent)."""

    CYCLE_PERIOD_S = 60.0

    def __init__(self, scenario: Scenario, rng: random.Random | None = None) -> None:
        self.scenario = scenario
        self._rng = rng or random.Random()
        self.east_wh = 12_345_678.0
        self.eait_wh = 2_345_678.0
        self._t = 0.0

    def _net_power(self) -> float:
        """Puissance nette en VA : positive = soutirage, négative = injection."""
        noise = self._rng.gauss(0, 60)
        match self.scenario:
            case Scenario.NUIT:
                return 450 + noise
            case Scenario.JOUR:
                return 200 + noise
            case Scenario.INJECTION:
                return -900 + noise
            case Scenario.CYCLE:
                return 150 + 1050 * math.sin(2 * math.pi * self._t / self.CYCLE_PERIOD_S) + noise

    def next_frame(self, now: datetime, elapsed_s: float) -> bytes:
        self._t += elapsed_s
        net = self._net_power()
        sinsts = max(round(net), 0)
        sinsti = max(round(-net), 0)
        self.east_wh += sinsts * elapsed_s / 3600
        self.eait_wh += sinsti * elapsed_s / 3600
        urms = round(230 + self._rng.gauss(0, 1.5))
        irms = round(max(sinsts, sinsti) / urms)
        local = now.astimezone(PARIS)
        season = "E" if local.dst() else "H"
        groups = [
            TicGroup("ADSC", "000000000000"),
            TicGroup("VTIC", "02"),
            TicGroup("DATE", "", f"{season}{local:%y%m%d%H%M%S}"),
            TicGroup("NGTF", "      BASE      "),
            TicGroup("LTARF", "      BASE      "),
            TicGroup("EAST", f"{int(self.east_wh):09d}"),
            TicGroup("EAIT", f"{int(self.eait_wh):09d}"),
            TicGroup("IRMS1", f"{irms:03d}"),
            TicGroup("URMS1", f"{urms:03d}"),
            TicGroup("PREF", "09"),
            TicGroup("SINSTS", f"{sinsts:05d}"),
            TicGroup("SINSTI", f"{sinsti:05d}"),
        ]
        return encode_frame(groups, TicMode.STANDARD)


class TicSimulatorSource:
    def __init__(
        self,
        scenario: Scenario,
        *,
        name: str = "linky",
        interval_s: float = 2.0,
        rng: random.Random | None = None,
        clock: Clock = utcnow,
    ) -> None:
        self.name = name
        self._simulator = TicSimulator(scenario, rng)
        self._interval_s = interval_s
        self._clock = clock

    async def run(self, publisher: Publisher) -> None:
        handler = TicStreamHandler(self.name, publisher, self._clock)
        detail = f"SIMULATEUR (scénario {self._simulator.scenario.value})"
        while True:
            frame = self._simulator.next_frame(self._clock(), self._interval_s)
            handler.feed(frame, ok_detail=detail)
            await asyncio.sleep(self._interval_s)

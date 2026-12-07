"""Source onduleur Deye : interrogation périodique en local (Solarman V5, TCP 8899)."""

import asyncio
import logging
from collections.abc import Sequence
from typing import Protocol

from pysolarmanv5 import PySolarmanV5

from energiezh.adapters.deye.registers import BLOCKS, decode
from energiezh.domain import metrics as m
from energiezh.domain.clock import Clock, utcnow
from energiezh.domain.events import SourceState, SourceStatus
from energiezh.domain.measurement import Measurement, Unit
from energiezh.ports.source import Publisher

log = logging.getLogger(__name__)


class RegisterReader(Protocol):
    """Lit des blocs de registres (appel bloquant, exécuté dans un thread)."""

    def read_blocks(self, blocks: Sequence[tuple[int, int]]) -> dict[int, int]: ...


class SolarmanReader:
    """Lecture via le module WiFi Solarman. Une connexion par interrogation :
    le module supporte mal les connexions longues."""

    def __init__(self, host: str, logger_serial: int, port: int = 8899, timeout_s: float = 10):
        self._host = host
        self._serial = logger_serial
        self._port = port
        self._timeout_s = timeout_s

    def read_blocks(
        self, blocks: Sequence[tuple[int, int]]
    ) -> dict[int, int]:  # pragma: no cover - matériel
        client = PySolarmanV5(
            self._host,
            self._serial,
            port=self._port,
            mb_slave_id=1,
            socket_timeout=self._timeout_s,
        )
        try:
            regs: dict[int, int] = {}
            for start, count in blocks:
                values = client.read_holding_registers(start, count)
                regs.update({start + i: int(v) for i, v in enumerate(values)})
            return regs
        finally:
            client.disconnect()


class DeyeSource:
    """Interroge l'onduleur à intervalle fixe.

    Onduleur injoignable (la nuit, il s'éteint avec son module WiFi) : état « veille »
    et production publiée à 0 W, sans inonder les journaux (DEY-02).
    """

    def __init__(
        self,
        reader: RegisterReader,
        *,
        name: str = "deye",
        poll_interval_s: float = 60.0,
        clock: Clock = utcnow,
    ) -> None:
        self.name = name
        self._reader = reader
        self._poll_interval_s = poll_interval_s
        self._clock = clock
        self._state: SourceState | None = None

    def _set_state(self, publisher: Publisher, state: SourceState, detail: str = "") -> None:
        if state is self._state:
            return
        self._state = state
        log.info("Source %s : %s %s", self.name, state.value, detail)
        publisher.publish(SourceStatus(self._clock(), self.name, state, detail))

    async def poll_once(self, publisher: Publisher) -> None:
        try:
            regs = await asyncio.to_thread(self._reader.read_blocks, BLOCKS)
        except Exception as exc:  # frontière matérielle : toute erreur = onduleur injoignable
            log.debug("Onduleur injoignable : %r", exc)
            self._set_state(publisher, SourceState.STANDBY, "injoignable (éteint la nuit ?)")
            publisher.publish(Measurement(self._clock(), self.name, m.POWER_AC, 0.0, Unit.WATT))
            return
        try:
            measurements = decode(regs, self._clock(), self.name)
        except KeyError as exc:
            self._set_state(publisher, SourceState.ERROR, f"registre manquant {exc}")
            return
        self._set_state(publisher, SourceState.OK)
        for measurement in measurements:
            publisher.publish(measurement)

    async def run(self, publisher: Publisher) -> None:
        while True:
            await self.poll_once(publisher)
            await asyncio.sleep(self._poll_interval_s)

"""Source Linky : lecture de la TIC sur un port série (clé USB TIC)."""

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from typing import Protocol

import serial

from energiezh.adapters.tic.handler import TicStreamHandler
from energiezh.adapters.tic.protocol import BAUDRATE, TicMode
from energiezh.domain.clock import Clock, utcnow
from energiezh.domain.events import SourceState
from energiezh.ports.source import Publisher

log = logging.getLogger(__name__)


class SerialPort(Protocol):
    def read(self, size: int = 1) -> bytes: ...
    def close(self) -> None: ...


type PortOpener = Callable[[], SerialPort]
type ModeOpener = Callable[[TicMode], SerialPort]

# Ouverture : délai avant vidage du tampon, nombre d'essais, taille de l'échantillon de contrôle.
SETTLE_DELAY_S = 0.3
OPEN_ATTEMPTS = 3
PROBE_BYTES = 32


def serial_opener(device: str, mode: TicMode) -> PortOpener:
    """Ouvre le port série au format TIC : 7 bits, parité paire, 1 bit de stop.

    Particularité du port PL011 du Raspberry Pi (constatée sur Pi 3 B+ + PiTInfo) :
    après une ouverture à une autre vitesse (ex. 9600 puis 1200 bauds), le
    changement de vitesse n'est parfois pas appliqué et le port ne renvoie que des
    octets nuls. Un flot de zéros n'étant jamais une trame TIC, on rouvre le port
    dans ce cas (jusqu'à ``OPEN_ATTEMPTS`` fois).
    """

    def open_once() -> "serial.Serial":
        port = serial.Serial(
            device,
            baudrate=BAUDRATE[mode],
            bytesize=serial.SEVENBITS,
            parity=serial.PARITY_EVEN,
            stopbits=serial.STOPBITS_ONE,
            timeout=1,
        )
        time.sleep(SETTLE_DELAY_S)
        port.reset_input_buffer()
        return port

    def open_port() -> SerialPort:
        for attempt in range(1, OPEN_ATTEMPTS + 1):
            port = open_once()
            if attempt == OPEN_ATTEMPTS:
                break
            probe = port.read(PROBE_BYTES)
            if not probe or any(probe):
                break
            log.debug("Port série bloqué (octets nuls), réouverture (essai %d)", attempt)
            port.close()
            time.sleep(SETTLE_DELAY_S)
        return port

    return open_port


class TicSerialSource:
    """Lit la TIC en continu.

    - Se reconnecte seule si le port disparaît (LNK-04).
    - Détection du mode (LNK-08) : avec plusieurs modes, si aucune trame n'arrive
      pendant ``no_frame_timeout_s``, essaie le mode suivant. Le passage du compteur
      de « historique » à « standard » par Enedis est ainsi pris en compte sans
      intervention. L'erreur n'est signalée qu'après avoir essayé tous les modes.
    """

    def __init__(
        self,
        opener: ModeOpener,
        modes: Sequence[TicMode] = (TicMode.STANDARD, TicMode.HISTORIQUE),
        *,
        name: str = "linky",
        retry_delay_s: float = 5.0,
        no_frame_timeout_s: float = 10.0,
        clock: Clock = utcnow,
    ) -> None:
        if not modes:
            raise ValueError("au moins un mode TIC est requis")
        self.name = name
        self._opener = opener
        self._modes = tuple(modes)
        self._retry_delay_s = retry_delay_s
        self._no_frame_timeout_s = no_frame_timeout_s
        self._clock = clock

    async def run(self, publisher: Publisher) -> None:
        handler = TicStreamHandler(self.name, publisher, self._clock)
        index = 0  # mode en cours d'essai
        silent = 0  # nombre de modes essayés d'affilée sans recevoir de trame
        while True:
            mode = self._modes[index]
            try:
                port = await asyncio.to_thread(self._opener, mode)
            except OSError as exc:  # serial.SerialException hérite d'OSError
                handler.set_state(SourceState.ERROR, f"port série indisponible ({exc})")
                await asyncio.sleep(self._retry_delay_s)
                continue
            log.info("Port série TIC ouvert (mode %s)", mode.value)
            try:
                received = await self._read_until_silence(port, handler)
            except OSError as exc:
                handler.set_state(SourceState.ERROR, f"lecture interrompue ({exc})")
                await asyncio.sleep(self._retry_delay_s)
                continue
            finally:
                with suppress(OSError):
                    port.close()
            silent = 1 if received else silent + 1
            index = (index + 1) % len(self._modes)
            if silent >= len(self._modes):
                handler.set_state(SourceState.ERROR, "aucune trame reçue (câble TIC ?)")
                await asyncio.sleep(self._retry_delay_s)
            else:
                log.info("Aucune trame en mode %s : essai du mode suivant", mode.value)

    async def _read_until_silence(self, port: SerialPort, handler: TicStreamHandler) -> bool:
        """Lit jusqu'à ``no_frame_timeout_s`` sans trame ; indique si des trames sont arrivées."""
        loop = asyncio.get_running_loop()
        last_frame = loop.time()
        received = False
        while True:
            data = await asyncio.to_thread(port.read, 512)
            if handler.feed(data):
                last_frame = loop.time()
                received = True
            elif loop.time() - last_frame > self._no_frame_timeout_s:
                return received

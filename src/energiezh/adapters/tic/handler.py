"""Traitement commun des octets TIC (port série réel ou simulateur)."""

import logging

from energiezh.adapters.tic.mapping import frame_to_measurements
from energiezh.adapters.tic.protocol import FrameAssembler, TicDecodeError, parse_frame
from energiezh.domain.clock import Clock
from energiezh.domain.events import SourceState, SourceStatus
from energiezh.ports.source import Publisher

log = logging.getLogger(__name__)


class TicStreamHandler:
    """Assemble, décode et publie les trames ; publie les changements d'état de la source."""

    def __init__(self, source: str, publisher: Publisher, clock: Clock) -> None:
        self._source = source
        self._publisher = publisher
        self._clock = clock
        self._assembler = FrameAssembler()
        self.state: SourceState | None = None
        self.detail = ""
        self.frames_ok = 0
        self.frames_invalid = 0
        self.groups_invalid = 0

    def set_state(self, state: SourceState, detail: str = "") -> None:
        if state is self.state and detail == self.detail:
            return
        self.state = state
        self.detail = detail
        log.log(
            logging.INFO if state is SourceState.OK else logging.WARNING,
            "Source %s : %s %s",
            self._source,
            state.value,
            detail,
        )
        self._publisher.publish(SourceStatus(self._clock(), self._source, state, detail))

    def feed(self, data: bytes, ok_detail: str = "") -> int:
        """Traite des octets reçus ; renvoie le nombre de trames valides décodées."""
        decoded = 0
        for payload in self._assembler.feed(data):
            try:
                frame = parse_frame(payload)
            except TicDecodeError:
                self.frames_invalid += 1
                continue
            self.frames_ok += 1
            self.groups_invalid += frame.invalid_groups
            decoded += 1
            self.set_state(SourceState.OK, ok_detail or f"mode {frame.mode.value}")
            for measurement in frame_to_measurements(frame, self._clock(), self._source):
                self._publisher.publish(measurement)
        return decoded

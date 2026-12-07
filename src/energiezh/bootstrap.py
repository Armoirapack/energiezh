"""Assemblage de l'application à partir de la configuration (seul module qui connaît
tous les adaptateurs)."""

from datetime import timedelta

from energiezh.adapters.deye.source import DeyeSource, SolarmanReader
from energiezh.adapters.tic.protocol import TicMode
from energiezh.adapters.tic.serial_source import TicSerialSource, serial_opener
from energiezh.adapters.tic.simulator import Scenario, TicSimulatorSource
from energiezh.core.config import AppConfig
from energiezh.core.live import LiveState
from energiezh.core.runtime import Runtime
from energiezh.ports.source import Source

LINKY = "linky"
DEYE = "deye"


def build_sources(config: AppConfig) -> list[Source]:
    sources: list[Source] = []
    if config.linky is not None:
        lk = config.linky
        if lk.source == "serial":
            port = lk.serial_port
            modes = (
                [TicMode.STANDARD, TicMode.HISTORIQUE] if lk.mode == "auto" else [TicMode(lk.mode)]
            )
            sources.append(
                TicSerialSource(lambda mode: serial_opener(port, mode)(), modes, name=LINKY)
            )
        else:
            sources.append(
                TicSimulatorSource(Scenario(lk.scenario), name=LINKY, interval_s=lk.interval_s)
            )
    if config.deye is not None:
        dy = config.deye
        reader = SolarmanReader(dy.host, dy.logger_serial, dy.port, dy.timeout_s)
        sources.append(DeyeSource(reader, name=DEYE, poll_interval_s=dy.poll_interval_s))
    return sources


def build_runtime(config: AppConfig) -> Runtime:
    max_age = {LINKY: timedelta(minutes=2)}  # WEB-04
    if config.deye is not None:
        max_age[DEYE] = max(
            timedelta(minutes=3), timedelta(seconds=3 * config.deye.poll_interval_s)
        )
    live = LiveState(max_age=max_age, linky_source=LINKY, production_source=DEYE)
    return Runtime(build_sources(config), live)

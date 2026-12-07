from datetime import timedelta

from energiezh.adapters.deye.source import DeyeSource
from energiezh.adapters.tic.serial_source import TicSerialSource
from energiezh.adapters.tic.simulator import TicSimulatorSource
from energiezh.bootstrap import build_runtime, build_sources
from energiezh.core.config import AppConfig, DeyeConfig, LinkyConfig

DEYE = DeyeConfig(host="192.0.2.10", logger_serial=1234567890, poll_interval_s=120)


def test_aucune_source_par_defaut() -> None:
    assert build_sources(AppConfig()) == []


def test_simulateur_et_deye() -> None:
    sources = build_sources(AppConfig(linky=LinkyConfig(), deye=DEYE))
    assert [type(s) for s in sources] == [TicSimulatorSource, DeyeSource]
    assert [s.name for s in sources] == ["linky", "deye"]


def test_linky_serie() -> None:
    sources = build_sources(AppConfig(linky=LinkyConfig(source="serial")))
    assert isinstance(sources[0], TicSerialSource)


def test_peremption_deye_adaptee_a_l_intervalle() -> None:
    runtime = build_runtime(AppConfig(deye=DEYE))
    assert runtime.live.max_age["deye"] == timedelta(seconds=360)
    assert runtime.live.max_age["linky"] == timedelta(minutes=2)

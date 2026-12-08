from datetime import timedelta
from pathlib import Path

import pytest

from energiezh.adapters.deye.source import DeyeSource
from energiezh.adapters.tic.serial_source import TicSerialSource
from energiezh.adapters.tic.simulator import TicSimulatorSource
from energiezh.bootstrap import (
    ENV_DATA_DIR,
    backup_dir,
    build_runtime,
    build_sources,
    storage_path,
)
from energiezh.core.config import AppConfig, DeyeConfig, LinkyConfig, StorageConfig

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
    runtime, _ = build_runtime(AppConfig(deye=DEYE, storage=StorageConfig(enabled=False)))
    assert runtime.live.max_age["deye"] == timedelta(seconds=360)
    assert runtime.live.max_age["linky"] == timedelta(minutes=2)


def test_historique_active_par_defaut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_DATA_DIR, str(tmp_path))
    config = AppConfig()
    assert storage_path(config) == tmp_path / "energiezh.sqlite"
    runtime, history = build_runtime(config)
    assert history is not None
    assert [s.name for s in runtime.services] == ["historique", "sauvegarde"]
    assert (tmp_path / "energiezh.sqlite").exists()
    assert backup_dir(config) == tmp_path / "backups"


def test_chemin_explicite(tmp_path: Path) -> None:
    config = AppConfig(storage=StorageConfig(path=tmp_path / "x.sqlite"))
    assert storage_path(config) == tmp_path / "x.sqlite"
    assert backup_dir(config) == tmp_path / "backups"
    other = AppConfig(storage=StorageConfig(backup_dir=tmp_path / "ailleurs"))
    assert backup_dir(other) == tmp_path / "ailleurs"


def test_sauvegarde_desactivable(tmp_path: Path) -> None:
    config = AppConfig(storage=StorageConfig(path=tmp_path / "x.sqlite", backup_enabled=False))
    runtime, _ = build_runtime(config)
    assert [s.name for s in runtime.services] == ["historique"]


def test_historique_desactive() -> None:
    runtime, history = build_runtime(AppConfig(storage=StorageConfig(enabled=False)))
    assert history is None
    assert list(runtime.services) == []

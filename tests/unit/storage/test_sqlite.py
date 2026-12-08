"""Stockage SQLite de l'historique."""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from energiezh.adapters.storage.sqlite import SCHEMA_VERSION, SqliteHistoryStore
from energiezh.ports.store import Reading, Sample, SamplePoint

T0 = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


def sample(minute: int, avg: float, low: float, high: float, n: int) -> Sample:
    return Sample(T0 + timedelta(minutes=minute), "linky", "power_import", avg, low, high, n, "VA")


def reading(minutes: int, value: float) -> Reading:
    return Reading(T0 + timedelta(minutes=minutes), "linky", "energy_import_total", value, "Wh")


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteHistoryStore]:
    s = SqliteHistoryStore(tmp_path / "sous-dossier" / "h.sqlite")
    yield s
    s.close()


def test_schema_cree_et_versionne(tmp_path: Path) -> None:
    path = tmp_path / "h.sqlite"
    SqliteHistoryStore(path).close()
    store = SqliteHistoryStore(path)  # réouverture : pas de nouvelle migration
    assert store.schema_version == SCHEMA_VERSION
    store.close()


def test_base_plus_recente_refusee(tmp_path: Path) -> None:
    path = tmp_path / "h.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError, match="plus récente"):
        SqliteHistoryStore(path)


@pytest.mark.spec("HIS-01")
def test_minute_deja_presente_fusionnee(store: SqliteHistoryStore) -> None:
    store.write([sample(0, 100, 50, 150, 3)], [])
    store.write([sample(0, 200, 180, 300, 1)], [])  # ex. reprise après redémarrage
    assert store.samples("linky", "power_import", T0, T0 + timedelta(minutes=1), 60) == [
        SamplePoint(T0, 125.0, 50.0, 300.0)
    ]


@pytest.mark.spec("API-02")
def test_regroupement_par_pas(store: SqliteHistoryStore) -> None:
    store.write([sample(i, float(i), float(i), float(i), 1) for i in range(10)], [])
    points = store.samples("linky", "power_import", T0, T0 + timedelta(minutes=10), 300)
    assert points == [
        SamplePoint(T0, 2.0, 0.0, 4.0),
        SamplePoint(T0 + timedelta(minutes=5), 7.0, 5.0, 9.0),
    ]
    # fin exclue, autre métrique ignorée
    assert store.samples("linky", "power_import", T0, T0, 60) == []
    assert store.samples("linky", "power_export", T0, T0 + timedelta(hours=1), 60) == []


def test_releves(store: SqliteHistoryStore) -> None:
    store.write([], [reading(0, 1000), reading(15, 1100), reading(30, 1250)])
    at = store.reading_at_or_before("linky", "energy_import_total", T0 + timedelta(minutes=20))
    assert at == reading(15, 1100)
    assert store.reading_at_or_before("linky", "energy_import_total", T0 - timedelta(1)) is None
    first = store.first_reading_between(
        "linky", "energy_import_total", T0 + timedelta(minutes=1), T0 + timedelta(hours=1)
    )
    assert first == reading(15, 1100)


@pytest.mark.spec("HIS-05")
def test_purge_des_minutes_seulement(store: SqliteHistoryStore) -> None:
    store.write([sample(0, 1, 1, 1, 1), sample(5, 1, 1, 1, 1)], [reading(0, 1000)])
    assert store.purge_samples_before(T0 + timedelta(minutes=3)) == 1
    end = T0 + timedelta(hours=1)
    assert [p.ts for p in store.samples("linky", "power_import", T0, end, 60)] == [
        T0 + timedelta(minutes=5)
    ]
    assert store.reading_at_or_before("linky", "energy_import_total", end) is not None


def test_en_memoire() -> None:
    store = SqliteHistoryStore(":memory:")
    store.write([], [reading(0, 1)])
    assert store.reading_at_or_before("linky", "energy_import_total", T0) == reading(0, 1)
    store.close()

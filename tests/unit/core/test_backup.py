"""Sauvegarde nocturne de l'historique (HIS-07)."""

import asyncio
import gzip
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from energiezh.adapters.storage.sqlite import SqliteHistoryStore
from energiezh.core.backup import BackupService
from energiezh.ports.store import Reading

PARIS = ZoneInfo("Europe/Paris")


def reading(value: float) -> Reading:
    return Reading(
        datetime(2026, 12, 8, 10, tzinfo=UTC), "linky", "energy_import_total", value, "Wh"
    )


@pytest.fixture
def store(tmp_path: Path) -> SqliteHistoryStore:
    s = SqliteHistoryStore(tmp_path / "energiezh.sqlite")
    s.write([], [reading(1234)])
    return s


def restore(archive: Path, tmp_path: Path) -> sqlite3.Connection:
    db = tmp_path / "restauree.sqlite"
    db.write_bytes(gzip.decompress(archive.read_bytes()))
    return sqlite3.connect(db)


@pytest.mark.spec("HIS-07")
def test_copie_compressee_et_restaurable(store: SqliteHistoryStore, tmp_path: Path) -> None:
    service = BackupService(store, tmp_path / "backups", PARIS)
    # 23 h 30 UTC le 7 = 0 h 30 le 8 à Paris : le nom porte la date locale
    path = service.backup_now(datetime(2026, 12, 7, 23, 30, tzinfo=UTC))
    assert path.name == "energiezh-2026-12-08.sqlite.gz"
    conn = restore(path, tmp_path)
    assert conn.execute("SELECT value FROM readings").fetchall() == [(1234.0,)]
    assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert [p.name for p in (tmp_path / "backups").iterdir()] == [path.name]  # pas de reste


@pytest.mark.spec("HIS-07")
def test_seules_les_plus_recentes_sont_gardees(store: SqliteHistoryStore, tmp_path: Path) -> None:
    service = BackupService(store, tmp_path / "backups", PARIS, keep=2)
    start = datetime(2026, 12, 1, 3, tzinfo=UTC)
    for day in range(4):
        service.backup_now(start + timedelta(days=day))
    assert [p.name for p in service.backups()] == [
        "energiezh-2026-12-03.sqlite.gz",
        "energiezh-2026-12-04.sqlite.gz",
    ]


def test_base_en_memoire(tmp_path: Path) -> None:
    store = SqliteHistoryStore(":memory:")
    store.write([], [reading(5)])
    path = BackupService(store, tmp_path, PARIS).backup_now(datetime(2026, 12, 8, tzinfo=UTC))
    assert restore(path, tmp_path).execute("SELECT value FROM readings").fetchone() == (5.0,)


@pytest.mark.spec("HIS-07")
def test_enregistrement_pendant_la_copie(store: SqliteHistoryStore, tmp_path: Path) -> None:
    """La copie passe par une connexion à part : la base reste accessible en écriture."""
    service = BackupService(store, tmp_path / "backups", PARIS)
    service.backup_now(datetime(2026, 12, 8, tzinfo=UTC))
    store.write([], [reading(2000)])
    assert store.reading_at_or_before(
        "linky", "energy_import_total", datetime(2026, 12, 9, tzinfo=UTC)
    ) == reading(2000)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 8, 1, 0, tzinfo=UTC), datetime(2026, 12, 8, 3, 15, tzinfo=PARIS)),
        (datetime(2026, 12, 8, 2, 15, tzinfo=UTC), datetime(2026, 12, 9, 3, 15, tzinfo=PARIS)),
        # nuit du passage à l'heure d'été : 3 h 15 existe toujours (2 h → 3 h)
        (datetime(2026, 3, 28, 12, tzinfo=UTC), datetime(2026, 3, 29, 3, 15, tzinfo=PARIS)),
    ],
)
def test_prochain_passage(store: SqliteHistoryStore, now: datetime, expected: datetime) -> None:
    assert BackupService(store, Path("x"), PARIS).next_run(now) == expected


class FailingStore:
    def backup(self, dest: Path) -> None:
        raise OSError("disque plein")


async def test_boucle_journalise_les_erreurs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    calls: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(delay: float) -> None:
        calls.append(delay)
        if len(calls) > 1:
            await real_sleep(3600)

    monkeypatch.setattr("energiezh.core.backup.asyncio.sleep", fake_sleep)
    now = datetime(2026, 12, 8, 2, 14, tzinfo=UTC)  # 3 h 14 à Paris
    service = BackupService(FailingStore(), tmp_path, PARIS, clock=lambda: now)
    with caplog.at_level(logging.ERROR):
        task = asyncio.create_task(service.run())
        while len(calls) < 2:
            await real_sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert calls[0] == 60.0
    assert "Sauvegarde impossible" in caplog.text
    assert list(tmp_path.iterdir()) == []


async def test_boucle_ecrit_la_sauvegarde(
    store: SqliteHistoryStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_sleep = asyncio.sleep
    done = asyncio.Event()

    async def fake_sleep(delay: float) -> None:
        if done.is_set():
            await real_sleep(3600)
        done.set()

    monkeypatch.setattr("energiezh.core.backup.asyncio.sleep", fake_sleep)
    service = BackupService(
        store, tmp_path / "b", PARIS, clock=lambda: datetime(2026, 12, 8, 3, tzinfo=UTC)
    )
    task = asyncio.create_task(service.run())
    for _ in range(300):
        if service.backups():
            break
        await real_sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [p.name for p in service.backups()] == ["energiezh-2026-12-08.sqlite.gz"]

"""Historique en SQLite (un fichier, adapté au Raspberry Pi)."""

import sqlite3
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from fluzh.ports.store import Reading, Sample, SamplePoint

SCHEMA_VERSION = 1
_SCHEMA_V1 = """
CREATE TABLE metrics (
    source TEXT NOT NULL, metric TEXT NOT NULL, unit TEXT NOT NULL,
    PRIMARY KEY (source, metric)
) WITHOUT ROWID;
CREATE TABLE samples (
    source TEXT NOT NULL, metric TEXT NOT NULL, ts INTEGER NOT NULL,
    avg REAL NOT NULL, min REAL NOT NULL, max REAL NOT NULL, n INTEGER NOT NULL,
    PRIMARY KEY (source, metric, ts)
) WITHOUT ROWID;
CREATE INDEX samples_ts ON samples (ts);
CREATE TABLE readings (
    source TEXT NOT NULL, metric TEXT NOT NULL, ts INTEGER NOT NULL, value REAL NOT NULL,
    PRIMARY KEY (source, metric, ts)
) WITHOUT ROWID;
"""

_UPSERT_SAMPLE = """
INSERT INTO samples (source, metric, ts, avg, min, max, n) VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (source, metric, ts) DO UPDATE SET
    avg = (samples.avg * samples.n + excluded.avg * excluded.n) / (samples.n + excluded.n),
    min = MIN(samples.min, excluded.min),
    max = MAX(samples.max, excluded.max),
    n = samples.n + excluded.n
"""


def _epoch(ts: datetime) -> int:
    return int(ts.timestamp())


def _dt(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, UTC)


class SqliteHistoryStore:
    """Implémente ``HistoryStore``. Utilisable depuis plusieurs threads (verrou interne)."""

    def __init__(self, path: Path | str) -> None:
        self._path = None if str(path) == ":memory:" else Path(path)
        if self._path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._migrate()

    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"Base plus récente ({version}) que le logiciel ({SCHEMA_VERSION})")
        if version < 1:
            with self._conn:
                self._conn.executescript(_SCHEMA_V1)
                self._conn.execute("PRAGMA user_version = 1")

    @property
    def schema_version(self) -> int:
        with self._lock:
            version: int = self._conn.execute("PRAGMA user_version").fetchone()[0]
        return version

    def write(self, samples: Sequence[Sample], readings: Sequence[Reading]) -> None:
        units = {(s.source, s.metric, s.unit) for s in samples}
        units |= {(r.source, r.metric, r.unit) for r in readings}
        with self._lock, self._conn:
            self._conn.executemany("INSERT OR REPLACE INTO metrics VALUES (?, ?, ?)", sorted(units))
            self._conn.executemany(
                _UPSERT_SAMPLE,
                [(s.source, s.metric, _epoch(s.ts), s.avg, s.min, s.max, s.count) for s in samples],
            )
            self._conn.executemany(
                "INSERT OR REPLACE INTO readings VALUES (?, ?, ?, ?)",
                [(r.source, r.metric, _epoch(r.ts), r.value) for r in readings],
            )

    def _reading(self, query: str, params: tuple[object, ...]) -> Reading | None:
        with self._lock:
            row = self._conn.execute(query, params).fetchone()
        if row is None:
            return None
        source, metric, ts, value, unit = row
        return Reading(_dt(ts), source, metric, value, unit or "")

    _SELECT_READING = """
        SELECT r.source, r.metric, r.ts, r.value, m.unit FROM readings r
        LEFT JOIN metrics m ON m.source = r.source AND m.metric = r.metric
        WHERE r.source = ? AND r.metric = ? AND {condition}
        ORDER BY r.ts {order} LIMIT 1
    """

    def reading_at_or_before(self, source: str, metric: str, ts: datetime) -> Reading | None:
        query = self._SELECT_READING.format(condition="r.ts <= ?", order="DESC")
        return self._reading(query, (source, metric, _epoch(ts)))

    def first_reading_between(
        self, source: str, metric: str, start: datetime, end: datetime
    ) -> Reading | None:
        query = self._SELECT_READING.format(condition="r.ts >= ? AND r.ts <= ?", order="ASC")
        return self._reading(query, (source, metric, _epoch(start), _epoch(end)))

    def samples(
        self, source: str, metric: str, start: datetime, end: datetime, step_s: int
    ) -> list[SamplePoint]:
        query = """
            SELECT (ts / :step) * :step AS bucket, SUM(avg * n) / SUM(n), MIN(min), MAX(max)
            FROM samples
            WHERE source = :source AND metric = :metric AND ts >= :start AND ts < :end
            GROUP BY bucket ORDER BY bucket
        """
        params = {
            "step": step_s,
            "source": source,
            "metric": metric,
            "start": _epoch(start),
            "end": _epoch(end),
        }
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [SamplePoint(_dt(b), avg, low, high) for b, avg, low, high in rows]

    def energy_while_positive(
        self,
        source: str,
        metric: str,
        condition_source: str,
        condition_metric: str,
        start: datetime,
        end: datetime,
    ) -> float | None:
        query = """
            SELECT COUNT(*), SUM(CASE WHEN c.min > 0 THEN d.avg ELSE 0 END)
            FROM samples d
            LEFT JOIN samples c
              ON c.source = :csource AND c.metric = :cmetric AND c.ts = d.ts
            WHERE d.source = :source AND d.metric = :metric AND d.ts >= :start AND d.ts < :end
        """
        params = {
            "source": source,
            "metric": metric,
            "csource": condition_source,
            "cmetric": condition_metric,
            "start": _epoch(start),
            "end": _epoch(end),
        }
        with self._lock:
            count, watt_minutes = self._conn.execute(query, params).fetchone()
        if not count:
            return None
        return float(watt_minutes or 0) / 60 / 1000

    def purge_samples_before(self, ts: datetime) -> int:
        with self._lock, self._conn:
            cursor = self._conn.execute("DELETE FROM samples WHERE ts < ?", (_epoch(ts),))
        return cursor.rowcount

    def backup(self, dest: Path) -> None:
        """Copie cohérente (API de sauvegarde SQLite).

        Pour un fichier, la copie passe par une connexion à part, en lecture seule : grâce
        au mode WAL, l'enregistrement continue pendant ce temps.
        """
        dest.unlink(missing_ok=True)
        target = sqlite3.connect(dest)
        try:
            if self._path is None:
                with self._lock:
                    self._conn.backup(target)
            else:
                source = sqlite3.connect(f"{self._path.resolve().as_uri()}?mode=ro", uri=True)
                try:
                    source.backup(target, pages=1024)
                finally:
                    source.close()
        finally:
            target.close()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

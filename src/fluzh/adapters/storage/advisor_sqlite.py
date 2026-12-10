"""Journal des volets et cache des données lues en ligne (spec 009, CSL-03, CSL-04, CSL-11).

Tables créées si besoin (``IF NOT EXISTS``), comme pour les réglages (spec 008).
"""

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from fluzh.ports.advisor import DecisionRecord

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cover_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    cover_id TEXT NOT NULL,
    cover_name TEXT NOT NULL,
    rule TEXT NOT NULL,
    action TEXT NOT NULL,
    position INTEGER,
    reason TEXT NOT NULL,
    applied INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS cover_decisions_ts ON cover_decisions (ts);
CREATE TABLE IF NOT EXISTS online_cache (
    key TEXT PRIMARY KEY,
    fetched INTEGER NOT NULL,
    payload TEXT NOT NULL
) WITHOUT ROWID;
"""


def _ts(dt: datetime) -> int:
    return int(dt.timestamp())


class SqliteAdvisorStore:
    """Implémente ``AdvisorStore``. Utilisable depuis plusieurs threads."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)

    def add(self, record: DecisionRecord, keep_since: datetime) -> None:
        r = record
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO cover_decisions"
                " (ts, cover_id, cover_name, rule, action, position, reason, applied)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _ts(r.ts),
                    r.cover_id,
                    r.cover_name,
                    r.rule,
                    r.action,
                    r.position,
                    r.reason,
                    int(r.applied),
                ),
            )
            self._conn.execute("DELETE FROM cover_decisions WHERE ts < ?", (_ts(keep_since),))

    def decisions(
        self, start: datetime, end: datetime, cover_id: str | None = None
    ) -> list[DecisionRecord]:
        sql = (
            "SELECT ts, cover_id, cover_name, rule, action, position, reason, applied"
            " FROM cover_decisions WHERE ts >= ? AND ts < ?"
        )
        args: list[object] = [_ts(start), _ts(end)]
        if cover_id is not None:
            sql += " AND (cover_id = ? OR cover_id = '*')"
            args.append(cover_id)
        with self._lock:
            rows = self._conn.execute(sql + " ORDER BY ts, id", args).fetchall()
        return [
            DecisionRecord(
                datetime.fromtimestamp(ts, UTC), cid, name, rule, action, pos, reason, bool(ap)
            )
            for ts, cid, name, rule, action, pos, reason, ap in rows
        ]

    def cache_get(self, key: str) -> tuple[datetime, str] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT fetched, payload FROM online_cache WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        return datetime.fromtimestamp(row[0], UTC), row[1]

    def cache_put(self, key: str, fetched: datetime, payload: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO online_cache (key, fetched, payload) VALUES (?, ?, ?)"
                " ON CONFLICT (key) DO UPDATE SET fetched = excluded.fetched,"
                " payload = excluded.payload",
                (key, _ts(fetched), payload),
            )

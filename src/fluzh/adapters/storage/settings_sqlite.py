"""Réglages et historique dans la base SQLite de Fluzh (spec 008, REG-02, REG-03).

Tables créées si besoin (``IF NOT EXISTS``), sans changer la version du schéma de
l'historique des mesures : revenir à une version antérieure de Fluzh reste possible.
"""

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from fluzh.ports.settings import SettingChange

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated INTEGER NOT NULL,
    email TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS settings_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    email TEXT NOT NULL,
    key TEXT NOT NULL,
    old TEXT,
    new TEXT
);
CREATE INDEX IF NOT EXISTS settings_history_ts ON settings_history (ts);
"""


def _ts(dt: datetime) -> int:
    return int(dt.timestamp())


class SqliteSettingsStore:
    """Implémente ``SettingsStore``. Utilisable depuis plusieurs threads."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)

    def load(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        return dict(rows)

    def save(self, changes: list[SettingChange], keep_since: datetime) -> None:
        with self._lock, self._conn:
            for c in changes:
                if c.new is None:
                    self._conn.execute("DELETE FROM settings WHERE key = ?", (c.key,))
                else:
                    self._conn.execute(
                        "INSERT INTO settings (key, value, updated, email) VALUES (?, ?, ?, ?)"
                        " ON CONFLICT (key) DO UPDATE SET value = excluded.value,"
                        " updated = excluded.updated, email = excluded.email",
                        (c.key, c.new, _ts(c.ts), c.email),
                    )
                self._conn.execute(
                    "INSERT INTO settings_history (ts, email, key, old, new)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (_ts(c.ts), c.email, c.key, c.old, c.new),
                )
            self._conn.execute("DELETE FROM settings_history WHERE ts < ?", (_ts(keep_since),))

    def history(self, limit: int) -> list[SettingChange]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT ts, email, key, old, new FROM settings_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            SettingChange(datetime.fromtimestamp(ts, UTC), email, key, old, new)
            for ts, email, key, old, new in rows
        ]

"""Prévisions de production gardées (spec 010, PRD-05) et cache des données en ligne."""

import sqlite3
import threading
from datetime import UTC, date, datetime
from pathlib import Path

from fluzh.domain.weather import HourForecast

_SCHEMA = """
CREATE TABLE IF NOT EXISTS production_forecasts (
    day TEXT NOT NULL,
    ts INTEGER NOT NULL,
    watts REAL NOT NULL,
    made_at INTEGER NOT NULL,
    PRIMARY KEY (day, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS online_cache (
    key TEXT PRIMARY KEY,
    fetched INTEGER NOT NULL,
    payload TEXT NOT NULL
) WITHOUT ROWID;
"""


class SqliteForecastStore:
    """Implémente ``ForecastStore``. Utilisable depuis plusieurs threads."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)

    def save_snapshot(
        self, day: date, hours: list[HourForecast], made_at: datetime, keep_since: date
    ) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM production_forecasts WHERE day = ?", (day.isoformat(),))
            self._conn.executemany(
                "INSERT INTO production_forecasts (day, ts, watts, made_at) VALUES (?, ?, ?, ?)",
                [
                    (day.isoformat(), int(h.start.timestamp()), h.watts, int(made_at.timestamp()))
                    for h in hours
                ],
            )
            self._conn.execute(
                "DELETE FROM production_forecasts WHERE day < ?", (keep_since.isoformat(),)
            )

    def snapshot_days(self, start: date, end: date) -> dict[date, list[HourForecast]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT day, ts, watts FROM production_forecasts WHERE day >= ? AND day <= ?"
                " ORDER BY day, ts",
                (start.isoformat(), end.isoformat()),
            ).fetchall()
        out: dict[date, list[HourForecast]] = {}
        for day, ts, watts in rows:
            out.setdefault(date.fromisoformat(day), []).append(
                HourForecast(datetime.fromtimestamp(ts, UTC), watts)
            )
        return out

    def snapshot(self, day: date) -> list[HourForecast]:
        return self.snapshot_days(day, day).get(day, [])

    def cache_get(self, key: str) -> tuple[datetime, str] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT fetched, payload FROM online_cache WHERE key = ?", (key,)
            ).fetchone()
        return None if row is None else (datetime.fromtimestamp(row[0], UTC), row[1])

    def cache_put(self, key: str, fetched: datetime, payload: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO online_cache (key, fetched, payload) VALUES (?, ?, ?)"
                " ON CONFLICT (key) DO UPDATE SET fetched = excluded.fetched,"
                " payload = excluded.payload",
                (key, int(fetched.timestamp()), payload),
            )

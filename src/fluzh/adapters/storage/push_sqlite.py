"""Abonnements aux notifications web, dans la base SQLite de Fluzh (WPN-03).

La table est créée si besoin (``IF NOT EXISTS``), sans changer la version du schéma de
l'historique : revenir à une version antérieure de Fluzh reste possible.
"""

import sqlite3
import threading
import time
from pathlib import Path

from fluzh.ports.push import PushSubscription

_SCHEMA = """
CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    email TEXT NOT NULL,
    created INTEGER NOT NULL
) WITHOUT ROWID;
"""


class SqlitePushStore:
    """Implémente ``PushSubscriptionStore``. Utilisable depuis plusieurs threads."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)

    def add(self, subscription: PushSubscription) -> None:
        s = subscription
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO push_subscriptions (endpoint, p256dh, auth, email, created)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT (endpoint) DO UPDATE SET"
                " p256dh = excluded.p256dh, auth = excluded.auth, email = excluded.email",
                (s.endpoint, s.p256dh, s.auth, s.email, int(time.time())),
            )

    def remove(self, endpoint: str, email: str | None = None) -> bool:
        query = "DELETE FROM push_subscriptions WHERE endpoint = ?"
        params: tuple[str, ...] = (endpoint,)
        if email is not None:
            query += " AND email = ?"
            params = (endpoint, email)
        with self._lock, self._conn:
            return self._conn.execute(query, params).rowcount > 0

    def all(self) -> list[PushSubscription]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT endpoint, p256dh, auth, email FROM push_subscriptions ORDER BY created"
            ).fetchall()
        return [PushSubscription(*row) for row in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()

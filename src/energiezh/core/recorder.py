"""Enregistreur : agrège les mesures du bus et les écrit dans l'historique (HIS-01 à 06)."""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from energiezh.domain import metrics as m
from energiezh.domain.clock import Clock, utcnow
from energiezh.domain.events import Event
from energiezh.domain.measurement import Measurement, Unit
from energiezh.ports.store import HistoryStore, Reading, Sample

log = logging.getLogger(__name__)

READING_PERIOD_S = 900  # relevé des index : chaque quart d'heure
INDEX_MAX_POWER_W = 36_000  # puissance maximale plausible entre deux valeurs d'index
INDEX_SLACK_WH = 100.0  # tolérance (résolution des index, arrondis)
REJECTS_BEFORE_RESET = 20
MAX_PENDING_AGE = timedelta(hours=24)
_WH_PER_UNIT = {Unit.WATT_HOUR: 1.0, Unit.KILOWATT_HOUR: 1000.0}

type _Key = tuple[str, str]


@dataclass
class _Bucket:
    unit: str
    total: float = 0.0
    low: float = float("inf")
    high: float = float("-inf")
    count: int = 0

    def add(self, value: float) -> None:
        self.total += value
        self.low = min(self.low, value)
        self.high = max(self.high, value)
        self.count += 1


@dataclass
class _IndexState:
    value: float
    ts: datetime
    rejects: int = 0


@dataclass
class _Pending:
    samples: list[Sample] = field(default_factory=list)
    readings: list[Reading] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.samples or self.readings)


def _minute(ts: datetime) -> int:
    return int(ts.timestamp()) // 60 * 60


class Recorder:
    """À brancher sur le bus (``on_event``) et à exécuter comme tâche (``run``)."""

    name = "historique"

    def __init__(
        self,
        store: HistoryStore,
        *,
        clock: Clock = utcnow,
        retention_days: int = 400,
        reading_period_s: int = READING_PERIOD_S,
    ) -> None:
        self._store = store
        self._clock = clock
        self._retention = timedelta(days=retention_days)
        self._reading_period_s = reading_period_s
        self._buckets: dict[tuple[str, str, int], _Bucket] = {}
        self._index: dict[_Key, _IndexState] = {}
        self._latest_readings: dict[_Key, Reading] = {}
        self._pending = _Pending()
        self._last_reading_slot: int | None = None
        self._last_purge: date | None = None
        self.rejected_indexes = 0

    # --- réception des événements (boucle asyncio) -------------------------
    def on_event(self, event: Event) -> None:
        if not isinstance(event, Measurement):
            return
        if event.metric in m.INDEX_METRICS:
            self._on_index(event)
            return
        key = (event.source, event.metric, _minute(event.ts))
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = self._buckets[key] = _Bucket(event.unit.value)
        bucket.add(event.value)

    def _on_index(self, meas: Measurement) -> None:
        key = (meas.source, meas.metric)
        state = self._index.get(key)
        if state is not None and not self._plausible(state, meas):
            state.rejects += 1
            self.rejected_indexes += 1
            if state.rejects < REJECTS_BEFORE_RESET:
                return
            log.warning(
                "Index %s/%s : %d valeurs incohérentes de suite, nouvelle référence %s",
                meas.source,
                meas.metric,
                state.rejects,
                meas.value,
            )
        self._index[key] = _IndexState(meas.value, meas.ts)
        self._latest_readings[key] = Reading(
            meas.ts, meas.source, meas.metric, meas.value, meas.unit.value
        )

    @staticmethod
    def _plausible(state: _IndexState, meas: Measurement) -> bool:
        factor = _WH_PER_UNIT.get(meas.unit)
        if factor is None:
            return True
        delta_wh = (meas.value - state.value) * factor
        elapsed_h = max((meas.ts - state.ts).total_seconds(), 1.0) / 3600
        return 0 <= delta_wh <= INDEX_MAX_POWER_W * elapsed_h + INDEX_SLACK_WH

    # --- préparation des écritures ------------------------------------------
    def tick(self, now: datetime, *, final: bool = False) -> None:
        """Passe en attente d'écriture les minutes terminées et, au quart d'heure, les index."""
        current = _minute(now)
        for key in [k for k in self._buckets if final or k[2] < current]:
            b = self._buckets.pop(key)
            ts = datetime.fromtimestamp(key[2], UTC)
            avg = b.total / b.count
            self._pending.samples.append(
                Sample(ts, key[0], key[1], avg, b.low, b.high, b.count, b.unit)
            )
        slot = int(now.timestamp()) // self._reading_period_s
        if final or slot != self._last_reading_slot:
            self._last_reading_slot = slot
            self._pending.readings.extend(self._latest_readings.values())

    def _drop_stale(self, now: datetime) -> None:
        limit = now - MAX_PENDING_AGE
        before = len(self._pending.samples)
        self._pending.samples = [s for s in self._pending.samples if s.ts >= limit]
        self._pending.readings = [r for r in self._pending.readings if r.ts >= limit]
        if dropped := before - len(self._pending.samples):
            log.warning("Historique : %d minutes abandonnées (écriture impossible > 24 h)", dropped)

    def _take_pending(self) -> _Pending:
        batch, self._pending = self._pending, _Pending()
        return batch

    def _restore(self, batch: _Pending, now: datetime) -> None:
        self._pending.samples[:0] = batch.samples
        self._pending.readings[:0] = batch.readings
        self._drop_stale(now)

    def flush(self, now: datetime) -> None:
        """Écriture synchrone (arrêt, tests)."""
        batch = self._take_pending()
        if not batch:
            return
        try:
            self._store.write(batch.samples, batch.readings)
        except Exception:
            log.exception("Historique : écriture impossible, nouvel essai plus tard")
            self._restore(batch, now)

    def close(self) -> None:
        """Écrit tout ce qui est en mémoire (HIS-04)."""
        now = self._clock()
        self.tick(now, final=True)
        self.flush(now)

    def _purge_if_due(self, now: datetime) -> None:
        if self._last_purge == now.date():
            return
        self._last_purge = now.date()
        removed = self._store.purge_samples_before(now - self._retention)
        if removed:
            log.info("Historique : %d minutes de plus de %s supprimées", removed, self._retention)

    # --- boucle -------------------------------------------------------------
    async def run(self) -> None:
        try:
            while True:
                now = self._clock()
                await asyncio.sleep(60.5 - now.second - now.microsecond / 1e6)
                now = self._clock()
                self.tick(now)
                batch = self._take_pending()
                if batch:
                    try:
                        await asyncio.to_thread(self._store.write, batch.samples, batch.readings)
                    except Exception:
                        log.exception("Historique : écriture impossible, nouvel essai plus tard")
                        self._restore(batch, now)
                try:
                    await asyncio.to_thread(self._purge_if_due, now)
                except Exception:
                    log.exception("Historique : purge impossible")
        except asyncio.CancelledError:
            self.close()
            raise

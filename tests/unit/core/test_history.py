"""Bilans calculés à partir des relevés d'index (stockage SQLite en mémoire)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from energiezh.adapters.storage.sqlite import SqliteHistoryStore
from energiezh.core.history import HistoryService
from energiezh.core.stats import Period
from energiezh.domain import metrics as m
from energiezh.ports.store import Reading, Sample

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 8, 15, 0, tzinfo=PARIS)


def local(day: int, hour: int = 0, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=PARIS)


def imp(ts: datetime, wh: float) -> Reading:
    return Reading(ts, "linky", m.ENERGY_IMPORT_TOTAL, wh, "Wh")


def exp(ts: datetime, wh: float) -> Reading:
    return Reading(ts, "linky", m.ENERGY_EXPORT_TOTAL, wh, "Wh")


def prod(ts: datetime, kwh: float) -> Reading:
    return Reading(ts, "deye", m.ENERGY_TOTAL, kwh, "kWh")


@pytest.fixture
def store() -> SqliteHistoryStore:
    return SqliteHistoryStore(":memory:")


@pytest.fixture
def service(store: SqliteHistoryStore) -> HistoryService:
    return HistoryService(store, PARIS, clock=lambda: NOW)


@pytest.mark.spec("STA-01")
def test_journee_complete(store: SqliteHistoryStore, service: HistoryService) -> None:
    store.write(
        [],
        [
            imp(local(5, 23), 1000),
            imp(local(6, 12), 5000),
            imp(local(6, 23), 7500),
            imp(local(7, 1), 9000),
            exp(local(5, 23), 100),
            exp(local(6, 23), 1100),
            prod(local(5, 23), 50.0),
            prod(local(6, 23), 53.5),
        ],
    )
    (b,) = service.balances(Period.DAY, date(2026, 12, 6), date(2026, 12, 6))
    assert (b.import_kwh, b.export_kwh, b.production_kwh) == (6.5, 1.0, 3.5)
    assert b.partial is False
    assert b.self_consumption_kwh == 2.5


@pytest.mark.spec("STA-01")
def test_journee_en_cours(store: SqliteHistoryStore, service: HistoryService) -> None:
    store.write([], [imp(local(7, 23), 1000), imp(local(8, 14), 3000), imp(local(8, 16), 9999)])
    (b,) = service.balances(Period.DAY, date(2026, 12, 8), date(2026, 12, 8))
    assert b.import_kwh == 2.0  # la valeur après « maintenant » est ignorée


@pytest.mark.spec("STA-02")
def test_debut_de_l_historique(store: SqliteHistoryStore, service: HistoryService) -> None:
    store.write([], [imp(local(6, 10), 1000), imp(local(6, 20), 1500)])
    days = service.balances(Period.DAY, date(2026, 12, 5), date(2026, 12, 6))
    assert days[0].import_kwh is None
    assert days[0].partial is False
    assert days[1].import_kwh == 0.5
    assert days[1].partial is True
    assert days[1].production_kwh is None


@pytest.mark.spec("STA-02")
def test_periode_future(store: SqliteHistoryStore, service: HistoryService) -> None:
    store.write([], [imp(local(1), 1000)])
    (b,) = service.balances(Period.DAY, date(2026, 12, 9), date(2026, 12, 9))
    assert b.import_kwh is None


@pytest.mark.spec("STA-05")
def test_compteur_remplace(store: SqliteHistoryStore, service: HistoryService) -> None:
    store.write([], [imp(local(5, 23), 50_000), imp(local(6, 23), 10)])
    (b,) = service.balances(Period.DAY, date(2026, 12, 6), date(2026, 12, 6))
    assert b.import_kwh is None


@pytest.mark.spec("STA-04")
def test_mois(store: SqliteHistoryStore, service: HistoryService) -> None:
    store.write([], [imp(local(30, 23, month=11), 0), imp(local(8, 14), 120_000)])
    (b,) = service.balances(Period.MONTH, date(2026, 12, 1), date(2026, 12, 31))
    assert b.label == date(2026, 12, 1)
    assert b.import_kwh == 120.0


def test_courbe(store: SqliteHistoryStore, service: HistoryService) -> None:
    t = local(8, 10)
    store.write([Sample(t, "linky", m.POWER_IMPORT, 100, 90, 110, 2, "VA")], [])
    points = service.curve("linky", m.POWER_IMPORT, t, t + timedelta(hours=1), 60)
    assert [p.avg for p in points] == [100]

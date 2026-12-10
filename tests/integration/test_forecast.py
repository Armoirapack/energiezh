"""API et pages des prévisions de production et des euros (spec 010)."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from fluzh.adapters.storage.forecast_sqlite import SqliteForecastStore
from fluzh.adapters.storage.settings_sqlite import SqliteSettingsStore
from fluzh.adapters.storage.sqlite import SqliteHistoryStore
from fluzh.adapters.web.app import create_app
from fluzh.core.config import AppConfig
from fluzh.core.forecast import ProductionForecastService
from fluzh.core.history import HistoryService
from fluzh.core.live import LiveState
from fluzh.core.rules import Place
from fluzh.core.runtime import Runtime
from fluzh.core.settings import SettingsService, catalog
from fluzh.domain import metrics as m
from fluzh.domain.weather import HourForecast
from fluzh.ports.store import Reading, Sample
from tests.conftest import NOW, fixed_clock
from tests.unit.core.test_forecast import Clock, FakeIrradiance

PARIS = ZoneInfo("Europe/Paris")
YESTERDAY = date(2026, 12, 6)


def local(d: date, hour: int) -> datetime:
    return datetime(d.year, d.month, d.day, hour, tzinfo=PARIS)


class Env:
    def __init__(self, *, located: bool = True) -> None:
        self.settings = SettingsService(
            SqliteSettingsStore(":memory:"), catalog(AppConfig()), clock=fixed_clock
        )
        store = SqliteHistoryStore(":memory:")
        readings = [
            Reading(local(date(2026, 12, d), 0), "linky", m.ENERGY_IMPORT_TOTAL, 5000 * k, "Wh")
            for k, d in enumerate(range(5, 8))
        ] + [
            Reading(local(date(2026, 12, d), 0), "deye", m.ENERGY_TOTAL, 1.5 * k, "kWh")
            for k, d in enumerate(range(5, 8))
        ]
        store.write(
            [
                Sample(local(YESTERDAY, 12), "deye", m.POWER_AC, 500, 500, 500, 1, "W"),
                Sample(local(YESTERDAY, 12), "deye", m.pv_voltage(2), 30, 30, 30, 1, "V"),
                Sample(local(YESTERDAY, 12), "deye", m.pv_current(2), 4, 4, 4, 1, "A"),
            ],
            readings,
        )
        self.history = HistoryService(store, PARIS, clock=fixed_clock)
        self.forecast = None
        if located:
            fstore = SqliteForecastStore(":memory:")
            hours = [HourForecast(local(YESTERDAY, h).astimezone(UTC), 0.0) for h in range(24)]
            hours[12] = HourForecast(local(YESTERDAY, 12).astimezone(UTC), 1000.0)
            fstore.save_snapshot(YESTERDAY, hours, NOW - timedelta(days=1), keep_since=YESTERDAY)
            clock = Clock(NOW)
            self.forecast = ProductionForecastService(
                FakeIrradiance(clock),
                fstore,
                self.settings,
                Place(48.0, -3.0, PARIS),
                self.history,
                clock=clock,
            )
            asyncio.run(self.forecast.refresh())
        runtime = Runtime([], LiveState(), forecast=self.forecast)
        app = create_app(
            AppConfig(), runtime, clock=fixed_clock, history=self.history, settings=self.settings
        )
        self.client = TestClient(app)


@pytest.fixture
def env() -> Iterator[Env]:
    e = Env()
    with e.client:
        yield e


@pytest.mark.spec("PRD-08")
def test_api_production_prevue(env: Env) -> None:
    body = env.client.get("/api/forecast/production").json()
    assert body["enabled"] is True
    assert [d["day"] for d in body["days"]] == [
        "2026-12-07",
        "2026-12-08",
        "2026-12-09",
        "2026-12-10",
    ]
    assert body["days"][0]["kwh"] > 0
    assert body["days"][0]["euros"] is None  # pas encore de tarif
    assert body["days"][0]["best_start"] is not None
    assert len(body["hours"]) == 96
    env.settings.update({"tarifs.liste": [{"start": "2026-04-01", "price": 0.25}]}, "a@b.fr")
    body = env.client.get("/api/forecast/production").json()
    assert body["days"][0]["euros"] == round(body["days"][0]["kwh"] * 0.25, 2)


@pytest.mark.spec("PRD-06")
def test_api_comparaison(env: Env) -> None:
    body = env.client.get("/api/forecast/comparison").json()  # hier par défaut
    assert body["day"] == "2026-12-06"
    assert body["forecast_kwh"] == 1.0
    assert body["actual_kwh"] == 1.5
    assert body["error_pct"] == 50.0
    noon = next(h for h in body["hours"] if h["forecast_w"] == 1000.0)
    assert noon["actual_w"] == 500.0
    assert env.client.get("/api/forecast/production").json()["mean_error_pct"] == 50.0


@pytest.mark.spec("PRD-11")
def test_api_production_par_panneau(env: Env) -> None:
    body = env.client.get("/api/forecast/panels", params={"date": "2026-12-06"}).json()
    assert body == [{"panel": 2, "points": [{"ts": "2026-12-06T11:00:00Z", "watts": 120.0}]}]


@pytest.mark.spec("PRD-08")
@pytest.mark.spec("PRD-11")
def test_page_previsions(env: Env) -> None:
    page = env.client.get("/previsions")
    assert page.status_code == 200
    assert "/static/previsions.js" in page.text
    assert env.client.get("/static/previsions.js").status_code == 200
    assert 'href="/previsions"' in env.client.get("/").text


@pytest.mark.spec("PRD-09")
def test_sans_coordonnees() -> None:
    e = Env(located=False)
    with e.client:
        body = e.client.get("/api/forecast/production").json()
        assert body["enabled"] is False
        assert "coordonnées" in body["message"]
        assert e.client.get("/api/forecast/comparison").status_code == 503
        assert (
            e.client.get(
                "/api/stats", params={"period": "day", "start": "2026-12-06", "end": "2026-12-06"}
            ).status_code
            == 200
        )


@pytest.mark.spec("EUR-03")
@pytest.mark.spec("EUR-04")
@pytest.mark.spec("EUR-05")
def test_api_stats_en_euros(env: Env) -> None:
    params = {"period": "day", "start": "2026-12-05", "end": "2026-12-06"}
    before = env.client.get("/api/stats", params=params).json()
    assert before[0]["priced"] is False
    assert before[0]["cost_eur"] is None
    env.settings.update(
        {
            "tarifs.liste": [
                {"start": "2026-12-06", "price": 0.25, "label": "Offre actuelle"},
            ]
        },
        "a@b.fr",
    )
    first, second = env.client.get("/api/stats", params=params).json()
    assert first["priced"] is False  # avant le premier tarif
    assert second["priced"] is True
    assert second["cost_eur"] == 1.25  # 5 kWh x 0,25 €
    assert second["savings_eur"] is None  # injection non mesurée : fourchette
    assert second["savings_min_eur"] == 0.0  # aucun soutirage mesuré à ce moment-là
    assert second["savings_max_eur"] == 0.38  # 1,5 kWh produits, au centime


@pytest.mark.spec("EUR-06")
def test_bascule_kwh_euros_dans_l_historique(env: Env) -> None:
    page = env.client.get("/historique").text
    assert 'data-unit="kwh"' in page
    assert 'data-unit="eur"' in page
    script = env.client.get("/static/historique.js").text
    assert "localStorage" in script
    assert "sans tarif" in script

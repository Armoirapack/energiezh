"""Application web complète, avec une source simulée qui publie sur le bus."""

import asyncio
from collections.abc import Iterator
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from energiezh import __version__
from energiezh.adapters.storage.sqlite import SqliteHistoryStore
from energiezh.adapters.web.app import create_app
from energiezh.core.config import AppConfig
from energiezh.core.history import HistoryService
from energiezh.core.live import LiveState
from energiezh.core.runtime import Runtime
from energiezh.domain import metrics as m
from energiezh.domain.events import SourceState, SourceStatus
from energiezh.domain.measurement import Measurement, Unit
from energiezh.ports.source import Publisher
from energiezh.ports.store import Reading, Sample
from tests.conftest import NOW, fixed_clock


class FakeLinky:
    name = "linky"

    async def run(self, publisher: Publisher) -> None:
        publisher.publish(SourceStatus(NOW, "linky", SourceState.OK, "test"))
        publisher.publish(Measurement(NOW, "linky", m.POWER_IMPORT, 0, Unit.VOLT_AMPERE))
        publisher.publish(Measurement(NOW, "linky", m.POWER_EXPORT, 850, Unit.VOLT_AMPERE))
        await asyncio.Event().wait()


@pytest.fixture
def client() -> Iterator[TestClient]:
    runtime = Runtime([FakeLinky()], LiveState())
    with TestClient(create_app(AppConfig(), runtime, clock=fixed_clock)) as c:
        yield c


@pytest.mark.spec("SOC-01")
def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "version": __version__}


@pytest.mark.spec("WEB-05")
def test_api_live(client: TestClient) -> None:
    data = client.get("/api/live").json()
    assert data["values"]["linky"]["power_export"] == {
        "value": 850.0,
        "unit": "VA",
        "ts": "2026-12-07T14:41:17Z",
        "stale": False,
    }
    assert data["sources"]["linky"]["state"] == "ok"
    assert data["house_consumption"] is None  # pas d'onduleur


@pytest.mark.spec("WEB-03")
def test_websocket_pousse_l_etat(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        data = ws.receive_json()
        assert data["values"]["linky"]["power_export"]["value"] == 850.0
        data = ws.receive_json()  # renvoyé au moins toutes les 2 s
        assert "ts" in data


@pytest.mark.spec("WEB-01")
def test_page_d_accueil_et_fichiers_statiques(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    for element in ("v-production", "v-house", "v-import", "v-export", "hero"):
        assert f'id="{element}"' in page.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


@pytest.mark.spec("IPH-01")
def test_installable_sur_l_ecran_d_accueil(client: TestClient) -> None:
    manifest = client.get("/static/manifest.json").json()
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).status_code == 200
    for page in ("/", "/historique"):
        html = client.get(page).text
        assert '<link rel="manifest" href="/static/manifest.json">' in html
        assert client.get("/static/icons/apple-touch-icon.png").status_code == 200


@pytest.mark.spec("PAG-01")
def test_page_historique(client: TestClient) -> None:
    page = client.get("/historique")
    assert page.status_code == 200
    assert "/static/historique.js" in page.text
    assert client.get("/static/historique.js").status_code == 200
    assert 'href="/historique"' in client.get("/").text  # menu


@pytest.fixture
def history_client() -> Iterator[TestClient]:
    store = SqliteHistoryStore(":memory:")
    paris = ZoneInfo("Europe/Paris")
    store.write(
        [Sample(NOW, "linky", m.POWER_IMPORT, 400, 300, 500, 4, "VA")],
        [
            Reading(
                datetime(2026, 12, 6, 23, tzinfo=paris), "linky", m.ENERGY_IMPORT_TOTAL, 0, "Wh"
            ),
            Reading(NOW, "linky", m.ENERGY_IMPORT_TOTAL, 4200, "Wh"),
        ],
    )
    history = HistoryService(store, paris, clock=fixed_clock)
    runtime = Runtime([], LiveState())
    app = create_app(AppConfig(), runtime, clock=fixed_clock, history=history)
    with TestClient(app) as c:
        yield c


@pytest.mark.spec("API-01")
def test_api_stats(history_client: TestClient) -> None:
    r = history_client.get(
        "/api/stats", params={"period": "day", "start": "2026-12-07", "end": "2026-12-07"}
    )
    assert r.status_code == 200
    (day,) = r.json()
    assert day["period"] == "2026-12-07"
    assert day["start"] == "2026-12-07T00:00:00+01:00"
    assert day["import_kwh"] == 4.2
    assert day["export_kwh"] is None
    assert day["house_kwh"] is None
    assert day["partial"] is False


@pytest.mark.spec("API-02")
def test_api_history(history_client: TestClient) -> None:
    r = history_client.get(
        "/api/history",
        params={
            "source": "linky",
            "metric": "power_import",
            "start": "2026-12-07T15:00:00",  # heure locale : 14:00 UTC
            "end": "2026-12-07T16:00:00",
            "step": 300,
        },
    )
    assert r.status_code == 200
    assert r.json() == [{"ts": "2026-12-07T14:40:00Z", "avg": 400.0, "min": 300.0, "max": 500.0}]


@pytest.mark.spec("API-03")
@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/stats", {"period": "week", "start": "2026-12-01", "end": "2026-12-02"}),
        ("/api/stats", {"period": "day", "start": "2026-12-02", "end": "2026-12-01"}),
        ("/api/stats", {"period": "day", "start": "2025-01-01", "end": "2026-12-01"}),
        (
            "/api/history",
            {
                "source": "linky",
                "metric": "x",
                "start": "2026-12-02T00:00",
                "end": "2026-12-01T00:00",
            },
        ),
        (
            "/api/history",
            {
                "source": "linky",
                "metric": "x",
                "start": "2026-10-01T00:00",
                "end": "2026-12-01T00:00",
            },
        ),
        (
            "/api/history",
            {
                "source": "linky",
                "metric": "x",
                "start": "2026-12-01T00:00",
                "end": "2026-12-02T00:00",
                "step": 10,
            },
        ),
    ],
)
def test_parametres_invalides(
    history_client: TestClient, path: str, params: dict[str, str | int]
) -> None:
    assert history_client.get(path, params=params).status_code == 422


def test_historique_desactive(client: TestClient) -> None:
    r = client.get(
        "/api/stats", params={"period": "day", "start": "2026-12-01", "end": "2026-12-01"}
    )
    assert r.status_code == 503

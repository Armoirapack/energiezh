"""Application web complète, avec une source simulée qui publie sur le bus."""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from energiezh import __version__
from energiezh.adapters.web.app import create_app
from energiezh.core.config import AppConfig
from energiezh.core.live import LiveState
from energiezh.core.runtime import Runtime
from energiezh.domain import metrics as m
from energiezh.domain.events import SourceState, SourceStatus
from energiezh.domain.measurement import Measurement, Unit
from energiezh.ports.source import Publisher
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

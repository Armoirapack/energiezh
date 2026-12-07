import pytest
from fastapi.testclient import TestClient

from energiezh import __version__
from energiezh.adapters.web.app import create_app
from energiezh.core.config import AppConfig


@pytest.mark.spec("SOC-01")
def test_health_repond_ok_avec_la_version() -> None:
    client = TestClient(create_app(AppConfig()))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}

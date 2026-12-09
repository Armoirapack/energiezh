"""Application protégée par Cloudflare Access, de bout en bout (spec 005)."""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from fluzh import __version__
from fluzh.adapters.web.app import create_app
from fluzh.adapters.web.auth import CloudflareAccessVerifier
from fluzh.core.config import AppConfig, AuthConfig
from fluzh.core.live import LiveState
from fluzh.core.runtime import Runtime
from fluzh.ports.source import Publisher
from tests.access import ALLOWED, AUD, OTHER_KEY, TEAM, FakeJwks, token
from tests.conftest import fixed_clock

PROTECTED = AppConfig(
    auth=AuthConfig(
        mode="cloudflare_access", team_domain=TEAM, audience=AUD, allowed_emails=ALLOWED
    )
)
PAGES = ["/", "/historique", "/api/live", "/api/me", "/static/app.js", "/health", "/docs"]


class Idle:
    name = "idle"

    async def run(self, publisher: Publisher) -> None:
        await asyncio.Event().wait()


def make_client(config: AppConfig, client_host: str = "testclient") -> TestClient:
    verifier = CloudflareAccessVerifier(TEAM, AUD, ALLOWED, jwks=FakeJwks())
    app = create_app(config, Runtime([Idle()], LiveState()), clock=fixed_clock, verifier=verifier)
    return TestClient(app, client=(client_host, 50000))


@pytest.fixture
def client() -> Iterator[TestClient]:
    with make_client(PROTECTED) as c:
        yield c


def auth(email: str = "alice@exemple.fr") -> dict[str, str]:
    return {"Cf-Access-Jwt-Assertion": token(email)}


@pytest.mark.spec("FAM-01")
@pytest.mark.parametrize("path", PAGES)
def test_sans_jeton_tout_est_refuse(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.spec("FAM-01")
def test_jeton_d_une_autre_cle_refuse(client: TestClient) -> None:
    headers = {"Cf-Access-Jwt-Assertion": token(key=OTHER_KEY)}
    assert client.get("/api/live", headers=headers).status_code == 403


@pytest.mark.spec("FAM-01")
@pytest.mark.parametrize("path", ["/", "/historique", "/api/live", "/static/app.js"])
def test_avec_jeton_valide(client: TestClient, path: str) -> None:
    assert client.get(path, headers=auth()).status_code == 200


@pytest.mark.spec("FAM-01")
def test_jeton_dans_le_cookie(client: TestClient) -> None:
    client.cookies.set("CF_Authorization", token())
    assert client.get("/api/live").status_code == 200


@pytest.mark.spec("FAM-02")
def test_adresse_hors_liste_refusee(client: TestClient) -> None:
    assert client.get("/api/live", headers=auth("mallory@exemple.fr")).status_code == 403


@pytest.mark.spec("FAM-01")
def test_websocket_sans_jeton_refuse(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/live") as ws:
        ws.receive_json()


@pytest.mark.spec("FAM-01")
def test_websocket_avec_jeton(client: TestClient) -> None:
    with client.websocket_connect("/ws/live", headers=auth()) as ws:
        assert "values" in ws.receive_json()


@pytest.mark.spec("FAM-03")
@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_health_local_sans_jeton(host: str) -> None:
    with make_client(PROTECTED, client_host=host) as c:
        assert c.get("/health").json() == {"status": "ok", "version": __version__}
        assert c.get("/api/live").status_code == 403  # seul /health est ouvert en local


@pytest.mark.spec("FAM-03")
def test_health_distant_avec_jeton(client: TestClient) -> None:
    assert client.get("/health", headers=auth()).status_code == 200


@pytest.mark.spec("FAM-05")
def test_personne_connectee(client: TestClient) -> None:
    me = client.get("/api/me", headers=auth("Bob@Exemple.fr")).json()
    assert me == {
        "email": "bob@exemple.fr",
        "logout_url": "/cdn-cgi/access/logout",
        "alerts": False,
    }


@pytest.mark.spec("FAM-05")
def test_pages_affichent_la_session(client: TestClient) -> None:
    for page in ("/", "/historique"):
        html = client.get(page, headers=auth()).text
        assert 'id="session"' in html
        assert "/static/session.js" in html


@pytest.mark.spec("FAM-04")
def test_sans_controle_en_developpement(caplog: pytest.LogCaptureFixture) -> None:
    with make_client(AppConfig()) as c:
        assert c.get("/api/live").status_code == 200
        assert c.get("/api/me").json() == {"email": None, "logout_url": None, "alerts": False}
    assert "Contrôle d'accès désactivé" in caplog.text


@pytest.mark.spec("FAM-06")
@pytest.mark.parametrize("path", ["/", "/api/live", "/static/style.css"])
def test_en_tetes_de_securite(client: TestClient, path: str) -> None:
    headers = client.get(path, headers=auth()).headers
    assert headers["cache-control"] == "no-store"
    assert headers["strict-transport-security"] == "max-age=31536000"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"

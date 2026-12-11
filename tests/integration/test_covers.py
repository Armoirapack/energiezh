"""Volets dans l'application protégée (spec 007), avec le simulateur."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.adapters.web.app import create_app
from fluzh.adapters.web.auth import CloudflareAccessVerifier
from fluzh.core.bus import EventBus
from fluzh.core.config import AppConfig, AuthConfig
from fluzh.core.covers import CoverService
from fluzh.core.live import LiveState
from fluzh.core.runtime import Runtime
from tests.access import ALLOWED, AUD, TEAM, FakeJwks, token
from tests.conftest import fixed_clock
from tests.integration.test_access import Idle

CONFIG = AppConfig(
    auth=AuthConfig(
        mode="cloudflare_access", team_domain=TEAM, audience=AUD, allowed_emails=ALLOWED
    )
)
ALICE = "alice@exemple.fr"
AUTH = {"Cf-Access-Jwt-Assertion": token(ALICE)}


class Env:
    def __init__(self, with_covers: bool = True) -> None:
        self.sim = SimulatedCovers({"SIM-1": "Bureau"}, count=3, tick_s=3600)
        bus = EventBus()
        covers = CoverService(self.sim, bus, retry_delay_s=0) if with_covers else None
        runtime = Runtime([Idle()], LiveState(), bus, covers=covers)
        verifier = CloudflareAccessVerifier(TEAM, AUD, ALLOWED, jwks=FakeJwks())
        app = create_app(CONFIG, runtime, clock=fixed_clock, verifier=verifier)
        self.client = TestClient(app, client=("testclient", 50000))


@pytest.fixture
def env() -> Iterator[Env]:
    e = Env()
    with e.client:
        yield e


@pytest.mark.spec("VLX-05")
def test_liste_des_volets(env: Env) -> None:
    r = env.client.get("/api/covers", headers=AUTH)
    assert r.status_code == 200
    assert r.json()[0] == {
        "id": "SIM-1",
        "name": "Bureau",
        "position": 0,
        "target": 0,
        "motion": "arret",
        "available": True,
        "profile": None,
        "programme": None,
        "climate": None,
        "auto": None,
        "active": False,
        "done": None,
        "advice": None,
        "planned": None,
    }
    assert len(r.json()) == 3


@pytest.mark.spec("VLX-05")
def test_commande(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    r = env.client.put("/api/covers/SIM-1", json={"position": 50}, headers=AUTH)
    assert r.status_code == 202
    assert env.sim.covers()[0].target == 50
    assert f"demandé par {ALICE}" in caplog.text
    assert env.client.put("/api/covers/X", json={"position": 5}, headers=AUTH).status_code == 404
    for bad in ({"position": 101}, {"position": -1}, {"position": "haut"}, {}):
        assert env.client.put("/api/covers/SIM-1", json=bad, headers=AUTH).status_code == 422
    env.sim.fail_next(3)
    r = env.client.put("/api/covers/SIM-1", json={"position": 0}, headers=AUTH)
    assert r.status_code == 503
    assert "injoignable" in r.json()["detail"]


@pytest.mark.spec("VLX-06")
def test_tout_fermer(env: Env) -> None:
    for c in env.sim.covers():
        env.client.put(f"/api/covers/{c.id}", json={"position": 100}, headers=AUTH)
    assert env.client.post("/api/covers/close-all", headers=AUTH).status_code == 202
    assert {c.target for c in env.sim.covers()} == {0}
    for c in env.sim.covers():
        env.client.put(f"/api/covers/{c.id}", json={"position": 100}, headers=AUTH)
    env.sim.fail_next(9)
    r = env.client.post("/api/covers/close-all", headers=AUTH)
    assert r.status_code == 503
    assert "Bureau" in r.json()["detail"]


@pytest.mark.spec("VLX-05")
def test_authentification_exigee_et_meme_origine(env: Env) -> None:
    assert env.client.get("/api/covers").status_code == 403
    assert env.client.put("/api/covers/SIM-1", json={"position": 50}).status_code == 403
    assert env.client.post("/api/covers/close-all").status_code == 403
    evil = {**AUTH, "Origin": "https://ailleurs.example"}
    r = env.client.put("/api/covers/SIM-1", json={"position": 50}, headers=evil)
    assert r.status_code == 403
    assert env.client.post("/api/covers/close-all", headers=evil).status_code == 403
    same = {**AUTH, "Origin": "http://testserver"}
    assert (
        env.client.put("/api/covers/SIM-1", json={"position": 50}, headers=same).status_code == 202
    )
    assert env.sim.covers()[0].target == 50


@pytest.mark.spec("VLX-06")
def test_volets_dans_l_etat_en_direct(env: Env) -> None:
    covers = env.client.get("/api/live", headers=AUTH).json()["covers"]
    assert [c["name"] for c in covers] == ["Bureau", "Volet simulé 2", "Volet simulé 3"]
    with env.client.websocket_connect("/ws/live", headers=AUTH) as ws:
        assert len(ws.receive_json()["covers"]) == 3
    page = env.client.get("/", headers=AUTH).text
    assert 'id="covers"' in page
    assert "/static/covers.js" in page
    js = env.client.get("/static/covers.js", headers=AUTH)
    assert js.status_code == 200
    assert "/api/covers/close-all" in js.text


@pytest.mark.spec("VLX-09")
def test_sans_volets() -> None:
    e = Env(with_covers=False)
    with e.client:
        assert e.client.get("/api/covers", headers=AUTH).status_code == 404
        r = e.client.put("/api/covers/SIM-1", json={"position": 5}, headers=AUTH)
        assert r.status_code == 404
        assert e.client.post("/api/covers/close-all", headers=AUTH).status_code == 404
        assert e.client.get("/api/live", headers=AUTH).json()["covers"] is None

"""Page et API des réglages, dans l'application protégée (spec 008)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from fluzh.adapters.storage.settings_sqlite import SqliteSettingsStore
from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.adapters.web.app import create_app
from fluzh.adapters.web.auth import CloudflareAccessVerifier
from fluzh.core.bus import EventBus
from fluzh.core.config import AppConfig, AuthConfig
from fluzh.core.covers import CoverService
from fluzh.core.live import LiveState
from fluzh.core.runtime import Runtime
from fluzh.core.settings import SettingsService, catalog
from tests.access import ALLOWED, AUD, TEAM, FakeJwks, token
from tests.conftest import fixed_clock
from tests.integration.test_access import Idle

CONFIG = AppConfig(
    auth=AuthConfig(
        mode="cloudflare_access", team_domain=TEAM, audience=AUD, allowed_emails=ALLOWED
    )
)
ALICE = "alice@exemple.fr"
BOB = "bob@exemple.fr"


def auth(email: str = ALICE) -> dict[str, str]:
    return {"Cf-Access-Jwt-Assertion": token(email)}


class Env:
    def __init__(self, with_settings: bool = True) -> None:
        self.settings = (
            SettingsService(SqliteSettingsStore(":memory:"), catalog(CONFIG), clock=fixed_clock)
            if with_settings
            else None
        )
        self.sim = SimulatedCovers({"SIM-1": "Bureau"}, count=2, tick_s=3600)
        bus = EventBus()
        settings = self.settings
        names = (lambda cid, n: settings.cover(cid, n).name) if settings else None
        covers = CoverService(self.sim, bus, names=names)
        verifier = CloudflareAccessVerifier(TEAM, AUD, ALLOWED, jwks=FakeJwks())
        app = create_app(
            CONFIG,
            Runtime([Idle()], LiveState(), bus, covers=covers),
            clock=fixed_clock,
            verifier=verifier,
            settings=self.settings,
        )
        self.client = TestClient(app, client=("testclient", 50000))


@pytest.fixture
def env() -> Iterator[Env]:
    e = Env()
    with e.client:
        yield e


@pytest.mark.spec("REG-04")
@pytest.mark.spec("REG-05")
def test_lire_et_modifier_par_toute_personne_autorisee(env: Env) -> None:
    r = env.client.get("/api/settings", headers=auth())
    assert r.status_code == 200
    body = r.json()
    keys = {d["key"] for d in body["defs"]}
    assert {"horaires.ouverture_min", "climat.chaleur_seuil", "alertes.calme_debut"} <= keys
    mode = next(d for d in body["defs"] if d["key"] == "volets.mode")
    assert mode["disabled"] == []  # ACT-01 : le mode actif est disponible
    r = env.client.put("/api/settings", json={"climat.chaleur_seuil": 25}, headers=auth(BOB))
    assert r.status_code == 200
    assert r.json()["values"]["climat.chaleur_seuil"] == 25.0
    history = env.client.get("/api/settings/history", headers=auth()).json()
    assert history[0]["email"] == BOB
    assert (history[0]["old"], history[0]["new"]) == (None, 25.0)
    assert history[0]["label"].startswith("Seuil de chaleur")


@pytest.mark.spec("REG-01")
def test_valeur_refusee(env: Env) -> None:
    r = env.client.put("/api/settings", json={"climat.chaleur_seuil": 99}, headers=auth())
    assert r.status_code == 422
    assert "entre 15 et 40" in r.json()["detail"]
    r = env.client.put("/api/settings", json={"climat.inconnu": 1}, headers=auth())
    assert r.status_code == 422


@pytest.mark.spec("REG-04")
def test_authentification_et_meme_origine(env: Env) -> None:
    assert env.client.get("/api/settings").status_code == 403
    assert env.client.put("/api/settings", json={}).status_code == 403
    assert env.client.get("/api/settings/history").status_code == 403
    evil = {**auth(), "Origin": "https://ailleurs.example"}
    assert env.client.put("/api/settings", json={}, headers=evil).status_code == 403
    r = env.client.put("/api/covers/SIM-1/settings", json={"profile": "chambre"}, headers=evil)
    assert r.status_code == 403


@pytest.mark.spec("REG-04")
@pytest.mark.spec("REG-09")
def test_reglages_d_un_volet(env: Env) -> None:
    r = env.client.put(
        "/api/covers/SIM-1/settings",
        json={"profile": "chambre", "name": "Chambre d'amis"},
        headers=auth(),
    )
    assert r.status_code == 200
    assert (r.json()["name"], r.json()["profile"]) == ("Chambre d'amis", "chambre")
    r = env.client.put(
        "/api/covers/SIM-2/settings", json={"programme": False, "climate": False}, headers=auth()
    )
    assert (r.json()["programme"], r.json()["climate"]) == (False, False)
    covers = env.client.get("/api/live", headers=auth()).json()["covers"]
    assert [(c["name"], c["profile"]) for c in covers] == [
        ("Chambre d'amis", "chambre"),
        ("Volet simulé 2", "normal"),
    ]
    labels = [h["label"] for h in env.client.get("/api/settings/history", headers=auth()).json()]
    assert "Volet « Chambre d'amis » : profil" in labels
    assert env.client.put("/api/covers/X/settings", json={}, headers=auth()).status_code == 404
    r = env.client.put("/api/covers/SIM-1/settings", json={"profile": "x"}, headers=auth())
    assert r.status_code == 422


@pytest.mark.spec("REG-08")
@pytest.mark.spec("REG-10")
def test_page_reglages(env: Env) -> None:
    page = env.client.get("/reglages", headers=auth())
    assert page.status_code == 200
    assert "/static/reglages.js" in page.text
    js = env.client.get("/static/reglages.js", headers=auth()).text
    assert "innerHTML" not in js  # textes insérés comme du texte (REG-10)
    for p in ("/", "/historique"):
        assert 'href="/reglages"' in env.client.get(p, headers=auth()).text


def test_sans_reglages() -> None:
    e = Env(with_settings=False)
    with e.client:
        assert e.client.get("/api/settings", headers=auth()).status_code == 404
        r = e.client.put("/api/covers/SIM-1/settings", json={}, headers=auth())
        assert r.status_code == 404
        assert e.client.get("/api/settings/history", headers=auth()).status_code == 404
        assert e.client.get("/api/covers", headers=auth()).json()[0]["profile"] is None

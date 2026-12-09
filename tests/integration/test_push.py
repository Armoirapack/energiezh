"""Notifications web dans l'application protégée (spec 006)."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fluzh.adapters.notify.webpush import VapidKeys, WebPushNotifier
from fluzh.adapters.storage.push_sqlite import SqlitePushStore
from fluzh.adapters.web.app import create_app
from fluzh.adapters.web.auth import CloudflareAccessVerifier
from fluzh.core.config import AppConfig, AuthConfig, NotificationsConfig, WebPushConfig
from fluzh.core.live import LiveState
from fluzh.core.runtime import Runtime
from tests.access import ALLOWED, AUD, TEAM, FakeJwks, token
from tests.conftest import fixed_clock
from tests.integration.test_access import Idle
from tests.push import APPLE, Browser, PushService

ALICE = "alice@exemple.fr"
BOB = "bob@exemple.fr"

CONFIG = AppConfig(
    auth=AuthConfig(
        mode="cloudflare_access", team_domain=TEAM, audience=AUD, allowed_emails=ALLOWED
    ),
    notifications=NotificationsConfig(webpush=WebPushConfig(contact="mailto:admin@exemple.fr")),
)


def auth(email: str = ALICE) -> dict[str, str]:
    return {"Cf-Access-Jwt-Assertion": token(email)}


class Env:
    def __init__(self, tmp_path: Path, config: AppConfig = CONFIG, enabled: bool = True) -> None:
        self.service = PushService()
        self.push = (
            WebPushNotifier(
                SqlitePushStore(tmp_path / "f.sqlite"),
                VapidKeys.create(tmp_path / "vapid"),
                "mailto:admin@exemple.fr",
                post=self.service,
            )
            if enabled
            else None
        )
        verifier = CloudflareAccessVerifier(TEAM, AUD, ALLOWED, jwks=FakeJwks())
        app = create_app(
            config,
            Runtime([Idle()], LiveState()),
            clock=fixed_clock,
            verifier=verifier,
            push=self.push,
        )
        self.client = TestClient(app, client=("testclient", 50000))


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    e = Env(tmp_path)
    with e.client:
        yield e


@pytest.mark.spec("WPN-02")
@pytest.mark.spec("WPN-11")
def test_bouton_pour_tous_mais_personne_abonne_par_defaut(env: Env, tmp_path: Path) -> None:
    for who in (ALICE, BOB):
        assert env.client.get("/api/me", headers=auth(who)).json()["alerts"] is True
    assert env.push.store.all() == []  # type: ignore[union-attr]
    assert env.service.requests == []
    off = Env(tmp_path / "off", enabled=False)
    with off.client:
        assert off.client.get("/api/me", headers=auth(ALICE)).json()["alerts"] is False
        assert off.client.get("/api/push/key", headers=auth()).status_code == 404
        r = off.client.post("/api/push/subscriptions", json=Browser().json(), headers=auth())
        assert r.status_code == 404


@pytest.mark.spec("WPN-03")
def test_abonnement_puis_essai_vers_cet_appareil(env: Env) -> None:
    key = env.client.get("/api/push/key", headers=auth()).json()["public_key"]
    assert key == env.push.keys.public_key  # type: ignore[union-attr]
    browser = Browser()
    r = env.client.post("/api/push/subscriptions", json=browser.json(), headers=auth())
    assert r.status_code == 201
    (sub,) = env.push.store.all()  # type: ignore[union-attr]
    assert (sub.endpoint, sub.email) == (APPLE, ALICE)
    ((url, body, _),) = env.service.requests
    assert url == APPLE
    assert json.loads(browser.decrypt(body))["title"] == "✅ Alertes activées"


@pytest.mark.spec("WPN-03")
def test_abonnement_refuse_sans_jeton(env: Env) -> None:
    assert env.client.post("/api/push/subscriptions", json=Browser().json()).status_code == 403
    assert env.push.store.all() == []  # type: ignore[union-attr]
    assert env.service.requests == []


@pytest.mark.spec("WPN-03")
def test_chacun_active_ses_appareils(env: Env) -> None:
    alice, bob = Browser(), Browser()
    env.client.post("/api/push/subscriptions", json=alice.json(APPLE + "/a"), headers=auth())
    env.client.post("/api/push/subscriptions", json=bob.json(APPLE + "/b"), headers=auth(BOB))
    owners = {s.endpoint: s.email for s in env.push.store.all()}  # type: ignore[union-attr]
    assert owners == {APPLE + "/a": ALICE, APPLE + "/b": BOB}


@pytest.mark.spec("WPN-03")
def test_service_d_envoi_inconnu_refuse(env: Env) -> None:
    body = Browser().json("https://192.168.86.1/vol")
    r = env.client.post("/api/push/subscriptions", json=body, headers=auth())
    assert r.status_code == 422
    assert env.push.store.all() == []  # type: ignore[union-attr]
    assert env.service.requests == []


@pytest.mark.spec("WPN-03")
def test_desabonnement_seulement_le_sien(env: Env) -> None:
    browser = Browser()
    env.client.post("/api/push/subscriptions", json=browser.json(), headers=auth())
    r = env.client.request(
        "DELETE", "/api/push/subscriptions", json={"endpoint": APPLE}, headers=auth(BOB)
    )
    assert r.status_code == 204
    assert len(env.push.store.all()) == 1  # type: ignore[union-attr]
    env.client.request(
        "DELETE", "/api/push/subscriptions", json={"endpoint": APPLE}, headers=auth()
    )
    assert env.push.store.all() == []  # type: ignore[union-attr]


@pytest.mark.spec("WPN-01")
def test_service_worker_a_la_racine_sans_cache(env: Env) -> None:
    r = env.client.get("/sw.js", headers=auth())
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["cache-control"] == "no-store"
    assert "showNotification" in r.text
    assert '"fetch"' not in r.text  # n'intercepte aucune requête
    assert env.client.get("/sw.js").status_code == 403  # protégé comme le reste


def test_page_d_accueil_charge_les_alertes(env: Env) -> None:
    html = env.client.get("/", headers=auth()).text
    assert 'id="alerts"' in html
    assert "/static/alerts.js" in html


def test_sans_controle_d_acces_tout_le_monde_peut_s_abonner(tmp_path: Path) -> None:
    dev = AppConfig(notifications=CONFIG.notifications)
    e = Env(tmp_path, dev)
    with e.client:
        assert e.client.get("/api/me").json()["alerts"] is True
        assert e.client.post("/api/push/subscriptions", json=Browser().json()).status_code == 201
        (sub,) = e.push.store.all()  # type: ignore[union-attr]
        assert sub.email == ""
        e.client.request("DELETE", "/api/push/subscriptions", json={"endpoint": APPLE})
        assert e.push.store.all() == []  # type: ignore[union-attr]

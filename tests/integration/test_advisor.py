"""Mode conseil dans l'application protégée (spec 009, CSL-13)."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from fluzh.adapters.storage.advisor_sqlite import SqliteAdvisorStore
from fluzh.adapters.storage.settings_sqlite import SqliteSettingsStore
from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.adapters.web.app import create_app
from fluzh.adapters.web.auth import CloudflareAccessVerifier
from fluzh.core.advisor import CoverAdvisor, SchoolCalendarService, WeatherService
from fluzh.core.bus import EventBus
from fluzh.core.config import AppConfig, AuthConfig
from fluzh.core.covers import CoverService
from fluzh.core.live import LiveState
from fluzh.core.nowcast import RainNowcastService
from fluzh.core.rules import Place
from fluzh.core.runtime import Runtime
from fluzh.core.settings import SettingsService, catalog
from tests.access import ALLOWED, AUD, TEAM, FakeJwks, token
from tests.conftest import NOW, fixed_clock
from tests.integration.test_access import Idle
from tests.unit.core.test_advisor import NOEL, Clock, FakeSchool, FakeWeather
from tests.unit.core.test_nowcast import FakePiaf

CONFIG = AppConfig(
    auth=AuthConfig(
        mode="cloudflare_access", team_domain=TEAM, audience=AUD, allowed_emails=ALLOWED
    )
)
AUTH = {"Cf-Access-Jwt-Assertion": token("alice@exemple.fr")}


def client(with_advisor: bool = True, rain: bool = False) -> tuple[TestClient, CoverAdvisor | None]:
    sim = SimulatedCovers({"SIM-1": "Bureau"}, count=2, tick_s=3600)
    bus = EventBus()
    covers = CoverService(sim, bus, retry_delay_s=0)
    settings = SettingsService(SqliteSettingsStore(":memory:"), catalog(CONFIG), clock=fixed_clock)
    advisor = None
    if with_advisor:
        store = SqliteAdvisorStore(":memory:")
        clock = Clock(NOW)  # lundi 7 décembre 2026, 15 h 41 à Paris
        weather = WeatherService(FakeWeather(clock), store, 48.85, 2.35, clock=clock)
        asyncio.run(weather.refresh())
        school = SchoolCalendarService(FakeSchool([NOEL]), store, clock=clock)
        asyncio.run(school.refresh())
        place = Place(48.85, 2.35, CONFIG.tz)
        nowcast = None
        if rain:
            piaf = FakePiaf(clock)
            piaf.rain = {(15, 50): 1.0, (16, 0): 4.0}
            nowcast = RainNowcastService(piaf, store, 48.85, 2.35, clock=clock)
            asyncio.run(nowcast.refresh())
        advisor = CoverAdvisor(
            covers, settings, weather, school, store, place, clock=clock, rain=nowcast
        )
        advisor.tick()
    runtime = Runtime([Idle()], LiveState(), bus, covers=covers, advisor=advisor)
    verifier = CloudflareAccessVerifier(TEAM, AUD, ALLOWED, jwks=FakeJwks())
    app = create_app(CONFIG, runtime, clock=fixed_clock, verifier=verifier, settings=settings)
    return TestClient(app, client=("testclient", 50000)), advisor


@pytest.mark.spec("CSL-13")
def test_derniere_decision_et_prochaine_action_dans_la_liste_des_volets() -> None:
    c, _ = client()
    covers = c.get("/api/covers", headers=AUTH).json()
    first = covers[0]
    assert first["advice"]["rule"] == "P1"
    assert first["advice"]["action"] == "ouvrir"
    assert first["advice"]["since"].startswith("2026-12-07T14:41:17")
    assert first["planned"]["action"] == "fermer"
    assert first["planned"]["rule"] == "P3"
    assert "coucher du soleil" in first["planned"]["reason"]


@pytest.mark.spec("CSL-13")
def test_journal_par_jour_et_par_volet() -> None:
    c, _ = client()
    r = c.get("/api/covers/decisions", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["enabled"] is True
    assert body["calendar_until"] == "2027-01-04"
    assert body["weather_updated"].startswith("2026-12-07T14:41:17")
    assert [(d["cover_id"], d["rule"], d["applied"]) for d in body["decisions"]] == [
        ("SIM-1", "P1", False),
        ("SIM-2", "P1", False),
    ]
    one = c.get("/api/covers/decisions?date=2026-12-07&cover=SIM-2", headers=AUTH).json()
    assert [d["cover_id"] for d in one["decisions"]] == ["SIM-2"]
    other_day = c.get("/api/covers/decisions?date=2026-12-06", headers=AUTH).json()
    assert other_day["decisions"] == []
    assert c.get("/api/covers/decisions?date=hier", headers=AUTH).status_code == 422


@pytest.mark.spec("CSL-14")
def test_sans_coordonnees_message_clair() -> None:
    c, _ = client(with_advisor=False)
    body = c.get("/api/covers/decisions", headers=AUTH).json()
    assert body["enabled"] is False
    assert "location" in body["message"]
    assert c.get("/api/covers", headers=AUTH).json()[0]["advice"] is None


@pytest.mark.spec("CSL-13")
def test_page_du_journal_et_authentification() -> None:
    c, _ = client()
    assert c.get("/api/covers/decisions").status_code in (401, 403)
    assert c.get("/volets/journal").status_code in (401, 403)
    page = c.get("/volets/journal", headers=AUTH)
    assert page.status_code == 200
    assert "Journal des volets" in page.text
    assert c.get("/static/journal.js", headers=AUTH).status_code == 200
    assert 'href="/volets/journal"' in c.get("/", headers=AUTH).text


@pytest.mark.spec("ACT-01")
@pytest.mark.spec("ACT-08")
def test_mode_actif_interrupteur_et_accueil() -> None:
    c, advisor = client()
    assert advisor is not None
    r = c.put(
        "/api/settings",
        json={"volets.mode": "actif"},
        headers={**AUTH, "Origin": "http://testserver"},
    )
    assert r.status_code == 200
    r = c.put(
        "/api/covers/SIM-1/settings",
        json={"auto": True},
        headers={**AUTH, "Origin": "http://testserver"},
    )
    assert r.status_code == 200
    assert r.json()["auto"] is True
    advisor.tick()
    asyncio.run(advisor.apply())
    first, second = c.get("/api/covers", headers=AUTH).json()
    assert first["active"] is True
    assert first["done"]["action"] == "ouvrir"
    assert first["done"]["rule"] == "P1"
    assert second["active"] is False
    assert second["done"] is None
    history = c.get("/api/settings/history", headers=AUTH).json()
    assert history[0]["label"] == "Volet « Bureau » : automatique"


@pytest.mark.spec("PLU-06")
def test_pluie_dans_l_heure_sur_l_accueil() -> None:
    c, _ = client(rain=True)  # 15 h 41 à Paris
    body = c.get("/api/rain/nowcast", headers=AUTH).json()
    assert body["enabled"] is True
    assert body["radar"] is True
    assert body["source"] == "Météo-France"
    assert body["summary"] == "Pluie faible à 15 h 50, pluie modérée à 16 h 00"
    assert len(body["steps"]) == 12
    assert body["steps"][2]["level"] == "pluie faible"
    assert c.get("/", headers=AUTH).text.count("/static/rain.js") == 1


@pytest.mark.spec("PLU-01")
def test_sans_cle_meteo_france() -> None:
    c, _ = client()
    body = c.get("/api/rain/nowcast", headers=AUTH).json()
    assert body["enabled"] is False
    assert "pas de clé Météo-France" in body["message"]
    off, _ = client(with_advisor=False)
    assert off.get("/api/rain/nowcast", headers=AUTH).json()["enabled"] is False


@pytest.mark.spec("PLU-04")
def test_radar_perime_repli_sur_open_meteo_note_au_journal() -> None:
    c, advisor = client(rain=True)
    assert advisor is not None
    assert advisor.rain is not None
    latest = advisor.rain.latest
    assert latest is not None
    advisor.rain.latest = replace(latest, run=latest.run - timedelta(minutes=30))
    body = c.get("/api/rain/nowcast", headers=AUTH).json()
    assert body["radar"] is False
    assert body["source"] == "Open-Meteo"
    assert "Radar Météo-France indisponible" in body["message"]
    advisor.tick()
    assert "pluie dans l'heure Météo-France depuis 15 h 00 : pluie d'après Open-Meteo" in (
        advisor.note
    )


@pytest.mark.spec("PLU-10")
def test_rappel_de_renouvellement_de_la_cle() -> None:
    c, advisor = client(rain=True)
    assert advisor is not None
    assert advisor.rain is not None
    body = c.get("/api/rain/nowcast", headers=AUTH).json()
    assert body["message"] is None
    advisor.rain.expires = NOW + timedelta(days=10)
    body = c.get("/api/rain/nowcast", headers=AUTH).json()
    assert body["radar"] is True
    assert body["message"].startswith("Clé Météo-France à renouveler avant le 17/12/2026")

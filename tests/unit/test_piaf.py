"""Adaptateur Météo-France de la pluie dans l'heure (spec 011, étape 2).

Aucun test n'appelle Internet : la réponse est une vraie réponse de l'API PIAF pour un point
public (Biarritz, 2026-12-11), sans clé ni coordonnées de la maison.
"""

import asyncio
import base64
import io
import json
import logging
import math
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from fluzh.adapters import http
from fluzh.adapters.http import HttpStatusError
from fluzh.adapters.storage.advisor_sqlite import SqliteAdvisorStore
from fluzh.adapters.weather.piaf import PiafNowcast, coverage_url, key_expiry, parse_point
from fluzh.bootstrap import build_rain, meteofrance_key_file
from fluzh.core.config import AppConfig
from fluzh.core.nowcast import RainNowcastService
from fluzh.ports.weather import WeatherUnavailableError
from tests.conftest import FIXTURES

REAL = (FIXTURES / "piaf_point_2026-12-11.xml").read_text(encoding="utf-8")
NOW = datetime(2026, 12, 11, 15, 7, 30, tzinfo=UTC)  # prévision attendue : 14 h 55


def jwt(payload: dict[str, Any]) -> str:
    def part(d: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode()

    return f"{part({'alg': 'RS256'})}.{part(payload)}.c2lnbmF0dXJl"


KEY = jwt({"exp": int(datetime(2029, 12, 10, 21, 0, tzinfo=UTC).timestamp())})


def point(value: str) -> str:
    return REAL.replace("0.07000732421875", value)


class FakeApi:
    """Répond comme l'API : 404 pour une prévision pas encore publiée."""

    def __init__(self, published: datetime, values: dict[int, str] | None = None) -> None:
        self.published = published
        self.values = values or {}
        self.urls: list[str] = []
        self.status: int | None = None

    async def get(self, url: str) -> str:
        self.urls.append(url)
        if self.status is not None:
            raise HttpStatusError(self.status)
        q = parse_qs(urlsplit(url).query)
        stamp = q["coverageid"][0].split("___")[1].removesuffix("Z_PT5M")
        run = datetime.strptime(stamp, "%Y-%m-%dT%H.%M.%S").replace(tzinfo=UTC)
        if run > self.published:
            raise HttpStatusError(404)
        at = datetime.strptime(q["subset"][2], "time(%Y-%m-%dT%H:%M:%SZ)").replace(tzinfo=UTC)
        lead = int((at - run).total_seconds() // 60)
        return point(self.values.get(lead, "0.0"))


def provider(api: FakeApi) -> PiafNowcast:
    return PiafNowcast(KEY, get=api.get, clock=lambda: NOW)


@pytest.mark.spec("PLU-03")
def test_lecture_d_une_vraie_reponse() -> None:
    assert parse_point(REAL) == pytest.approx(0.07000732421875)


@pytest.mark.spec("PLU-03")
@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("<html>erreur</html>", "pas de valeur"),
        (point("abc"), "illisible"),
        (point("-1.0"), "invalide"),
        (point("nan"), "invalide"),
    ],
)
def test_reponse_rejetee(text: str, message: str) -> None:
    with pytest.raises(WeatherUnavailableError, match=message):
        parse_point(text)


@pytest.mark.spec("PLU-02")
@pytest.mark.spec("PLU-03")
def test_derniere_prevision_publiee_et_pas_de_5_minutes() -> None:
    run = datetime(2026, 12, 11, 14, 50, tzinfo=UTC)  # celle de 14 h 55 n'est pas encore là
    api = FakeApi(run, {5: "0.07000732421875", 15: "0.25", 85: "1.0"})
    n = asyncio.run(provider(api).fetch(43.48, -1.56))
    assert n.run == run
    assert n.fetched == NOW
    assert len(n.steps) == 17  # +5 à +85 minutes
    assert n.steps[0].start == run  # la valeur de 14 h 55 couvre 14 h 50 à 14 h 55
    assert n.steps[0].mm_h == 0.84  # 0,07 mm en 5 minutes
    assert n.steps[2].start == run + timedelta(minutes=10)
    assert n.steps[2].mm_h == 3.0
    assert n.steps[-1].start == run + timedelta(minutes=80)
    assert n.steps[-1].mm_h == 12.0
    assert len(api.urls) == 18  # 1 essai refusé + 17 pas
    assert n.at(NOW + timedelta(minutes=60)) is not None  # l'heure qui vient est couverte


@pytest.mark.spec("PLU-02")
def test_au_plus_19_requetes_puis_abandon() -> None:
    api = FakeApi(datetime(2026, 12, 11, 14, 30, tzinfo=UTC))  # rien depuis 25 minutes
    with pytest.raises(WeatherUnavailableError, match="pas de prévision Météo-France publiée"):
        asyncio.run(provider(api).fetch(43.48, -1.56))
    assert len(api.urls) == 3
    api = FakeApi(datetime(2026, 12, 11, 14, 45, tzinfo=UTC))
    n = asyncio.run(provider(api).fetch(43.48, -1.56))
    assert len(api.urls) == 19
    assert n.run == datetime(2026, 12, 11, 14, 45, tzinfo=UTC)


@pytest.mark.spec("PLU-02")
def test_prevision_incomplete() -> None:
    api = FakeApi(datetime(2026, 12, 11, 14, 55, tzinfo=UTC))

    async def get(url: str) -> str:
        if "time(2026-12-11T15:40" in url:
            raise HttpStatusError(404)
        return await api.get(url)

    p = PiafNowcast(KEY, get=get, clock=lambda: NOW)
    with pytest.raises(WeatherUnavailableError, match="incomplète"):
        asyncio.run(p.fetch(43.48, -1.56))


@pytest.mark.spec("PLU-01")
@pytest.mark.parametrize(
    ("status", "message"),
    [
        (401, "clé Météo-France refusée ou expirée"),
        (403, "clé Météo-France refusée ou expirée"),
        (429, "trop de requêtes"),
        (500, "erreur HTTP 500"),
    ],
)
def test_erreurs_http(status: int, message: str) -> None:
    api = FakeApi(NOW)
    api.status = status
    with pytest.raises(WeatherUnavailableError, match=message) as err:
        asyncio.run(provider(api).fetch(43.48, -1.56))
    assert KEY not in str(err.value)
    assert len(api.urls) == 1


@pytest.mark.spec("PLU-02")
def test_meteo_france_injoignable() -> None:
    async def get(url: str) -> str:
        raise OSError("réseau")

    with pytest.raises(WeatherUnavailableError, match="injoignable"):
        asyncio.run(PiafNowcast(KEY, get=get, clock=lambda: NOW).fetch(1, 2))


@pytest.mark.spec("PLU-08")
def test_seuls_le_point_arrondi_et_l_heure_sont_envoyes() -> None:
    api = FakeApi(NOW)
    asyncio.run(provider(api).fetch(48.856613, 2.352222))
    for url in api.urls:
        assert url.startswith("https://api.meteofrance.fr/pro/piaf/1.0/wcs/")
        assert KEY not in url
        q = parse_qs(urlsplit(url).query)
        assert q["subset"][:2] == ["lat(48.86)", "long(2.35)"]
        assert set(q) == {"service", "version", "coverageid", "format", "subset"}
    assert coverage_url(NOW, NOW, 1.234, 5.678) == coverage_url(NOW, NOW, 1.23, 5.68)


@pytest.mark.spec("PLU-01")
def test_cle_seulement_dans_l_en_tete(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[urllib.request.Request] = []

    class FakeResponse(io.BytesIO):
        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *args: object) -> None:
            self.close()

    def urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
        seen.append(request)
        return FakeResponse(REAL.encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    get = http.text_getter({"apikey": KEY})

    async def call() -> str:
        return await get("https://example.test/x")

    assert asyncio.run(call()) == REAL
    assert seen[0].get_header("Apikey") == KEY
    assert KEY not in seen[0].full_url

    def refused(request: urllib.request.Request, timeout: float) -> FakeResponse:
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", refused)
    with pytest.raises(HttpStatusError) as err:
        asyncio.run(call())
    assert err.value.status == 401
    assert str(err.value) == "HTTP 401"
    assert err.value.__cause__ is None


@pytest.mark.spec("PLU-01")
@pytest.mark.parametrize("key", ["", "  \n", "abc def", "abc\x00def"])
def test_cle_mal_formee(key: str) -> None:
    with pytest.raises(ValueError, match="mal formée"):
        PiafNowcast(key)


@pytest.mark.spec("PLU-01")
@pytest.mark.spec("PLU-10")
def test_cle_lue_dans_le_dossier_des_donnees(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config = AppConfig.model_validate({"storage": {"path": str(tmp_path / "fluzh.sqlite")}})
    assert meteofrance_key_file(config) == tmp_path / "meteofrance.key"
    caplog.set_level(logging.INFO)
    assert build_rain(config) is None
    assert "pas de clé Météo-France" in caplog.text
    (tmp_path / "meteofrance.key").write_text(KEY + "\n", encoding="utf-8")
    rain = build_rain(config)
    assert rain is not None
    assert rain.expires == datetime(2029, 12, 10, 21, 0, tzinfo=UTC)
    assert "valable jusqu'au 10/12/2029" in caplog.text
    (tmp_path / "meteofrance.key").write_text("abc def", encoding="utf-8")
    assert build_rain(config) is None
    assert "mal formée" in caplog.text
    assert KEY not in caplog.text
    assert "abc def" not in caplog.text
    other = tmp_path / "ailleurs.key"
    other.write_text("cle-sans-date", encoding="utf-8")
    config = AppConfig.model_validate({"meteofrance": {"key_file": str(other)}})
    rain = build_rain(config)
    assert rain is not None
    assert rain.expires is None


@pytest.mark.spec("PLU-10")
def test_date_d_expiration_de_la_cle() -> None:
    assert key_expiry(KEY) == datetime(2029, 12, 10, 21, 0, tzinfo=UTC)
    padded = KEY.split(".")
    padded[1] = padded[1].rstrip("=") + "=="  # comme les clés du portail
    assert key_expiry(".".join(padded)) == datetime(2029, 12, 10, 21, 0, tzinfo=UTC)
    assert key_expiry("abc") is None
    assert key_expiry("a.!!!.c") is None
    assert key_expiry(jwt({"sub": "x"})) is None
    assert key_expiry(jwt({"exp": math.inf})) is None


@pytest.mark.spec("PLU-10")
def test_rappel_30_jours_avant_l_expiration() -> None:
    expires = datetime(2029, 12, 10, 21, 0, tzinfo=UTC)
    s = RainNowcastService(
        PiafNowcast(KEY, get=FakeApi(NOW).get),
        SqliteAdvisorStore(":memory:"),
        43.48,
        -1.56,
        expires=expires,
    )
    assert s.renew_by(expires - timedelta(days=31)) is None
    assert s.renew_by(expires - timedelta(days=30)) == expires
    assert s.renew_by(expires + timedelta(days=1)) == expires

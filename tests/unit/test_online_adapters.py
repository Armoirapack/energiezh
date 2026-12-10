"""Adaptateurs en ligne du mode conseil : Open-Meteo (CSL-04) et calendrier scolaire (CSL-03).

Aucun test n'appelle Internet : les réponses sont des copies réduites de vraies réponses
(coordonnées de Paris), ou des réponses fabriquées.
"""

import asyncio
import io
import json
import urllib.request
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from fluzh.adapters import http
from fluzh.adapters.school.education import EducationCalendar, calendar_url, parse_holidays
from fluzh.adapters.weather.openmeteo import OpenMeteo, forecast_url, parse_forecast
from fluzh.ports.weather import WeatherUnavailableError
from tests.conftest import FIXTURES

TZ = ZoneInfo("Europe/Paris")
RAW = json.loads((FIXTURES / "openmeteo_2026-12-10.json").read_text(encoding="utf-8"))
FETCHED = datetime(2026, 12, 9, 2, 0, tzinfo=UTC)


@pytest.mark.spec("CSL-04")
def test_lecture_des_previsions() -> None:
    f = parse_forecast(RAW, FETCHED)
    first = RAW["minutely_15"]["time"][0]
    assert f.slots[0].start == datetime.fromtimestamp(first, UTC) - timedelta(minutes=15)
    assert len(f.slots) == 11  # quart d'heure sans code météo ignoré
    assert f.slots[5].rain_mm_h == 5.0  # (1 + 0,25) mm en 15 min
    assert f.daily[1].day == date(2026, 12, 10)  # minuit local
    assert f.daily[1].sunshine_h == 8.5
    assert f.snow_depth_m == 0.0


@pytest.mark.spec("CSL-04")
def test_reponse_inattendue() -> None:
    with pytest.raises(WeatherUnavailableError, match="inattendue"):
        parse_forecast({"minutely_15": {}}, FETCHED)
    empty = {**RAW, "minutely_15": {**RAW["minutely_15"], "time": []}}
    with pytest.raises(WeatherUnavailableError, match="sans prévision"):
        parse_forecast(empty, FETCHED)


@pytest.mark.spec("CSL-14")
def test_seules_les_coordonnees_arrondies_sont_envoyees() -> None:
    urls: list[str] = []

    async def get(url: str) -> Any:
        urls.append(url)
        return RAW

    provider = OpenMeteo("Europe/Paris", get=get, clock=lambda: FETCHED)
    asyncio.run(provider.fetch(48.856613, 2.352222))
    query = parse_qs(urlsplit(urls[0]).query)
    assert (query["latitude"], query["longitude"]) == (["48.86"], ["2.35"])
    assert urls[0].startswith("https://api.open-meteo.com/")
    assert forecast_url(1.234, 5.678, "Europe/Paris") == forecast_url(1.23, 5.68, "Europe/Paris")


@pytest.mark.spec("CSL-04")
@pytest.mark.parametrize(
    ("error", "message"), [(OSError("réseau"), "injoignable"), (ValueError("x"), "illisible")]
)
def test_service_meteo_injoignable(error: Exception, message: str) -> None:
    async def get(url: str) -> Any:
        raise error

    with pytest.raises(WeatherUnavailableError, match=message):
        asyncio.run(OpenMeteo("Europe/Paris", get=get).fetch(1, 2))


ROWS = [
    {
        "description": "Vacances de la Toussaint",
        "population": "-",
        "start_date": "2026-10-16T22:00:00+00:00",
        "end_date": "2026-11-01T23:00:00+00:00",
        "zones": "Zone B",
    },
    {
        "description": "Vacances d'Été",
        "population": "Élèves",
        "start_date": "2027-07-02T22:00:00+00:00",
        "end_date": "2027-09-01T22:00:00+00:00",
    },
    {
        "description": "Vacances d'Été",
        "population": "Enseignants",
        "start_date": "2027-07-02T22:00:00+00:00",
        "end_date": "2027-08-31T22:00:00+00:00",
    },
    {"description": "Sans dates", "population": "-"},
]


@pytest.mark.spec("CSL-03")
def test_lecture_des_vacances() -> None:
    hs = parse_holidays(ROWS + ROWS[:1], TZ)  # chaque académie répète les mêmes dates
    assert [(h.start, h.end, h.label) for h in hs] == [
        (date(2026, 10, 17), date(2026, 11, 2), "Vacances de la Toussaint"),
        (date(2027, 7, 3), date(2027, 9, 2), "Vacances d'Été"),
    ]


@pytest.mark.spec("CSL-03")
def test_calendrier_lu_par_pages_pour_la_zone_b() -> None:
    urls: list[str] = []

    async def get(url: str) -> Any:
        urls.append(url)
        page = int(parse_qs(urlsplit(url).query)["offset"][0]) // 100
        return {"results": ROWS[:1] * 100} if page == 0 else {"results": ROWS[1:]}

    cal = EducationCalendar(TZ, get=get, today=date(2026, 12, 10))
    hs = asyncio.run(cal.fetch())
    assert len(urls) == 2
    assert len(hs) == 2
    where = parse_qs(urlsplit(urls[0]).query)["where"][0]
    assert where == 'zones="Zone B" and end_date>="2025-09-01"'
    assert calendar_url("Zone B", date(2025, 9, 1)).startswith("https://data.education.gouv.fr/")


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def test_lecture_json_hors_de_la_boucle(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    def urlopen(request: Any, timeout: float) -> FakeResponse:
        seen.append((request.full_url, request.get_header("User-agent"), timeout))
        return FakeResponse(b'{"ok": true}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    async def call() -> Any:
        return await http.json_getter(5)("https://exemple.fr/x")

    assert asyncio.run(call()) == {"ok": True}
    assert seen == [("https://exemple.fr/x", http.USER_AGENT, 5)]

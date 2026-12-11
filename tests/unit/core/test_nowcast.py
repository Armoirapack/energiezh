"""Pluie dans l'heure : service, règle C3 et affichage (spec 011)."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from fluzh.adapters.storage.advisor_sqlite import SqliteAdvisorStore
from fluzh.core.nowcast import (
    SOURCE_OPEN_METEO,
    SOURCE_PIAF,
    RainNowcastService,
    nowcast_from_json,
    nowcast_to_json,
    rain_hour,
)
from fluzh.core.rules import assess_climate
from fluzh.domain.weather import Forecast, RainNowcast, RainStep, rain_level
from tests.unit.core.test_rules import PLACE, TZ, S, Sim, forecast, local

STEP = timedelta(minutes=5)


def nowcast(run: datetime, rain: dict[tuple[int, int], float], *, hours: int = 3) -> RainNowcast:
    """Prévision faite à ``run`` : pas de 5 minutes de ``run`` à ``run + hours`` ;
    ``rain`` : {(heure, minute) locales: mm/h}."""
    steps = []
    t = run
    while t < run + timedelta(hours=hours):
        lt = t.astimezone(TZ)
        steps.append(RainStep(t.astimezone(UTC), rain.get((lt.hour, lt.minute), 0.0)))
        t += STEP
    return RainNowcast(run.astimezone(UTC), run.astimezone(UTC), tuple(steps))


def test_mots_de_la_pluie() -> None:
    assert rain_level(0.0) == "sec"
    assert rain_level(0.5) == "pluie faible"
    assert rain_level(2.5) == "pluie modérée"
    assert rain_level(7.5) == "pluie forte"
    assert rain_level(3.0, moderate=4.0) == "pluie faible"  # suit le seuil C3


# ---- règle C3 (PLU-05) ------------------------------------------------------------------

DAY = date(2026, 6, 16)


def fresh(t: datetime) -> Forecast:
    return replace(forecast(DAY), fetched=t)


def radar(rain: dict[tuple[int, int], float]) -> RainNowcast:
    return nowcast(local(DAY, 0), rain, hours=24)


@pytest.mark.spec("PLU-05")
def test_averse_de_10_minutes_que_le_quart_d_heure_ne_voit_pas() -> None:
    shower = radar({(15, 20): 6.0, (15, 25): 6.0})
    sim = Sim(position=100)
    log = sim.run(local(DAY, 12), local(DAY, 20), forecast(DAY), nowcast=lambda t: shower)
    assert log == [("14:20", "C3", "fermer"), ("16:30", "P1", "ouvrir")]
    climate = assess_climate(
        local(DAY, 14, 30), PLACE, fresh(local(DAY, 14, 30)), S, nowcast=shower
    )
    assert climate.rain == "pluie modérée prévue à 15 h 20 (radar Météo-France)"
    during = assess_climate(local(DAY, 15, 22), PLACE, fresh(local(DAY, 15, 22)), S, nowcast=shower)
    assert during.rain == "pluie modérée en cours (6.0 mm/h, radar Météo-France)"


@pytest.mark.spec("PLU-05")
def test_pluie_annoncee_par_open_meteo_mais_pas_par_le_radar() -> None:
    def weather(t: datetime) -> tuple[float, int, float]:
        return (4.0, 63, 15.0) if local(DAY, 15) <= t < local(DAY, 16) else (0.0, 3, 15.0)

    fc = forecast(DAY, weather=weather)
    without = Sim(position=100).run(local(DAY, 12), local(DAY, 20), fc)
    assert ("14:00", "C3", "fermer") in without
    dry = radar({})
    with_radar = Sim(position=100).run(local(DAY, 12), local(DAY, 20), fc, nowcast=lambda t: dry)
    assert with_radar == []


@pytest.mark.spec("PLU-05")
def test_la_pluie_faible_du_radar_ne_ferme_rien() -> None:
    drizzle = radar({(15, m): 1.0 for m in range(0, 60, 5)})
    climate = assess_climate(
        local(DAY, 14, 30), PLACE, fresh(local(DAY, 14, 30)), S, nowcast=drizzle
    )
    assert climate.rain is None


# ---- service (PLU-02, PLU-04, PLU-07, PLU-08) ------------------------------------------


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class FakePiaf:
    def __init__(self, clock: Callable[[], datetime]) -> None:
        self.clock = clock
        self.calls: list[tuple[float, float]] = []
        self.fail = False
        self.rain: dict[tuple[int, int], float] = {}
        self.expires: datetime | None = None

    async def fetch(self, latitude: float, longitude: float) -> RainNowcast:
        self.calls.append((latitude, longitude))
        if self.fail:
            raise OSError("Météo-France injoignable")
        # Une prévision toutes les 5 minutes, disponible 10 minutes après son heure.
        t = self.clock() - timedelta(minutes=10)
        run = t - timedelta(minutes=t.minute % 5, seconds=t.second, microseconds=t.microsecond)
        return nowcast(run, self.rain)


def service(
    now: datetime, store: SqliteAdvisorStore | None = None
) -> tuple[RainNowcastService, FakePiaf, Clock]:
    clock = Clock(now)
    piaf = FakePiaf(clock)
    s = RainNowcastService(
        piaf, store or SqliteAdvisorStore(":memory:"), 48.8567, 2.3522, clock=clock
    )
    return s, piaf, clock


@pytest.mark.spec("PLU-04")
@pytest.mark.spec("PLU-08")
def test_prevision_a_jour_pendant_20_minutes() -> None:
    now = local(DAY, 14).astimezone(UTC)
    s, piaf, _ = service(now)
    assert s.current(now) is None  # rien reçu
    assert asyncio.run(s.refresh())
    assert piaf.calls == [(48.86, 2.35)]  # arrondi à 0,01°
    assert s.current(now) is not None
    assert s.current(now + timedelta(minutes=10)) is not None
    assert s.current(now + timedelta(minutes=11)) is None  # prévision faite 20 min plus tôt


@pytest.mark.spec("PLU-05")
def test_les_pas_passes_des_previsions_precedentes_sont_gardes() -> None:
    now = local(DAY, 15, 30).astimezone(UTC)
    s, piaf, clock = service(now)
    piaf.rain = {(15, 20): 6.0}
    asyncio.run(s.refresh())
    clock.now += timedelta(minutes=30)
    piaf.rain = {}
    asyncio.run(s.refresh())
    current = s.current(clock.now)
    assert current is not None
    step = current.at(local(DAY, 15, 22))
    assert step is not None
    assert step.mm_h == 6.0  # la fin de la pluie reste connue pour la réouverture
    climate = assess_climate(clock.now, PLACE, fresh(clock.now), S, nowcast=current)
    assert climate.rain == "pluie finie à 15 h 25, réouverture à 16 h 25"


@pytest.mark.spec("PLU-07")
def test_derniere_prevision_gardee_dans_la_base() -> None:
    store = SqliteAdvisorStore(":memory:")
    now = local(DAY, 14).astimezone(UTC)
    s, piaf, _ = service(now, store)
    piaf.rain = {(14, 30): 3.0}
    asyncio.run(s.refresh())
    restarted, _, _ = service(now, store)
    assert restarted.latest == s.latest
    n = s.latest
    assert n is not None
    assert nowcast_from_json(nowcast_to_json(n)) == n


def test_cache_illisible_ignore(caplog: pytest.LogCaptureFixture) -> None:
    store = SqliteAdvisorStore(":memory:")
    store.cache_put("pluie", datetime(2026, 6, 16, tzinfo=UTC), "{pas du json")
    s, _, _ = service(local(DAY, 14).astimezone(UTC), store)
    assert s.latest is None
    assert "illisible" in caplog.text


@pytest.mark.spec("PLU-02")
@pytest.mark.spec("PLU-04")
def test_toutes_les_5_minutes_et_attente_croissante_apres_une_erreur(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = Clock(local(DAY, 14).astimezone(UTC))
    piaf = FakePiaf(clock)
    sleeps: list[float] = []
    outcomes = [False, False, False, False, False, True, True]

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == len(outcomes):
            raise asyncio.CancelledError
        piaf.fail = not outcomes[len(sleeps)]

    s = RainNowcastService(
        piaf, SqliteAdvisorStore(":memory:"), 48.85, 2.35, clock=clock, sleep=fake_sleep
    )
    piaf.fail = not outcomes[0]
    caplog.set_level(logging.INFO)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(s.run())
    assert [x / 60 for x in sleeps] == [10, 20, 30, 30, 30, 5, 5]
    assert caplog.text.count("lecture impossible") == 1  # signalé une fois
    assert "répond de nouveau" in caplog.text


# ---- affichage (PLU-06) -----------------------------------------------------------------


@pytest.mark.spec("PLU-06")
def test_heure_qui_vient_d_apres_le_radar() -> None:
    now = local(DAY, 14, 2)
    n = nowcast(local(DAY, 13, 50), {(14, 25): 1.0, (14, 40): 4.0, (14, 45): 8.0})
    hour = rain_hour(now, n, forecast(DAY), TZ)
    assert hour.source == SOURCE_PIAF
    assert len(hour.steps) == 12
    assert hour.steps[0].start == local(DAY, 14, 0).astimezone(UTC)
    assert hour.summary == "Pluie faible à 14 h 25, pluie forte à 14 h 45"
    assert rain_hour(now, nowcast(local(DAY, 13, 50), {}), None, TZ).summary == (
        "Pas de pluie dans l'heure"
    )
    raining = nowcast(local(DAY, 13, 50), {(14, 0): 3.0})
    assert rain_hour(now, raining, None, TZ).summary == "Pluie modérée en ce moment"


@pytest.mark.spec("PLU-04")
@pytest.mark.spec("PLU-06")
def test_repli_sur_open_meteo() -> None:
    def weather(t: datetime) -> tuple[float, int, float]:
        return (3.0, 63, 15.0) if t >= local(DAY, 14, 30) else (0.0, 3, 15.0)

    hour = rain_hour(local(DAY, 14, 2), None, forecast(DAY, weather=weather), TZ)
    assert hour.source == SOURCE_OPEN_METEO
    assert len(hour.steps) == 12  # chaque quart d'heure donne 3 pas de 5 minutes
    assert hour.summary == "Pluie modérée à 14 h 30"
    unknown = rain_hour(local(DAY, 14), None, None, TZ)
    assert unknown.source is None
    assert unknown.steps == []

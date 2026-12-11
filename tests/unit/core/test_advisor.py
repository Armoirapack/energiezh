"""Services du mode conseil : météo, calendrier, journal des décisions (spec 009)."""

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from fluzh.adapters.storage.advisor_sqlite import SqliteAdvisorStore
from fluzh.adapters.storage.settings_sqlite import SqliteSettingsStore
from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.core.advisor import (
    ALL_COVERS,
    CALENDAR_KEY,
    WEATHER_KEY,
    CoverAdvisor,
    PanelSunshine,
    SchoolCalendarService,
    WeatherService,
    forecast_from_json,
    forecast_to_json,
)
from fluzh.core.bus import EventBus
from fluzh.core.config import AppConfig
from fluzh.core.covers import CoverService
from fluzh.core.rules import Place
from fluzh.core.settings import SettingsService, catalog
from fluzh.domain import metrics as m
from fluzh.domain.cover import CoverChanged, CoverState
from fluzh.domain.measurement import Measurement, Unit
from fluzh.domain.notification import Notification
from fluzh.domain.school import Holiday
from fluzh.domain.weather import (
    DailyWeather,
    Forecast,
    SensorKind,
    SensorReading,
    SensorReadings,
    WeatherSlot,
)
from fluzh.ports.advisor import DecisionRecord
from fluzh.ports.weather import WeatherUnavailableError

TZ = ZoneInfo("Europe/Paris")
PLACE = Place(48.8566, 2.3522, TZ)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def sample_forecast(fetched: datetime, *, rain: float = 0.0, tmax: float = 15.0) -> Forecast:
    start = fetched.replace(minute=0, second=0, microsecond=0) - timedelta(hours=12)
    slots = tuple(
        WeatherSlot(start + timedelta(minutes=15 * i), rain, rain / 4, 0.0, 3, 12.0)
        for i in range(4 * 36)
    )
    today = fetched.astimezone(TZ).date()
    return Forecast(fetched, slots, (DailyWeather(today, tmax, 1.0),))


class FakeWeather:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.calls: list[tuple[float, float]] = []
        self.fail = False
        self.rain = 0.0

    async def fetch(self, latitude: float, longitude: float) -> Forecast:
        self.calls.append((latitude, longitude))
        if self.fail:
            raise WeatherUnavailableError("hors ligne")
        return sample_forecast(self.clock(), rain=self.rain)


class FakeSchool:
    def __init__(self, holidays: list[Holiday] | None = None) -> None:
        self.holidays = holidays or []
        self.calls = 0
        self.fail = False

    async def fetch(self) -> list[Holiday]:
        self.calls += 1
        if self.fail:
            raise OSError("hors ligne")
        return self.holidays


NOEL = Holiday(date(2026, 12, 19), date(2027, 1, 4), "Vacances de Noël")


@pytest.mark.spec("CSL-04")
def test_previsions_relues_gardees_et_coordonnees_arrondies(tmp_path: Path) -> None:
    clock = Clock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
    store = SqliteAdvisorStore(tmp_path / "fluzh.sqlite")
    provider = FakeWeather(clock)
    service = WeatherService(provider, store, 48.123456, -3.456789, clock=clock)
    assert service.forecast is None
    assert service.age(clock.now + timedelta(hours=1)) == timedelta(hours=1)
    asyncio.run(service.refresh())
    assert provider.calls == [(48.12, -3.46)]
    assert service.forecast is not None
    # Relu au redémarrage, sans Internet.
    again = WeatherService(FakeWeather(clock), store, 48.12, -3.46, clock=clock)
    assert again.forecast == service.forecast
    assert again.age(clock.now + timedelta(hours=4)) == timedelta(hours=4)
    # Une erreur garde les prévisions précédentes.
    provider.fail = True
    asyncio.run(service.refresh())
    assert service.forecast == again.forecast


@pytest.mark.spec("CSL-04")
def test_cache_illisible_ignore(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    store = SqliteAdvisorStore(":memory:")
    store.cache_put(WEATHER_KEY, datetime(2026, 1, 1, tzinfo=UTC), "{pas du json")
    store.cache_put(CALENDAR_KEY, datetime(2026, 1, 1, tzinfo=UTC), "[[1]]")
    clock = Clock(datetime(2026, 1, 1, tzinfo=UTC))
    assert WeatherService(FakeWeather(clock), store, 0, 0).forecast is None
    assert SchoolCalendarService(FakeSchool(), store).fetched is None
    assert "illisible" in caplog.text


def test_serialisation_des_previsions() -> None:
    f = sample_forecast(datetime(2026, 12, 8, 9, 0, tzinfo=UTC), rain=3.0)
    f = replace(f, snow_depth_m=0.02)
    assert forecast_from_json(forecast_to_json(f)) == f


@pytest.mark.spec("CSL-03")
def test_calendrier_relu_chaque_semaine_et_garde(tmp_path: Path) -> None:
    clock = Clock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
    store = SqliteAdvisorStore(tmp_path / "fluzh.sqlite")
    school = FakeSchool([NOEL])
    service = SchoolCalendarService(school, store, clock=clock)
    assert asyncio.run(service.refresh())
    assert service.calendar.holidays == (NOEL,)
    again = SchoolCalendarService(FakeSchool(), store, clock=clock)
    assert again.calendar.holidays == (NOEL,)
    assert again.fetched == clock.now.replace(microsecond=0)
    # Réponse vide ou erreur : le cache reste.
    assert not asyncio.run(again.refresh())
    school.fail = True
    assert not asyncio.run(service.refresh())
    assert service.calendar.holidays == (NOEL,)


@pytest.mark.spec("CSL-03")
def test_boucle_du_calendrier() -> None:
    clock = Clock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
    school = FakeSchool([NOEL])
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 1:
            clock.now += timedelta(days=7)  # une semaine plus tard, mais hors ligne
            school.fail = True
        else:
            raise asyncio.CancelledError

    service = SchoolCalendarService(
        school, SqliteAdvisorStore(":memory:"), clock=clock, sleep=fake_sleep
    )
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(service.run())
    assert school.calls == 2
    assert sleeps[0] == pytest.approx(timedelta(days=7).total_seconds())
    assert sleeps[1] == pytest.approx(timedelta(hours=6).total_seconds())  # nouvel essai


# ---- conseil ---------------------------------------------------------------------


class Env:
    def __init__(self, now: datetime, *, profile: str | None = None) -> None:
        self.clock = Clock(now)
        self.sim = SimulatedCovers({"SIM-1": "Chambre", "SIM-2": "Bureau"}, count=2)
        self.bus = EventBus()
        self.covers = CoverService(self.sim, self.bus, retry_delay_s=0, clock=self.clock)
        self.settings = SettingsService(
            SqliteSettingsStore(":memory:"), catalog(AppConfig()), clock=self.clock
        )
        if profile:
            self.settings.update_cover("SIM-1", {"profile": profile}, "a@b.fr", "Chambre")
        self.store = SqliteAdvisorStore(":memory:")
        self.weather_provider = FakeWeather(self.clock)
        self.weather = WeatherService(
            self.weather_provider, self.store, PLACE.latitude, PLACE.longitude, clock=self.clock
        )
        self.school = SchoolCalendarService(FakeSchool([NOEL]), self.store, clock=self.clock)
        asyncio.run(self.school.refresh())
        self.sensors = SensorReadings()
        self.advisor = CoverAdvisor(
            self.covers,
            self.settings,
            self.weather,
            self.school,
            self.store,
            PLACE,
            sensors=self,
            clock=self.clock,
        )
        self.bus.add_listener(self.advisor.on_event)

    def readings(self) -> SensorReadings:
        return self.sensors

    def journal(self) -> list[DecisionRecord]:
        day = self.clock.now - timedelta(days=2)
        return self.advisor.journal(day, self.clock.now + timedelta(days=1))

    def at(self, hh: int, mm: int = 0) -> None:
        self.clock.now = datetime.combine(
            self.clock.now.astimezone(TZ).date(),
            datetime.min.time().replace(hour=hh, minute=mm),
            TZ,
        ).astimezone(UTC)


def move(env: Env, cover_id: str, position: int) -> None:
    """Un mouvement à la main, passé par le service des volets et le bus."""
    env.sim._on_change = env.covers._on_change
    asyncio.run(env.covers.set_position(cover_id, position, "a@b.fr"))
    env.sim.step(60)


@pytest.mark.spec("CSL-11")
def test_une_decision_n_est_notee_que_lorsqu_elle_change() -> None:
    env = Env(datetime(2026, 12, 8, 6, 0, tzinfo=TZ).astimezone(UTC))  # mardi
    asyncio.run(env.weather.refresh())
    env.advisor.tick()
    assert env.journal() == []  # nuit, volets fermés : rien à faire
    env.at(10)
    asyncio.run(env.weather.refresh())
    env.advisor.tick()
    env.at(10, 1)
    env.advisor.tick()
    env.at(10, 2)
    env.advisor.tick()
    records = env.journal()
    assert [(r.cover_id, r.rule, r.action, r.position, r.applied) for r in records] == [
        ("SIM-1", "P1", "ouvrir", 100, False),
        ("SIM-2", "P1", "ouvrir", 100, False),
    ]
    assert records[0].cover_name == "Chambre"
    assert records[0].reason.startswith("lever du soleil")
    advice = env.advisor.advice("SIM-1")
    assert advice.decision is not None
    assert advice.since == datetime(2026, 12, 8, 10, 0, tzinfo=TZ)
    assert advice.planned is not None
    assert advice.planned.action == "fermer"
    assert env.advisor.advice("inconnu").decision is None


@pytest.mark.spec("CSL-12")
def test_le_mode_conseil_ne_bouge_aucun_volet() -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))
    asyncio.run(env.weather.refresh())
    for minute in range(30):
        env.at(10, minute)
        env.advisor.tick()
    assert [c.target for c in env.sim.covers()] == [0, 0]
    assert all(not r.applied for r in env.journal())


@pytest.mark.spec("CSL-08")
def test_mouvement_a_la_main_note_et_programme_suspendu() -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))
    asyncio.run(env.weather.refresh())
    env.advisor.tick()
    env.at(10, 5)
    move(env, "SIM-1", 100)  # quelqu'un ouvre
    env.at(10, 6)
    env.advisor.tick()
    env.at(11)
    move(env, "SIM-1", 0)  # puis referme
    env.advisor.tick()
    rows = [(r.cover_id, r.rule, r.action) for r in env.journal() if r.cover_id == "SIM-1"]
    assert rows == [
        ("SIM-1", "P1", "ouvrir"),
        ("SIM-1", "main", "ouvrir"),
        ("SIM-1", "main", "fermer"),
        ("SIM-1", "T1", "attendre"),
    ]
    main = [r for r in env.journal() if r.rule == "main"]
    assert all(r.applied for r in main)


def test_evenements_ignores() -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))
    state = CoverState("SIM-9", "x", 0, 0)
    env.advisor.on_event(CoverChanged(env.clock(), state))  # premier état connu
    env.advisor.on_event(CoverChanged(env.clock(), replace(state, position=10)))  # même cible
    env.advisor.on_event(CoverChanged(env.clock(), replace(state, target=None)))
    assert env.journal() == []


@pytest.mark.spec("CSL-04")
def test_meteo_inconnue_signalee_une_fois_dans_le_journal() -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))
    env.advisor.tick()
    env.at(10, 1)
    env.advisor.tick()
    notes = [r for r in env.journal() if r.cover_id == ALL_COVERS]
    assert len(notes) == 1
    assert notes[0].reason == "météo encore inconnue : aucune règle climat"
    assert env.advisor.status()["message"] == notes[0].reason
    asyncio.run(env.weather.refresh())
    env.at(10, 2)
    env.advisor.tick()
    assert env.advisor.note == ""
    # Filtre par volet : les notes communes restent visibles.
    assert notes[0] in env.advisor.journal(
        env.clock.now - timedelta(hours=1), env.clock.now, "SIM-1"
    )


@pytest.mark.spec("CSL-03")
def test_calendrier_inconnu_signale_t4() -> None:
    env = Env(datetime(2027, 3, 9, 10, 0, tzinfo=TZ).astimezone(UTC), profile="chambre")
    asyncio.run(env.weather.refresh())
    env.advisor.tick()
    note = env.advisor.note
    assert "calendrier scolaire inconnu" in note
    sim1 = [r for r in env.journal() if r.cover_id == "SIM-1"]
    assert sim1 == []  # chambre : jour sans école par défaut (T4), ouverture à midi
    planned = env.advisor.advice("SIM-1").planned
    assert planned is not None
    assert (planned.rule, planned.reason) == ("P2", "chambre, calendrier scolaire inconnu")


@pytest.mark.spec("CSL-05")
def test_capteur_de_pluie_garde_le_volet_ferme_apres_l_averse() -> None:
    env = Env(datetime(2026, 12, 8, 11, 0, tzinfo=TZ).astimezone(UTC))
    asyncio.run(env.weather.refresh())
    reading = SensorReading(SensorKind.RAIN, 6.0, env.clock())
    env.sensors = SensorReadings({SensorKind.RAIN: reading})
    env.advisor.tick()
    env.at(11, 10)
    env.sensors = SensorReadings(
        {SensorKind.RAIN: SensorReading(SensorKind.RAIN, 0.0, env.clock())}
    )
    env.advisor.tick()
    assert env.advisor.advice("SIM-1").decision is not None
    assert "pluie finie à 11 h 00" in env.advisor.advice("SIM-1").decision.reason  # type: ignore[union-attr]


@pytest.mark.spec("CSL-11")
def test_journal_garde_un_an(tmp_path: Path) -> None:
    store = SqliteAdvisorStore(tmp_path / "fluzh.sqlite")
    old = DecisionRecord(datetime(2025, 1, 1, tzinfo=UTC), "A", "a", "P1", "ouvrir", 100, "", False)
    new = replace(old, ts=datetime(2026, 12, 8, tzinfo=UTC))
    store.add(old, keep_since=datetime(2024, 1, 1, tzinfo=UTC))
    store.add(new, keep_since=new.ts - timedelta(days=365))
    assert store.decisions(datetime(2020, 1, 1, tzinfo=UTC), datetime(2030, 1, 1, tzinfo=UTC)) == [
        new
    ]
    assert store.cache_get("absent") is None


def test_erreur_d_ecriture_du_journal(caplog: pytest.LogCaptureFixture) -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))

    class Broken(SqliteAdvisorStore):
        def add(self, record: DecisionRecord, keep_since: datetime) -> None:
            raise OSError("disque plein")

    env.advisor._store = Broken(":memory:")
    with caplog.at_level(logging.ERROR):
        env.advisor.tick()
    assert "écriture impossible" in caplog.text


def test_boucle_du_conseil_survit_a_une_erreur(caplog: pytest.LogCaptureFixture) -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))
    calls = 0

    def boom() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("bug")

    env.advisor.tick = boom  # type: ignore[method-assign]
    env.advisor._interval = 0
    env.advisor._startup_wait_s = 1.0  # météo jamais lue : attente puis évaluation quand même

    async def scenario() -> None:
        task = asyncio.create_task(env.advisor.run())
        while calls < 2:
            await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
    assert "évaluation impossible" in caplog.text


def test_boucle_de_la_meteo() -> None:
    clock = Clock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
    provider = FakeWeather(clock)
    service = WeatherService(
        provider, SqliteAdvisorStore(":memory:"), 1, 2, clock=clock, interval=timedelta(0)
    )

    async def scenario() -> None:
        task = asyncio.create_task(service.run())
        while len(provider.calls) < 2:
            await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
    assert service.forecast is not None


def test_au_demarrage_le_conseil_attend_la_meteo_et_le_calendrier() -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))
    assert env.advisor.ready() is False  # calendrier lu, météo pas encore
    asyncio.run(env.weather.refresh())
    assert env.advisor.ready()


@pytest.mark.spec("CSL-16")
def test_moyenne_des_panneaux_sur_15_minutes() -> None:
    panels = PanelSunshine()
    t0 = datetime(2026, 6, 16, 9, 0, tzinfo=UTC)
    assert panels.average(t0) is None
    for minute in range(15):
        watts = 200.0 if minute == 7 else 1500.0  # un nuage passe une minute
        panels.add(t0 + timedelta(minutes=minute), watts)
    avg = panels.average(t0 + timedelta(minutes=14))
    assert avg is not None
    assert avg > 1200  # le nuage de passage ne suffit pas à changer d'avis
    # Les mesures de plus de 15 minutes sont oubliées.
    panels.add(t0 + timedelta(minutes=30), 300.0)
    assert panels.average(t0 + timedelta(minutes=30)) == 300.0
    # Onduleur muet depuis plus de 5 minutes (nuit, panne) : pas de mesure.
    assert panels.average(t0 + timedelta(minutes=36)) is None


@pytest.mark.spec("CSL-16")
def test_le_conseil_lit_la_production_de_l_onduleur() -> None:
    env = Env(datetime(2026, 12, 8, 10, 0, tzinfo=TZ).astimezone(UTC))
    env.advisor._production = "deye"
    now = env.clock()
    env.bus.publish(Measurement(now, "deye", m.POWER_AC, 1300.0, Unit.WATT))
    env.bus.publish(Measurement(now, "deye", m.ENERGY_TODAY, 5.0, Unit.KILOWATT_HOUR))
    env.bus.publish(Measurement(now, "linky", m.POWER_AC, 9999.0, Unit.WATT))
    assert env.advisor.panels.average(now) == 1300.0


@pytest.mark.spec("PRD-10")
def test_le_plein_soleil_se_juge_sur_le_panneau_le_plus_productif() -> None:
    env = Env(datetime(2026, 7, 8, 9, 0, tzinfo=TZ).astimezone(UTC))
    env.advisor._production = "deye"
    now = env.clock()
    # Ombre de l'arbre sur les panneaux 1 et 2 ; 3 et 4 en plein soleil (400 W chacun).
    for n, (volts, amps) in enumerate([(30.0, 1.0), (30.0, 2.0), (40.0, 10.0), (40.0, 9.5)], 1):
        env.bus.publish(Measurement(now, "deye", m.pv_voltage(n), volts, Unit.VOLT))
        env.bus.publish(Measurement(now, "deye", m.pv_current(n), amps, Unit.AMPERE))
    # La production totale (ombre comprise) ne remplace pas la mesure par panneau.
    env.bus.publish(Measurement(now, "deye", m.POWER_AC, 850.0, Unit.WATT))
    assert env.advisor.panels.average(now) == 1600.0
    # Sans mesure par panneau récente, retour à la production totale.
    later = now + timedelta(minutes=30)
    env.bus.publish(Measurement(later, "deye", m.POWER_AC, 700.0, Unit.WATT))
    assert env.advisor.panels.average(later) == 700.0


# ---- mode actif (spec 012) --------------------------------------------------------

SCHOOL_DAY = date(2026, 12, 8)  # mardi, jour d'école


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[Notification] = []

    def send(self, n: Notification) -> None:
        self.sent.append(n)


def active_env(*auto: str, mode: str = "actif") -> Env:
    env = Env(datetime.combine(SCHOOL_DAY, datetime.min.time(), TZ).astimezone(UTC))
    env.sim._on_change = env.covers._on_change
    env.settings.update({"volets.mode": mode}, "a@b.fr")
    for cid in auto:
        env.settings.update_cover(cid, {"auto": True}, "a@b.fr", cid)
    return env


def minute(env: Env, hh: int, mm: int = 0) -> None:
    """Une minute de Fluzh : décision, commandes, puis les volets avancent."""
    env.at(hh, mm)
    env.advisor.tick()
    asyncio.run(env.advisor.apply())
    env.sim.step(60)


def position(env: Env, cover_id: str) -> int | None:
    return env.covers.get(cover_id).position


@pytest.mark.spec("ACT-02")
@pytest.mark.spec("ACT-03")
@pytest.mark.spec("ACT-04")
@pytest.mark.spec("ACT-09")
def test_a_b_volet_automatique_ouvert_au_lever_et_ferme_le_soir() -> None:
    env = active_env("SIM-2")
    minute(env, 7)
    assert position(env, "SIM-2") == 0
    minute(env, 9, 30)
    assert position(env, "SIM-2") == 100  # (a) ouvert par Fluzh
    assert position(env, "SIM-1") == 0  # (b) pas automatique : rien
    minute(env, 9, 31)
    minute(env, 18)
    assert position(env, "SIM-2") == 0
    records = env.journal()
    bureau = [(r.rule, r.action, r.applied) for r in records if r.cover_id == "SIM-2"]
    assert bureau == [("P1", "ouvrir", True), ("P3", "fermer", True)]  # aucun « main »
    chambre = [(r.rule, r.applied) for r in records if r.cover_id == "SIM-1"]
    assert chambre == [("P1", False)]  # resté fermé : rien à fermer le soir
    assert env.advisor.active("SIM-2")
    assert not env.advisor.active("SIM-1")
    done = env.advisor.advice("SIM-2").done
    assert done is not None
    assert done.decision.rule == "P3"


@pytest.mark.spec("ACT-02")
@pytest.mark.spec("ACT-09")
def test_c_mode_conseil_aucune_commande() -> None:
    env = active_env("SIM-1", "SIM-2", mode="conseil")
    minute(env, 9, 30)
    assert position(env, "SIM-1") == 0
    assert position(env, "SIM-2") == 0
    assert not env.advisor.active("SIM-2")
    assert all(not r.applied for r in env.journal())


@pytest.mark.spec("ACT-04")
@pytest.mark.spec("ACT-09")
def test_d_ouvert_a_la_main_le_soir_programme_suspendu() -> None:
    env = active_env("SIM-2")
    minute(env, 9, 30)
    minute(env, 18)
    assert position(env, "SIM-2") == 0
    env.at(22)
    move(env, "SIM-2", 100)
    for hh in (22, 23):
        for mm in (1, 30):
            minute(env, hh, mm)
    assert position(env, "SIM-2") == 100
    assert env.journal()[-1].rule == "T1"


@pytest.mark.spec("ACT-05")
@pytest.mark.spec("ACT-09")
def test_e_hub_qui_refuse_journal_alerte_et_abandon() -> None:
    env = active_env("SIM-2")
    notifier = FakeNotifier()
    env.advisor._notifier = notifier
    minute(env, 7)
    env.sim.fail_next(1000)
    for mm in range(30, 40):
        minute(env, 9, mm)
    assert position(env, "SIM-2") == 0
    reasons = [r.reason for r in env.journal() if r.cover_id == "SIM-2"]
    assert len(reasons) == 2
    assert "refusée par le hub" in reasons[0]
    assert "abandonnée" in reasons[1]
    assert len(notifier.sent) == 1  # une alerte par heure au plus
    assert "Bureau" in notifier.sent[0].title
    assert 1000 - env.sim._failures == 4 * 3  # 1 + 3 tentatives, 3 essais chacune


@pytest.mark.spec("ACT-07")
def test_volet_injoignable_la_decision_attend() -> None:
    env = active_env("SIM-2")
    state = env.sim._states["SIM-2"]
    minute(env, 7)
    env.sim._states["SIM-2"] = replace(state, available=False)
    minute(env, 9, 30)
    assert env.sim._states["SIM-2"].target == 0  # aucune commande
    env.sim._states["SIM-2"] = replace(state, available=True)
    minute(env, 9, 31)
    assert position(env, "SIM-2") == 100


@pytest.mark.spec("ACT-09")
def test_f_allumage_en_cours_de_journee() -> None:
    env = active_env()
    minute(env, 14)
    assert position(env, "SIM-2") == 0
    env.settings.update_cover("SIM-2", {"auto": True}, "a@b.fr", "Bureau")
    minute(env, 14, 1)
    assert position(env, "SIM-2") == 100


@pytest.mark.spec("ACT-06")
@pytest.mark.spec("ACT-09")
def test_g_retour_en_conseil_plus_rien() -> None:
    env = active_env("SIM-2")
    minute(env, 7)
    minute(env, 9, 30)
    assert position(env, "SIM-2") == 100
    env.settings.update({"volets.mode": "conseil"}, "a@b.fr")
    minute(env, 18)
    assert position(env, "SIM-2") == 100
    assert not env.advisor.active("SIM-2")


@pytest.mark.spec("ACT-07")
def test_aucune_commande_au_premier_passage_apres_un_demarrage() -> None:
    env = active_env("SIM-2")
    minute(env, 14)  # Fluzh vient de démarrer : il a oublié les mouvements à la main
    assert position(env, "SIM-2") == 0
    minute(env, 14, 1)
    assert position(env, "SIM-2") == 0  # la décision n'a pas changé : il attend
    minute(env, 18)
    minute(env, 18, 1)
    assert position(env, "SIM-2") == 0

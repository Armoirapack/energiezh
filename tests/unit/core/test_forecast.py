"""Prévision de la production des panneaux et bilans en euros (spec 010)."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from fluzh.adapters.storage.forecast_sqlite import SqliteForecastStore
from fluzh.adapters.storage.settings_sqlite import SqliteSettingsStore
from fluzh.adapters.storage.sqlite import SqliteHistoryStore
from fluzh.core.config import AppConfig
from fluzh.core.forecast import ProductionForecastService, panel_curves
from fluzh.core.history import HistoryService
from fluzh.core.rules import Place
from fluzh.core.settings import SettingsError, SettingsService, catalog
from fluzh.core.solar import (
    HourPair,
    PanelSettings,
    by_day,
    forecast_hours,
    learn_correction,
    model_power,
    suspect_hours,
)
from fluzh.core.stats import Period
from fluzh.core.tariffs import Money, Tariffs
from fluzh.domain import metrics as m
from fluzh.domain.weather import HourForecast, Irradiance, IrradianceHour
from fluzh.ports.store import Reading, Sample

TZ = ZoneInfo("Europe/Paris")
PLACE = Place(48.0, -3.0, TZ)
PANELS = PanelSettings()


def local(d: date, hour: int, minute: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=TZ)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def sunny_day(d: date, peak: float = 800.0, temp: float = 15.0) -> list[IrradianceHour]:
    """Rayonnement en cloche de 8 h à 18 h (heures locales)."""
    out = []
    for h in range(24):
        g = max(0.0, peak * (1 - abs(h - 13) / 5)) if 8 <= h <= 18 else 0.0
        out.append(IrradianceHour(local(d, h).astimezone(UTC), g, temp))
    return out


class FakeIrradiance:
    def __init__(self, clock: Clock, *, fail: bool = False) -> None:
        self.clock = clock
        self.calls: list[tuple[float, float, int, int]] = []
        self.fail = fail

    async def fetch(self, latitude: float, longitude: float, tilt: int, azimuth: int) -> Irradiance:
        self.calls.append((latitude, longitude, tilt, azimuth))
        if self.fail:
            raise OSError("hors ligne")
        today = self.clock().astimezone(TZ).date()
        hours = [h for k in range(4) for h in sunny_day(today + timedelta(days=k))]
        return Irradiance(self.clock(), tuple(hours))


def settings_service(clock: Clock) -> SettingsService:
    return SettingsService(SqliteSettingsStore(":memory:"), catalog(AppConfig()), clock=clock)


# ---- PRD-01, EUR-01 : réglages ------------------------------------------------------


@pytest.mark.spec("PRD-01")
def test_reglages_des_panneaux_et_valeurs_de_depart() -> None:
    s = settings_service(Clock(datetime(2026, 12, 10, tzinfo=UTC)))
    p = PanelSettings.from_values(s.values())
    assert p == PanelSettings(2.0, 45, 136, 2000)
    s.update({"panneaux.inclinaison": 30}, "a@b.fr")
    assert PanelSettings.from_values(s.values()).tilt == 30
    with pytest.raises(SettingsError):
        s.update({"panneaux.inclinaison": 120}, "a@b.fr")


@pytest.mark.spec("EUR-01")
@pytest.mark.spec("EUR-07")
def test_tarifs_dates_controles_et_journalises() -> None:
    s = settings_service(Clock(datetime(2026, 12, 10, tzinfo=UTC)))
    assert s.get("tarifs.liste") == []
    rows: list[dict[str, Any]] = [
        {"start": "2027-02-01", "price": 0.15, "label": "Nouvelle offre"},
        {"start": "2026-04-01", "price": 0.25, "label": ""},
    ]
    s.update({"tarifs.liste": rows}, "a@b.fr")
    stored = s.get("tarifs.liste")
    assert isinstance(stored, list)
    assert [r["start"] for r in stored if isinstance(r, dict)] == ["2026-04-01", "2027-02-01"]
    assert s.history()[0].key == "tarifs.liste"
    t = Tariffs.from_value(stored)
    assert t.on(date(2026, 3, 31)) is None
    assert t.on(date(2026, 12, 10)).price == 0.25  # type: ignore[union-attr]
    assert t.on(date(2027, 3, 1)).label == "Nouvelle offre"  # type: ignore[union-attr]
    bad: list[list[dict[str, Any]]] = [
        [{"start": "2026-04-01", "price": 0.1}, {"start": "2026-04-01", "price": 0.2}],
        [{"start": "2026-04-01", "price": 0}],
        [{"start": "2026-04-01", "price": 3}],
        [{"start": "01/04/2026", "price": 0.1}],
        [{"start": "2026-04-01", "price": 0.1, "label": "x" * 61}],
    ]
    for value in bad:
        with pytest.raises(SettingsError):
            s.update({"tarifs.liste": value}, "a@b.fr")


# ---- PRD-03 : modèle ------------------------------------------------------------------


@pytest.mark.spec("PRD-03")
def test_modele_calcule_a_la_main() -> None:
    t = datetime(2026, 4, 20, 11, tzinfo=UTC)
    # Grand soleil de printemps : 1 050 W/m², air à 15 °C -> cellule 41,25 °C.
    spring = model_power(IrradianceHour(t, 1050, 15), PANELS)
    assert spring == pytest.approx(2000 * 1.05 * 0.95 * (1 - 0.004 * 16.25))
    assert 1850 < spring < 1950  # le pic constaté, environ 1 900 W
    assert model_power(IrradianceHour(t, 0, 10), PANELS) == 0  # nuit
    covered = model_power(IrradianceHour(t, 100, 10), PANELS)
    assert covered == pytest.approx(2000 * 0.1 * 0.95 * (1 - 0.004 * (12.5 - 25)))
    # Chaleur : moins de production à rayonnement égal.
    assert model_power(IrradianceHour(t, 800, 35), PANELS) < model_power(
        IrradianceHour(t, 800, 5), PANELS
    )
    # Plafond de l'onduleur.
    big = PanelSettings(3.0, 45, 136, 2000)
    assert model_power(IrradianceHour(t, 1100, 0), big) == 2000


# ---- PRD-04, PRD-07 : correction et heures suspectes --------------------------------


def pairs_for(days: int, today: date, ratio: float, hour: int = 12) -> list[HourPair]:
    return [
        HourPair(local(today - timedelta(days=k), hour).astimezone(UTC), 1000.0, 1000.0 * ratio)
        for k in range(1, days + 1)
    ]


@pytest.mark.spec("PRD-04")
def test_correction_apprise_bornee_et_neutre_au_debut() -> None:
    today = date(2026, 7, 10)
    assert learn_correction(pairs_for(6, today, 0.5), TZ, today) == {}  # moins de 7 jours
    assert learn_correction(pairs_for(10, today, 0.5), TZ, today) == {12: 0.5}
    assert learn_correction(pairs_for(10, today, 0.1), TZ, today) == {12: 0.3}
    assert learn_correction(pairs_for(10, today, 3.0), TZ, today) == {12: 1.5}
    # Au-delà de 30 jours : oublié.
    old = pairs_for(40, today, 0.5)[30:]
    assert learn_correction(old, TZ, today) == {}
    # Ombre du matin : seule l'heure concernée est corrigée.
    morning = pairs_for(10, today, 0.6, hour=9) + pairs_for(10, today, 1.0, hour=13)
    assert learn_correction(morning, TZ, today) == {9: 0.6, 13: 1.0}
    irr = Irradiance(datetime(2026, 7, 10, tzinfo=UTC), (IrradianceHour(local(today, 9), 500, 20),))
    (h,) = forecast_hours(irr, PANELS, {9: 0.6}, TZ)
    assert h.watts == pytest.approx(round(model_power(irr.hours[0], PANELS) * 0.6, 1))


@pytest.mark.spec("PRD-07")
def test_production_nulle_malgre_le_soleil() -> None:
    d = date(2027, 1, 15)
    pairs = [HourPair(local(d, h).astimezone(UTC), 800.0, 0.0) for h in (10, 11, 12)]
    assert suspect_hours(pairs, TZ) == {p.start for p in pairs}
    assert suspect_hours(pairs[:1], TZ) == set()  # une heure seule : nuage
    early = [HourPair(local(d, h).astimezone(UTC), 800.0, 0.0) for h in (8, 9)]
    assert suspect_hours(early, TZ) == set()  # hors 10 h - 16 h
    weak = [HourPair(local(d, h).astimezone(UTC), 400.0, 0.0) for h in (11, 12)]
    assert suspect_hours(weak, TZ) == set()
    # Écartées de la correction.
    today = d + timedelta(days=1)
    snowy = pairs_for(10, today, 0.9) + [
        HourPair(local(d, 12).astimezone(UTC) + timedelta(hours=k), 800.0, 0.0) for k in (0, 1)
    ]
    assert learn_correction(snowy, TZ, today)[12] == pytest.approx(0.9)


@pytest.mark.spec("PRD-08")
def test_meilleur_creneau_de_trois_heures() -> None:
    d = date(2026, 7, 10)
    hours = [
        HourForecast(local(d, h).astimezone(UTC), w)
        for h, w in [(9, 100), (10, 500), (11, 900), (12, 1000), (13, 800), (14, 200)]
    ]
    (day,) = by_day(hours, TZ)
    assert day.kwh == 3.5
    assert day.best_start == local(d, 11).astimezone(UTC)
    assert day.best_kwh == 2.7


# ---- service : PRD-02, PRD-05, PRD-06 -------------------------------------------------


class Env:
    def __init__(self, now: datetime, tmp: Path | None = None, fail: bool = False) -> None:
        self.clock = Clock(now)
        self.settings = settings_service(self.clock)
        self.history_store = SqliteHistoryStore(":memory:")
        self.history = HistoryService(self.history_store, TZ, clock=self.clock)
        self.store = SqliteForecastStore(tmp / "f.sqlite" if tmp else ":memory:")
        self.provider = FakeIrradiance(self.clock, fail=fail)
        self.service = self.make()

    def make(self) -> ProductionForecastService:
        return ProductionForecastService(
            self.provider, self.store, self.settings, PLACE, self.history, clock=self.clock
        )


@pytest.mark.spec("PRD-02")
def test_rayonnement_relu_chaque_heure_et_garde(tmp_path: Path) -> None:
    env = Env(local(date(2026, 7, 10), 10).astimezone(UTC), tmp_path)
    s = env.service
    assert s.due()
    asyncio.run(s.refresh())
    assert env.provider.calls == [(48.0, -3.0, 45, 136)]
    assert not s.due()
    assert len(s.days()) == 4
    env.clock.now += timedelta(hours=1)
    assert s.due()
    # Changer l'inclinaison relit tout de suite.
    env.clock.now -= timedelta(minutes=30)
    env.settings.update({"panneaux.inclinaison": 30}, "a@b.fr")
    assert s.due()
    # Sans Internet : la dernière météo gardée sert encore, même après redémarrage.
    env.provider.fail = True
    asyncio.run(s.refresh())
    restarted = env.make()
    assert restarted.irradiance == s.irradiance
    assert restarted.days()[0].kwh > 0


@pytest.mark.spec("PRD-05")
def test_prevision_du_lendemain_gardee_a_20_h() -> None:
    day = date(2026, 7, 10)
    env = Env(local(day, 19, 59).astimezone(UTC))
    asyncio.run(env.service.refresh())
    env.service.snapshot_if_due()
    assert env.store.snapshot(day + timedelta(days=1)) == []
    env.clock.now = local(day, 20, 0).astimezone(UTC)
    env.service.snapshot_if_due()
    kept = env.store.snapshot(day + timedelta(days=1))
    assert len(kept) == 24
    # Gardée telle quelle : une nouvelle météo ne la change pas.
    env.provider.clock = Clock(env.clock.now)
    env.clock.now += timedelta(hours=1)
    env.service.snapshot_if_due()
    assert env.store.snapshot(day + timedelta(days=1)) == kept


@pytest.mark.spec("PRD-06")
def test_comparaison_prevu_et_produit() -> None:
    day = date(2026, 7, 10)
    env = Env(local(day + timedelta(days=1), 9).astimezone(UTC))
    hours = [
        HourForecast(local(day, h).astimezone(UTC), 1000.0 if 11 <= h <= 13 else 0.0)
        for h in range(24)
    ]
    env.store.save_snapshot(day, hours, local(day - timedelta(days=1), 20), keep_since=day)
    samples = [
        Sample(local(day, h, mm), "deye", m.POWER_AC, 900.0, 900.0, 900.0, 1, "W")
        for h in (11, 12, 13)
        for mm in range(0, 60, 10)
    ]
    readings = [
        Reading(local(day - timedelta(days=1), 23), "deye", m.ENERGY_TOTAL, 100.0, "kWh"),
        Reading(local(day, 23), "deye", m.ENERGY_TOTAL, 102.7, "kWh"),
    ]
    env.history_store.write(samples, readings)
    c = env.service.comparison(day)
    assert c.forecast_kwh == 3.0
    assert c.actual_kwh == pytest.approx(2.7)
    assert c.error_pct == -10.0
    by_hour = {p.start.astimezone(TZ).hour: p for p in c.hours}
    assert by_hour[12].actual_w == 900.0
    assert by_hour[2].actual_w == 0.0  # nuit
    assert env.service.mean_error() == 10.0
    missing = env.service.comparison(day - timedelta(days=1))
    assert missing.forecast_kwh is None
    assert "Pas de prévision gardée" in missing.notes[0]


@pytest.mark.spec("PRD-07")
def test_note_neige_ou_panne_dans_la_comparaison() -> None:
    day = date(2027, 1, 15)
    env = Env(local(day + timedelta(days=1), 9).astimezone(UTC))
    hours = [
        HourForecast(local(day, h).astimezone(UTC), 800.0 if 11 <= h <= 13 else 0.0)
        for h in range(24)
    ]
    env.store.save_snapshot(day, hours, local(day, 0), keep_since=day)
    env.history_store.write(
        [Sample(local(day, h), "deye", m.POWER_AC, 0.0, 0.0, 0.0, 1, "W") for h in range(24)], []
    )
    c = env.service.comparison(day)
    assert any("panneaux couverts" in n and "11 h" in n for n in c.notes)


@pytest.mark.spec("PRD-11")
def test_production_de_chaque_panneau() -> None:
    day = date(2026, 7, 10)
    store = SqliteHistoryStore(":memory:")
    t = local(day, 9)
    store.write(
        [
            Sample(t, "deye", m.pv_voltage(1), 30.0, 30.0, 30.0, 1, "V"),
            Sample(t, "deye", m.pv_current(1), 2.0, 2.0, 2.0, 1, "A"),
            Sample(t, "deye", m.pv_voltage(3), 40.0, 40.0, 40.0, 1, "V"),
            Sample(t, "deye", m.pv_current(3), 10.0, 10.0, 10.0, 1, "A"),
        ],
        [],
    )
    curves = panel_curves(HistoryService(store, TZ), day)
    assert [(c.panel, c.points) for c in curves] == [(1, [(t, 60.0)]), (3, [(t, 400.0)])]


@pytest.mark.spec("PRD-08")
def test_valeur_en_euros_de_la_production_prevue() -> None:
    env = Env(local(date(2026, 7, 10), 10).astimezone(UTC))
    asyncio.run(env.service.refresh())
    first = env.service.days()[0]
    assert env.service.value(first) is None  # sans tarif
    env.settings.update({"tarifs.liste": [{"start": "2026-04-01", "price": 0.2}]}, "a@b.fr")
    assert env.service.value(first) == round(first.kwh * 0.2, 2)


# ---- euros ------------------------------------------------------------------------------


NOW = local(date(2026, 12, 8), 15)


def imp(ts: datetime, wh: float) -> Reading:
    return Reading(ts, "linky", m.ENERGY_IMPORT_TOTAL, wh, "Wh")


def exp(ts: datetime, wh: float) -> Reading:
    return Reading(ts, "linky", m.ENERGY_EXPORT_TOTAL, wh, "Wh")


def prod(ts: datetime, kwh: float) -> Reading:
    return Reading(ts, "deye", m.ENERGY_TOTAL, kwh, "kWh")


def d(day: int) -> date:
    return date(2026, 12, day)


@pytest.fixture
def store() -> SqliteHistoryStore:
    return SqliteHistoryStore(":memory:")


@pytest.fixture
def history(store: SqliteHistoryStore) -> HistoryService:
    return HistoryService(store, TZ, clock=lambda: NOW)


@pytest.mark.spec("EUR-02")
def test_chaque_kwh_au_prix_de_son_jour(store: SqliteHistoryStore, history: HistoryService) -> None:
    store.write(
        [],
        [imp(local(d(k), 0), 10_000 * (k - 1)) for k in range(1, 9)]
        + [prod(local(d(k), 0), 2.0 * (k - 1)) for k in range(1, 9)]
        + [exp(local(d(k), 0), 0) for k in range(1, 9)],
    )
    tariffs = Tariffs.from_setting(
        [{"start": "2026-12-01", "price": 0.2}, {"start": "2026-12-04", "price": 0.1}]
    )
    (month,) = history.money(Period.MONTH, d(1), d(31), tariffs)
    # Le 8 n'est pas fini : relevés jusqu'au 8 à 0 h. 3 jours à 0,2 €, 4 jours à 0,1 €.
    assert month.priced
    assert month.cost == pytest.approx(3 * 10 * 0.2 + 4 * 10 * 0.1)
    assert month.savings == pytest.approx(3 * 2 * 0.2 + 4 * 2 * 0.1)
    days = history.money(Period.DAY, d(3), d(4), tariffs)
    assert [x.cost for x in days] == [pytest.approx(2.0), pytest.approx(1.0)]


@pytest.mark.spec("EUR-01")
@pytest.mark.spec("EUR-03")
def test_sans_tarif_pas_de_montant(store: SqliteHistoryStore, history: HistoryService) -> None:
    store.write([], [imp(local(d(k), 0), 10_000 * (k - 1)) for k in range(1, 9)])
    late = Tariffs.from_setting([{"start": "2026-12-05", "price": 0.2}])
    (month,) = history.money(Period.MONTH, d(1), d(31), late)
    assert not month.priced
    assert month.cost is None
    (day,) = history.money(Period.DAY, d(6), d(6), late)
    assert day.priced
    assert day.cost == pytest.approx(2.0)
    (none,) = history.money(Period.DAY, d(6), d(6), Tariffs())
    assert none == Money()


@pytest.mark.spec("EUR-04")
def test_fourchette_sans_mesure_de_l_injection(
    store: SqliteHistoryStore, history: HistoryService
) -> None:
    day = d(6)
    samples = []
    for minute in range(0, 120):
        ts = local(day, 12) + timedelta(minutes=minute)
        importing = minute < 60  # la première heure, la maison soutire
        samples.append(Sample(ts, "deye", m.POWER_AC, 600.0, 600.0, 600.0, 1, "W"))
        level = 300.0 if importing else 0.0
        samples.append(Sample(ts, "linky", m.POWER_IMPORT, level, level, level, 1, "VA"))
    store.write(
        samples,
        [
            imp(local(day, 0), 0),
            imp(local(day, 23), 5000),
            prod(local(day, 0), 10.0),
            prod(local(day, 23), 11.2),
        ],
    )
    tariffs = Tariffs.from_setting([{"start": "2026-01-01", "price": 0.2}])
    (x,) = history.money(Period.DAY, day, day, tariffs)
    assert x.savings is None
    assert x.savings_min == pytest.approx(0.6 * 0.2)  # 1 h à 600 W pendant le soutirage
    assert x.savings_max == pytest.approx(1.2 * 0.2)
    # Dès que l'injection est mesurée : calcul exact.
    store.write([], [exp(local(day, 0), 0), exp(local(day, 23), 400)])
    (y,) = history.money(Period.DAY, day, day, tariffs)
    assert y.savings == pytest.approx(0.8 * 0.2)


@pytest.mark.spec("EUR-05")
def test_montants_arrondis_au_centime() -> None:
    assert Money(1.23456, 0.005, 0.001, 2.999, True).rounded() == Money(1.23, 0.01, 0.0, 3.0, True)
    assert (Money(1.0, None, 0.5, 1.0, True) + Money(2.0, None, 0.5, 1.0, False)) == Money(
        3.0, None, 1.0, 2.0, False
    )

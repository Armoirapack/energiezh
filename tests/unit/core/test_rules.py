"""Moteur de règles des volets (spec 009, CSL-04 à CSL-10).

Les scénarios « appliquent » chaque décision à un volet virtuel, comme le fera le mode
actif : on vérifie ainsi l'enchaînement des règles sur une journée entière.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from fluzh.core import sun
from fluzh.core.calendar import SchoolCalendar
from fluzh.core.rules import (
    Action,
    Climate,
    CoverInput,
    CoverMemory,
    Decision,
    Place,
    RuleSettings,
    active_protection,
    assess_climate,
    count_move,
    decide,
    manual_move,
    next_planned,
    schedule,
    settle,
    track_protection,
)
from fluzh.domain.school import Holiday
from fluzh.domain.weather import (
    DailyWeather,
    Forecast,
    RainNowcast,
    SensorKind,
    SensorReading,
    SensorReadings,
    WeatherSlot,
)

TZ = ZoneInfo("Europe/Paris")
PLACE = Place(48.85, 2.35, TZ)  # Paris : jamais les coordonnées de la maison dans le dépôt
S = RuleSettings()
CAL = SchoolCalendar.of(
    [
        Holiday(date(2026, 4, 11), date(2026, 4, 27), "Vacances de Printemps"),
        Holiday(date(2026, 7, 4), date(2026, 9, 1), "Vacances d'Été"),
        Holiday(date(2026, 10, 17), date(2026, 11, 2), "Vacances de la Toussaint"),
        Holiday(date(2026, 12, 19), date(2027, 1, 4), "Vacances de Noël"),
    ]
)


def local(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), TZ)


type SlotFn = Callable[[datetime], tuple[float, int, float]]  # pluie mm/h, code, °C


def forecast(
    day: date,
    *,
    weather: SlotFn | None = None,
    tmax: float = 18.0,
    sunshine_h: float = 2.0,
    snow_depth_m: float = 0.0,
) -> Forecast:
    """Prévisions de la veille au lendemain, au quart d'heure."""
    start = local(day, 0) - timedelta(days=1)
    slots = []
    for i in range(3 * 96):
        t = (start + timedelta(minutes=15 * i)).astimezone(UTC)
        rain, code, temp = weather(t) if weather else (0.0, 1, 15.0)
        slots.append(WeatherSlot(t, rain, rain / 4, 0.0, code, temp))
    daily = tuple(DailyWeather(day + timedelta(days=d), tmax, sunshine_h) for d in (-1, 0, 1))
    return Forecast(start, tuple(slots), daily, snow_depth_m)


@dataclass
class Sim:
    """Un volet virtuel ; chaque décision qui bouge est appliquée (comme en mode actif)."""

    profile: str = "normal"
    programme: bool = True
    climate: bool = True
    position: int = 0
    memory: CoverMemory = field(default_factory=CoverMemory)
    last: Decision | None = None
    log: list[tuple[str, str, str]] = field(default_factory=list)  # heure, règle, action

    def manual(self, t: datetime, position: int, s: RuleSettings = S) -> None:
        self.memory = manual_move(self.memory, t, self.position, position, s)
        self.position = position
        self.log.append((f"{t.astimezone(TZ):%H:%M}", "main", str(position)))

    def step(
        self,
        t: datetime,
        fc: Forecast | None,
        s: RuleSettings = S,
        sensors: SensorReadings | None = None,
        nowcast: RainNowcast | None = None,
    ) -> Decision:
        climate = assess_climate(
            t, PLACE, fc and replace(fc, fetched=t), s, sensors, nowcast=nowcast
        )
        d0 = t.astimezone(TZ).date()
        y, today, tomorrow = (
            schedule(d0 + timedelta(days=k), PLACE, s, self.profile, CAL) for k in (-1, 0, 1)
        )
        prot = active_protection(climate, self.climate)
        self.memory = track_protection(self.memory, t, prot[0] if prot else None, self.position)
        cover = CoverInput(self.position, self.programme, self.climate, self.memory)
        d = decide(t, TZ, cover, climate, s, y, today, tomorrow)
        self.memory = settle(self.memory, d)
        if not d.same(self.last) and d.action is not Action.NONE:
            self.log.append((f"{t.astimezone(TZ):%H:%M}", d.rule, d.action.value))
        if d.moves and d.position is not None:
            self.memory = count_move(replace(self.memory, last_auto=t), d0)
            self.position = d.position
        self.last = d
        return d

    def run(
        self,
        start: datetime,
        end: datetime,
        fc: Forecast | None,
        *,
        manual: dict[datetime, int] | None = None,
        sensors: Callable[[datetime], SensorReadings] | None = None,
        nowcast: Callable[[datetime], RainNowcast | None] | None = None,
        every: timedelta = timedelta(minutes=5),
    ) -> list[tuple[str, str, str]]:
        t = start
        while t < end:
            if manual and t in manual:
                self.manual(t, manual[t])
            self.step(
                t,
                fc,
                sensors=sensors(t) if sensors else None,
                nowcast=nowcast(t) if nowcast else None,
            )
            t += every
        return self.log


def moves(log: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    return [x for x in log if x[2] in ("ouvrir", "fermer", "position")]


# ---- scénarios de référence (CSL-10) ---------------------------------------------


@pytest.mark.spec("CSL-10")
def test_a_samedi_chaud_chambre_ouverte_quand_la_facade_passe_a_l_ombre() -> None:
    day = date(2026, 6, 20)  # samedi
    fc = forecast(day, tmax=29, sunshine_h=10)
    sim = Sim(profile="chambre")
    log = moves(sim.run(local(day, 6), local(day, 23, 30), fc))
    assert [rule for _, rule, _ in log] == ["P2", "P3"]
    opened, closed = log
    assert opened[2] == "ouvrir"
    assert "15:00" < opened[0] < "17:00"  # pas à midi : soleil sur la façade jusque-là
    h, m = (int(x) for x in opened[0].split(":"))
    assert sun.position(local(day, h, m), PLACE.latitude, PLACE.longitude).azimuth > 226
    before = local(day, h, m) - timedelta(minutes=5)
    assert sun.position(before, PLACE.latitude, PLACE.longitude).azimuth <= 226
    assert closed[2] == "fermer"
    assert "22:00" <= closed[0] <= "22:20"  # coucher vers 21 h 58, + 15 min
    noon = [x for x in sim.log if x[0] == "12:00"]
    assert noon == []  # rien à faire à midi : le volet est déjà fermé (C4)


@pytest.mark.spec("CSL-10")
@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 6, 16), "07:30"),  # mardi de juin : soleil levé avant 7 h 30
        (date(2026, 12, 8), "08:30"),  # mardi de décembre : lever vers 8 h 30
    ],
)
def test_b_jour_d_ecole_chambre_ouverte_a_7h30_ou_au_lever(day: date, expected: str) -> None:
    sim = Sim(profile="chambre")
    log = moves(sim.run(local(day, 5), local(day, 12), forecast(day)))
    assert len(log) == 1
    t, rule, action = log[0]
    assert (rule, action) == ("P1", "ouvrir")
    assert abs(datetime.strptime(t, "%H:%M") - datetime.strptime(expected, "%H:%M")) <= timedelta(
        minutes=5
    )


@pytest.mark.spec("CSL-10")
def test_c_pluie_de_4_mm_h_a_15h_puis_reouverture_1h_apres_la_fin() -> None:
    day = date(2026, 6, 16)
    rain_from, rain_to = local(day, 15), local(day, 16)

    def weather(t: datetime) -> tuple[float, int, float]:
        return (4.0, 63, 15.0) if rain_from <= t < rain_to else (0.0, 3, 15.0)

    sim = Sim(position=100)
    log = moves(sim.run(local(day, 12), local(day, 20), forecast(day, weather=weather)))
    assert log == [("14:00", "C3", "fermer"), ("17:00", "P1", "ouvrir")]


@pytest.mark.spec("CSL-10")
def test_d_chaleur_apres_ouverture_a_la_main_et_reouverture_respectee_1h() -> None:
    day = date(2026, 6, 20)  # samedi : chambre fermée jusqu'à midi

    def sensors(t: datetime) -> SensorReadings:
        temp = 26.0 if t >= local(day, 10) else 20.0
        reading = SensorReading(SensorKind.TEMPERATURE, temp, t)
        return SensorReadings({SensorKind.TEMPERATURE: reading})

    fc = forecast(day, tmax=22, sunshine_h=10)  # prévision sous le seuil : le capteur décide
    sim = Sim(profile="chambre")
    log = sim.run(
        local(day, 8),
        local(day, 12),
        fc,
        manual={local(day, 9): 100, local(day, 10, 15): 100},
        sensors=sensors,
    )
    assert log[0] == ("09:00", "main", "100")
    assert ("10:00", "C4", "fermer") in log
    assert ("10:15", "main", "100") in log
    assert ("10:15", "C4", "attendre") in log  # réouverture à la main respectée
    assert ("11:15", "C4", "fermer") in log  # puis la protection reprend
    assert not [x for x in log if "10:15" < x[0] < "11:15" and x[2] == "fermer"]


@pytest.mark.spec("CSL-10")
def test_e_neige_aucun_mouvement_meme_a_l_heure_programmee() -> None:
    day = date(2026, 12, 8)
    sim = Sim()
    log = sim.run(local(day, 6), local(day, 20), forecast(day, snow_depth_m=0.05))
    assert moves(log) == []
    assert log[0][1:] == ("C1", "attendre")
    assert sim.position == 0


@pytest.mark.spec("CSL-10")
def test_f_programme_et_climat_desactives_aucune_decision() -> None:
    day = date(2026, 6, 20)

    def weather(t: datetime) -> tuple[float, int, float]:
        return (8.0, 65, 15.0)

    sim = Sim(programme=False, climate=False, position=100)
    log = sim.run(local(day, 0), local(day, 23, 55), forecast(day, weather=weather))
    assert log == []
    assert sim.last is not None
    assert sim.last.rule == ""


@pytest.mark.spec("CSL-10")
@pytest.mark.parametrize(
    ("saturday", "sunday"),
    [(date(2026, 3, 28), date(2026, 3, 29)), (date(2026, 10, 24), date(2026, 10, 25))],
)
def test_g_changement_d_heure(saturday: date, sunday: date) -> None:
    sim = Sim(position=100)
    log = moves(sim.run(local(saturday, 18), local(sunday, 11), forecast(sunday)))
    assert [(rule, action) for _, rule, action in log] == [("P3", "fermer"), ("P1", "ouvrir")]
    opened = schedule(sunday, PLACE, S, "normal", CAL).open_at.astimezone(TZ)
    assert time(7, 30) <= opened.time() <= time(7, 45)
    first_step = opened.minute + (-opened.minute % 5)  # la simulation avance de 5 min
    assert log[1][0] == f"{opened:%H}:{first_step:02d}"


@pytest.mark.spec("CSL-10")
def test_h_bureau_en_profil_chambre_un_dimanche() -> None:
    day = date(2026, 12, 13)  # dimanche
    sim = Sim(profile="chambre")
    log = moves(sim.run(local(day, 6), local(day, 14), forecast(day)))
    assert log == [("12:00", "P2", "ouvrir")]
    normal = Sim(profile="normal")
    assert moves(normal.run(local(day, 6), local(day, 14), forecast(day)))[0][1] == "P1"


# ---- règles une à une ----------------------------------------------------------------


def _decide(
    t: datetime,
    climate: Climate,
    *,
    position: int = 0,
    mem: CoverMemory | None = None,
    programme: bool = True,
    climate_on: bool = True,
    profile: str = "normal",
    s: RuleSettings = S,
) -> Decision:
    d0 = t.astimezone(TZ).date()
    y, today, tomorrow = (
        schedule(d0 + timedelta(days=k), PLACE, s, profile, CAL) for k in (-1, 0, 1)
    )
    cover = CoverInput(position, programme, climate_on, mem or CoverMemory())
    return decide(t, TZ, cover, climate, s, y, today, tomorrow)


CALM = Climate(True)


@pytest.mark.spec("CSL-06")
def test_programme_ouvre_le_jour_et_ferme_la_nuit() -> None:
    day = date(2026, 12, 8)
    assert _decide(local(day, 6), CALM).action is Action.NONE  # nuit, volet fermé
    assert _decide(local(day, 10), CALM).action is Action.OPEN
    assert _decide(local(day, 10), CALM, position=100).action is Action.NONE
    late = _decide(local(day, 23), CALM, position=100)
    assert (late.rule, late.action) == ("P3", Action.CLOSE)
    assert "coucher du soleil" in late.reason
    assert _decide(local(day, 10), CALM, programme=False).action is Action.NONE


@pytest.mark.spec("CSL-06")
def test_prochaine_action_prevue() -> None:
    day = date(2026, 12, 12)  # samedi
    sch = [schedule(day + timedelta(days=k), PLACE, S, "chambre", CAL) for k in (0, 1)]
    p = next_planned(local(day, 9), *sch)
    assert (p.rule, p.action, p.at) == ("P2", "ouvrir", local(day, 12))
    assert p.reason == "chambre, samedi"
    p = next_planned(local(day, 13), *sch)
    assert (p.rule, p.action) == ("P3", "fermer")
    p = next_planned(local(day, 23), *sch)
    assert (p.rule, p.at) == ("P2", local(day + timedelta(days=1), 12))


@pytest.mark.spec("CSL-07")
def test_climat_desactive_seul_c1_s_applique() -> None:
    t = local(date(2026, 6, 16), 15)
    rain = Climate(True, rain="pluie de 4.0 mm/h")
    assert _decide(t, rain, position=100, climate_on=False).action is Action.NONE
    frost = Climate(True, frost="neige au sol")
    d = _decide(local(date(2026, 12, 8), 10), frost, climate_on=False)
    assert (d.rule, d.action) == ("C1", Action.HOLD)


@pytest.mark.spec("CSL-07")
def test_protection_seule_revient_a_la_position_d_avant_sauf_la_nuit() -> None:
    day = date(2026, 6, 16)
    t = local(day, 15)
    mem = track_protection(CoverMemory(), t, "C3", 40)
    rain = Climate(True, rain="pluie")
    d = _decide(t, rain, position=40, mem=mem, programme=False)
    assert (d.rule, d.action) == ("C3", Action.CLOSE)
    mem = track_protection(mem, local(day, 17), None, 0)
    d = _decide(local(day, 17), CALM, position=0, mem=mem, programme=False)
    assert (d.rule, d.action, d.position) == ("C3", Action.MOVE, 40)
    assert "position d'avant (40 %)" in d.reason
    night = _decide(local(day, 23, 30), CALM, position=0, mem=mem, programme=False)
    assert night.action is Action.NONE
    assert "la nuit" in night.reason
    assert settle(mem, night).before_protection is None


@pytest.mark.spec("CSL-07")
def test_apres_protection_le_programme_donne_la_position() -> None:
    day = date(2026, 6, 16)
    mem = track_protection(CoverMemory(), local(day, 14), "C3", 100)
    mem = track_protection(mem, local(day, 17), None, 0)
    d = _decide(local(day, 17), CALM, position=0, mem=mem)
    assert (d.rule, d.action) == ("P1", Action.OPEN)
    assert d.reason.startswith("fin de la protection contre la pluie")


@pytest.mark.spec("CSL-08")
def test_t1_mouvement_a_la_main_suspend_le_programme_jusqu_a_la_prochaine_heure() -> None:
    day = date(2026, 12, 8)
    mem = manual_move(CoverMemory(), local(day, 10), 100, 0, S)
    d = _decide(local(day, 11), CALM, position=0, mem=mem)
    assert (d.rule, d.action) == ("T1", Action.HOLD)
    assert "programme suspendu jusqu'à 17 h" in d.reason
    # Le soir, l'heure programmée est passée : le programme reprend.
    mem = manual_move(CoverMemory(), local(day, 10), 0, 100, S)
    assert _decide(local(day, 21), CALM, position=100, mem=mem).action is Action.CLOSE
    # Les protections passent quand même.
    rain = Climate(True, rain="pluie")
    assert _decide(local(day, 11), rain, position=100, mem=mem).action is Action.CLOSE


@pytest.mark.spec("CSL-08")
def test_t2_quota_supprime_les_reouvertures_mais_pas_les_fermetures() -> None:
    day = date(2026, 12, 8)
    full = CoverMemory(moves_day=day, moves=S.quota(day))
    d = _decide(local(day, 10), CALM, position=0, mem=full)
    assert (d.rule, d.action) == ("T2", Action.HOLD)
    assert "4 mouvements" in d.reason
    rain = Climate(True, rain="pluie")
    assert _decide(local(day, 10), rain, position=100, mem=full).action is Action.CLOSE
    assert S.quota(date(2026, 6, 1)) == 6
    yesterday = CoverMemory(moves_day=day - timedelta(days=1), moves=9)
    assert _decide(local(day, 10), CALM, position=0, mem=yesterday).action is Action.OPEN


@pytest.mark.spec("CSL-08")
def test_orage_la_reouverture_a_la_main_n_est_pas_respectee() -> None:
    day = date(2026, 6, 16)
    mem = track_protection(CoverMemory(), local(day, 15), "C2", 100)
    mem = manual_move(mem, local(day, 15, 10), 0, 100, S)
    assert mem.override_until is None
    storm = Climate(True, storm="orage prévu à 16 h 00")
    assert _decide(local(day, 15, 15), storm, position=100, mem=mem).action is Action.CLOSE


@pytest.mark.spec("CSL-09")
def test_ordre_de_priorite() -> None:
    t = local(date(2026, 6, 16), 15)
    everything = Climate(True, frost="gel", storm="orage", rain="pluie", heat="chaleur")
    d = _decide(t, everything, position=100)
    assert (d.rule, d.action) == ("C1", Action.HOLD)
    d = _decide(t, replace(everything, frost=None), position=100)
    assert d.rule == "C2"
    d = _decide(t, replace(everything, frost=None, storm=None), position=100)
    assert d.rule == "C3"
    d = _decide(t, Climate(True, heat="chaleur"), position=100)
    assert d.rule == "C4"


# ---- climat --------------------------------------------------------------------------


@pytest.mark.spec("CSL-04")
def test_meteo_inconnue_au_dela_de_3_heures() -> None:
    day = date(2026, 6, 16)
    fc = replace(forecast(day, tmax=30, sunshine_h=10), fetched=local(day, 8))
    c = assess_climate(local(day, 11, 1), PLACE, fc, S)
    assert c.known is False
    assert c.note == "météo inconnue depuis 8 h 00"
    assert assess_climate(local(day, 11), PLACE, fc, S).known
    assert assess_climate(local(day, 11), PLACE, None, S).known is False
    # Programme seul, sans règle climat.
    d = _decide(local(day, 10), c, position=0)
    assert (d.rule, d.action) == ("P1", Action.OPEN)


def _climate(day: date, hh: int, **kw: object) -> Climate:
    sensors = kw.pop("sensors", None)
    fc = forecast(day, **kw)  # type: ignore[arg-type]
    t = local(day, hh)
    return assess_climate(t, PLACE, replace(fc, fetched=t), S, sensors)  # type: ignore[arg-type]


@pytest.mark.spec("CSL-07")
def test_c1_gel_apres_precipitations_ou_neige() -> None:
    day = date(2026, 12, 8)

    def cold_after_rain(t: datetime) -> tuple[float, int, float]:
        return (0.4, 61, 0.0) if t < local(day, 2) else (0.0, 3, 0.0)

    assert _climate(day, 9, weather=cold_after_rain).frost == "gel (0 °C) après des précipitations"
    dry = _climate(day, 9, weather=lambda t: (0.0, 3, -3.0))
    assert dry.frost is None  # gel sec : rien
    snowing = _climate(day, 9, weather=lambda t: (0.0, 73, 0.0))
    assert snowing.frost == "neige"


@pytest.mark.spec("CSL-07")
def test_c2_orage_prevu_dans_les_3_heures() -> None:
    day = date(2026, 6, 16)

    def storm_at_17(t: datetime) -> tuple[float, int, float]:
        return (1.0, 96, 20.0) if local(day, 17) <= t < local(day, 18) else (0.0, 3, 20.0)

    assert _climate(day, 13, weather=storm_at_17).storm is None
    assert _climate(day, 14, weather=storm_at_17).storm == "grêle prévu à 17 h 00"
    assert _climate(day, 17, weather=storm_at_17).storm == "grêle en cours"


@pytest.mark.spec("CSL-07")
def test_c3_la_pluie_faible_ne_declenche_rien() -> None:
    day = date(2026, 6, 16)
    assert _climate(day, 15, weather=lambda t: (1.5, 61, 15.0)).rain is None
    assert _climate(day, 15, weather=lambda t: (1.5, 81, 15.0)).rain is not None  # averse


@pytest.mark.spec("CSL-07")
def test_c4_chaleur_seulement_quand_le_soleil_est_sur_la_facade() -> None:
    day = date(2026, 6, 16)
    assert _climate(day, 11, tmax=28, sunshine_h=9).heat is not None
    assert _climate(day, 19, tmax=28, sunshine_h=9).heat is None  # azimut > 226°
    assert _climate(day, 11, tmax=23, sunshine_h=9).heat is None
    assert _climate(day, 11, tmax=28, sunshine_h=2).heat is None


@pytest.mark.spec("CSL-05")
def test_capteur_a_jour_passe_avant_la_prevision() -> None:
    day = date(2026, 6, 16)
    t = local(day, 11)

    def readings(kind: SensorKind, value: float, age: timedelta) -> SensorReadings:
        return SensorReadings({kind: SensorReading(kind, value, t - age)})

    fresh, old = timedelta(minutes=5), timedelta(minutes=20)
    sunny_forecast = {"tmax": 28, "sunshine_h": 9}
    cloudy = readings(SensorKind.SUNSHINE, 40, fresh)
    assert _climate(day, 11, sensors=cloudy, **sunny_forecast).heat is None
    stale = readings(SensorKind.SUNSHINE, 40, old)
    assert _climate(day, 11, sensors=stale, **sunny_forecast).heat is not None
    raining = readings(SensorKind.RAIN, 5.0, fresh)
    assert _climate(day, 11, sensors=raining).rain == "pluie de 5.0 mm/h (capteur)"
    dry = readings(SensorKind.RAIN, 0.0, fresh)
    assert _climate(day, 11, sensors=dry, weather=lambda _: (4.0, 63, 15.0)).rain is not None
    # Le capteur dit « sec » maintenant, mais la prévision annonce de la pluie dans l'heure.


@pytest.mark.spec("CSL-05")
def test_pluie_vue_par_le_capteur_garde_le_volet_ferme_le_temps_du_delai() -> None:
    day = date(2026, 6, 16)
    t = local(day, 11)
    dry = SensorReadings({SensorKind.RAIN: SensorReading(SensorKind.RAIN, 0.0, t)})
    fc = replace(forecast(day), fetched=t)
    c = assess_climate(t, PLACE, fc, S, dry, last_sensor_rain=t - timedelta(minutes=20))
    assert c.rain == "pluie finie à 10 h 40, réouverture à 11 h 40"


@pytest.mark.spec("CSL-16")
def test_panneaux_passent_avant_la_prevision_d_ensoleillement() -> None:
    day = date(2026, 6, 16)
    t = local(day, 11)
    sunny_forecast = replace(forecast(day, tmax=28, sunshine_h=9), fetched=t)
    cloudy_forecast = replace(forecast(day, tmax=28, sunshine_h=1), fetched=t)
    # Ciel couvert en réalité malgré la prévision : pas de fermeture.
    assert assess_climate(t, PLACE, sunny_forecast, S, pv_w=600).heat is None
    # Plein soleil sur les panneaux malgré une prévision médiocre : fermeture.
    heat = assess_climate(t, PLACE, cloudy_forecast, S, pv_w=1450).heat
    assert heat == "chaleur (28 °C prévus), panneaux en plein soleil (1450 W), soleil sur la façade"
    # Sans mesure (onduleur muet) : la prévision décide.
    assert assess_climate(t, PLACE, sunny_forecast, S, pv_w=None).heat is not None
    # Un vrai capteur d'ensoleillement passe avant les panneaux.
    dull = SensorReadings({SensorKind.SUNSHINE: SensorReading(SensorKind.SUNSHINE, 40, t)})
    assert assess_climate(t, PLACE, cloudy_forecast, S, dull, pv_w=1900).heat is None
    # Le seuil se règle (spec 008).
    assert (
        assess_climate(t, PLACE, cloudy_forecast, replace(S, pv_sunny_w=1500), pv_w=1450).heat
        is None
    )
    # Pas assez chaud : rien, même en plein soleil.
    cool = replace(forecast(day, tmax=20, sunshine_h=9), fetched=t)
    assert assess_climate(t, PLACE, cool, S, pv_w=1900).heat is None

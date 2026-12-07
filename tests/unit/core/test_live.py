from datetime import timedelta

import pytest

from energiezh.core.live import LiveState
from energiezh.domain import metrics as m
from energiezh.domain.events import SourceState, SourceStatus
from energiezh.domain.measurement import Measurement, Unit
from tests.conftest import NOW


def meas(source: str, metric: str, value: float, age_s: float = 0) -> Measurement:
    unit = Unit.WATT if source == "deye" else Unit.VOLT_AMPERE
    return Measurement(NOW - timedelta(seconds=age_s), source, metric, value, unit)


def state(**events: float) -> LiveState:
    live = LiveState(max_age={"linky": timedelta(minutes=2), "deye": timedelta(minutes=3)})
    for event in (
        meas("linky", m.POWER_IMPORT, events.get("imp", 0), events.get("linky_age", 0)),
        meas("linky", m.POWER_EXPORT, events.get("exp", 0), events.get("linky_age", 0)),
        meas("deye", m.POWER_AC, events.get("prod", 0), events.get("deye_age", 0)),
    ):
        live.apply(event)
    return live


@pytest.mark.spec("WEB-05")
def test_derniere_valeur_par_metrique() -> None:
    live = LiveState()
    live.apply(meas("linky", m.POWER_IMPORT, 100))
    live.apply(meas("linky", m.POWER_IMPORT, 200))
    snap = live.snapshot(NOW)
    assert snap.values["linky"][m.POWER_IMPORT].value == 200
    assert snap.values["linky"][m.POWER_IMPORT].unit == "VA"


@pytest.mark.spec("WEB-04")
@pytest.mark.parametrize(
    ("source", "age_s", "stale"),
    [("linky", 119, False), ("linky", 121, True), ("deye", 179, False), ("deye", 181, True)],
)
def test_peremption_par_source(source: str, age_s: float, stale: bool) -> None:
    live = state(**{f"{source}_age": age_s})
    metric = m.POWER_AC if source == "deye" else m.POWER_IMPORT
    assert live.snapshot(NOW).values[source][metric].stale is stale


@pytest.mark.spec("WEB-01")
@pytest.mark.parametrize(
    ("imp", "exp", "prod", "house"),
    [
        (500, 0, 0, 500),  # nuit
        (0, 300, 1000, 700),  # injection : la maison consomme ce qui n'est pas injecté
        (200, 0, 800, 1000),  # autoconsommation partielle
        (0, 900, 800, 0),  # incohérence VA/W : jamais négatif
    ],
)
def test_consommation_maison(imp: float, exp: float, prod: float, house: float) -> None:
    assert state(imp=imp, exp=exp, prod=prod).snapshot(NOW).house_consumption == house


@pytest.mark.spec("WEB-01")
def test_consommation_maison_inconnue_si_donnee_absente_ou_perimee() -> None:
    assert state(linky_age=600).snapshot(NOW).house_consumption is None
    live = LiveState()
    live.apply(meas("linky", m.POWER_IMPORT, 100))
    assert live.snapshot(NOW).house_consumption is None


def test_etat_des_sources() -> None:
    live = LiveState()
    live.apply(SourceStatus(NOW, "deye", SourceState.STANDBY, "nuit"))
    assert live.snapshot(NOW).sources["deye"].state is SourceState.STANDBY


@pytest.mark.spec("WEB-06")
def test_consommation_maison_sans_mesure_d_injection() -> None:
    def live(imp: float, prod: float) -> LiveState:
        state = LiveState()
        state.apply(meas("linky", m.POWER_IMPORT, imp))
        state.apply(meas("deye", m.POWER_AC, prod))
        return state

    assert live(imp=500, prod=200).snapshot(NOW).house_consumption == 700
    assert live(imp=0, prod=800).snapshot(NOW).house_consumption is None

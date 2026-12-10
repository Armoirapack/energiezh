"""Moteur d'alertes et règles (spec 004)."""

import asyncio
import os
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from fluzh.core.alerts import (
    DRIVE_MARKER,
    AlertContext,
    AlertEngine,
    AlertService,
    BackupRule,
    Check,
    InverterDownRule,
    LinkyDownRule,
    Policy,
    QuietHours,
    SurplusRule,
    WeatherDownRule,
)
from fluzh.core.live import LiveSnapshot, LiveState, LiveValue
from fluzh.domain import metrics as m
from fluzh.domain.events import SourceState, SourceStatus
from fluzh.domain.measurement import Measurement, Unit
from fluzh.domain.notification import Notification, Priority

PARIS = ZoneInfo("Europe/Paris")
T0 = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)  # midi à Paris


def ctx(
    now: datetime = T0,
    values: dict[str, dict[str, LiveValue]] | None = None,
    sources: dict[str, SourceStatus] | None = None,
) -> AlertContext:
    snap = LiveSnapshot(now, values or {}, sources or {}, None)
    return AlertContext(now, now.astimezone(PARIS), snap)


def v(value: float, stale: bool = False) -> LiveValue:
    return LiveValue(value, "W", T0, stale)


def status(state: SourceState, detail: str = "") -> SourceStatus:
    return SourceStatus(T0, "x", state, detail)


# ---- moteur ------------------------------------------------------------------
class Switch:
    """Règle de test : condition pilotée par le test."""

    def __init__(self, policy: Policy, key: str = "test") -> None:
        self.key = key
        self.policy = policy
        self.active = False
        self.can_start = True

    def check(self, _: AlertContext) -> Check:
        return Check(self.active, "Titre", "Message", self.can_start)


def run(engine: AlertEngine, minutes: float, *, quiet: bool = False) -> list[Notification]:
    return engine.tick(ctx(T0 + timedelta(minutes=minutes)), quiet=quiet)


@pytest.mark.spec("ALR-02")
def test_delai_d_activation_et_message_de_fin() -> None:
    rule = Switch(Policy(timedelta(minutes=5), timedelta(minutes=2), resolved="Fini"))
    engine = AlertEngine([rule])
    rule.active = True
    assert run(engine, 0) == []
    assert run(engine, 4) == []
    sent = run(engine, 5)
    assert [n.title for n in sent] == ["Titre"]
    assert run(engine, 6) == []  # pas de répétition
    rule.active = False
    assert run(engine, 7) == []
    (end,) = run(engine, 9)
    assert end.title == "Fini"
    assert end.priority is Priority.LOW
    assert run(engine, 10) == []


@pytest.mark.spec("ALR-02")
def test_condition_trop_breve_ignoree() -> None:
    rule = Switch(Policy(timedelta(minutes=5)))
    engine = AlertEngine([rule])
    rule.active = True
    run(engine, 0)
    rule.active = False
    run(engine, 3)  # retombe avant 5 min : le compteur repart de zéro
    rule.active = True
    assert run(engine, 4) == []
    assert run(engine, 8) == []
    assert len(run(engine, 9)) == 1


@pytest.mark.spec("ALR-02")
def test_intervalle_minimum_entre_deux_episodes() -> None:
    rule = Switch(Policy(clear_after=timedelta(0), min_interval=timedelta(hours=2)))
    engine = AlertEngine([rule])
    rule.active = True
    assert len(run(engine, 0)) == 1
    rule.active = False
    run(engine, 10)
    rule.active = True
    assert run(engine, 30) == []  # nouvel épisode trop tôt
    assert len(run(engine, 121)) == 1  # toujours d'actualité après 2 h


@pytest.mark.spec("ALR-02")
def test_repetition() -> None:
    rule = Switch(Policy(repeat=timedelta(hours=24)))
    engine = AlertEngine([rule])
    rule.active = True
    assert len(run(engine, 0)) == 1
    assert run(engine, 60 * 23) == []
    assert len(run(engine, 60 * 24)) == 1


@pytest.mark.spec("ALR-03")
def test_heures_calmes_differe_l_alerte() -> None:
    rule = Switch(Policy(resolved="Fini"))
    engine = AlertEngine([rule])
    rule.active = True
    assert run(engine, 0, quiet=True) == []
    assert [n.title for n in run(engine, 60)] == ["Titre"]  # fin des heures calmes
    rule.active = False
    assert run(engine, 61, quiet=True) == []  # fin pendant les heures calmes : différée
    assert [n.title for n in run(engine, 120)] == ["Fini"]


@pytest.mark.spec("ALR-03")
def test_alerte_apparue_et_finie_la_nuit_jamais_envoyee() -> None:
    rule = Switch(Policy(resolved="Fini"))
    engine = AlertEngine([rule])
    rule.active = True
    run(engine, 0, quiet=True)
    rule.active = False
    run(engine, 30, quiet=True)
    assert run(engine, 120) == []


@pytest.mark.spec("ALR-06")
def test_alerte_qui_ne_peut_pas_commencer() -> None:
    rule = Switch(Policy(resolved="Fini"))
    engine = AlertEngine([rule])
    rule.active, rule.can_start = True, False
    assert run(engine, 0) == []
    rule.can_start = True
    assert len(run(engine, 1)) == 1
    rule.can_start = False  # déjà en cours : elle continue
    assert run(engine, 2) == []
    rule.active = False
    assert [n.title for n in run(engine, 3)] == ["Fini"]


def test_regle_en_erreur_ignoree(caplog: pytest.LogCaptureFixture) -> None:
    class Broken:
        key = "cassee"
        policy = Policy()

        def check(self, _: AlertContext) -> Check:
            raise RuntimeError("boum")

    ok = Switch(Policy())
    ok.active = True
    assert len(AlertEngine([Broken(), ok]).tick(ctx())) == 1
    assert "cassee" in caplog.text


@pytest.mark.parametrize(
    ("t", "quiet"),
    [(time(23), True), (time(3), True), (time(6, 59), True), (time(7), False), (time(12), False)],
)
def test_heures_calmes(t: time, quiet: bool) -> None:
    assert (t in QuietHours(time(22), time(7))) is quiet
    assert (time(13) in QuietHours(time(12), time(14))) is True


# ---- règles ------------------------------------------------------------------
@pytest.mark.spec("ALR-04")
def test_surplus_avec_mesure_d_injection() -> None:
    rule = SurplusRule(100)
    check = rule.check(ctx(values={"linky": {m.POWER_EXPORT: v(1250), m.POWER_IMPORT: v(0)}}))
    assert check.active
    assert "1\N{NARROW NO-BREAK SPACE}250 VA" in check.message
    assert not rule.check(ctx(values={"linky": {m.POWER_EXPORT: v(50)}})).active


@pytest.mark.spec("ALR-04")
def test_surplus_sans_mesure_d_injection() -> None:
    rule = SurplusRule(100)
    values = {"linky": {m.POWER_IMPORT: v(0)}, "deye": {m.POWER_AC: v(420)}}
    check = rule.check(ctx(values=values))
    assert check.active
    assert check.title == "Surplus solaire"
    assert "420 W" in check.message
    values["linky"][m.POWER_IMPORT] = v(30)
    assert not rule.check(ctx(values=values)).active  # on soutire encore


@pytest.mark.spec("ALR-04")
def test_surplus_ignore_les_valeurs_perimees() -> None:
    rule = SurplusRule(100)
    stale = {"linky": {m.POWER_IMPORT: v(0)}, "deye": {m.POWER_AC: v(420, stale=True)}}
    assert not rule.check(ctx(values=stale)).active
    old_export = {"linky": {m.POWER_EXPORT: v(900, stale=True), m.POWER_IMPORT: v(0)}}
    assert not rule.check(ctx(values=old_export)).active


@pytest.mark.spec("ALR-05")
def test_linky_muet() -> None:
    rule = LinkyDownRule()
    fine = ctx(
        values={"linky": {m.POWER_IMPORT: v(300)}}, sources={"linky": status(SourceState.OK)}
    )
    assert not rule.check(fine).active
    error = ctx(sources={"linky": status(SourceState.ERROR, "aucune trame reçue (câble TIC ?)")})
    assert "aucune trame" in rule.check(error).message
    stale = ctx(values={"linky": {m.POWER_IMPORT: v(300, stale=True)}})
    assert "plus aucune mesure" in rule.check(stale).message


@pytest.mark.spec("ALR-06")
def test_onduleur_muet_en_journee_seulement() -> None:
    rule = InverterDownRule()
    noon = ctx(sources={"deye": status(SourceState.STANDBY)})
    assert rule.check(noon).active
    assert rule.check(noon).can_start
    night = ctx(T0 + timedelta(hours=10), sources={"deye": status(SourceState.STANDBY)})
    assert rule.check(night).active
    assert not rule.check(night).can_start
    fine = ctx(values={"deye": {m.POWER_AC: v(800)}}, sources={"deye": status(SourceState.OK)})
    assert not rule.check(fine).active


def _touch(path: Path, at: datetime) -> None:
    path.touch()
    os.utime(path, (at.timestamp(), at.timestamp()))


@pytest.mark.spec("ALR-07")
def test_sauvegarde_en_retard(tmp_path: Path) -> None:
    rule = BackupRule(tmp_path, started_at=T0 - timedelta(days=10))
    assert rule.check(ctx()).message == "Aucune sauvegarde sur le Pi."
    _touch(tmp_path / "fluzh-2026-06-15.sqlite.gz", T0 - timedelta(hours=8))
    assert not rule.check(ctx()).active  # pas de .drive-ok : Drive non surveillé
    _touch(tmp_path / DRIVE_MARKER, T0 - timedelta(hours=40))
    assert "Google Drive il y a 40 h" in rule.check(ctx()).message
    _touch(tmp_path / DRIVE_MARKER, T0 - timedelta(hours=7))
    assert not rule.check(ctx()).active
    _touch(tmp_path / "fluzh-2026-06-15.sqlite.gz", T0 - timedelta(hours=50))
    assert "sauvegarde du Pi il y a 50 h" in rule.check(ctx()).message


@pytest.mark.spec("ALR-07")
def test_sauvegarde_installation_recente(tmp_path: Path) -> None:
    rule = BackupRule(tmp_path, started_at=T0 - timedelta(hours=2))
    assert not rule.check(ctx()).active


# ---- service -----------------------------------------------------------------
class Recorder:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[Notification] = []
        self.fail = fail

    def send(self, n: Notification) -> None:
        if self.fail:
            raise OSError("service d'envoi injoignable")
        self.sent.append(n)


@pytest.mark.spec("ALR-08")
async def test_service_demarrage_puis_regles(caplog: pytest.LogCaptureFixture) -> None:
    live = LiveState()
    live.apply(Measurement(T0, "linky", m.POWER_IMPORT, 0, Unit.VOLT_AMPERE))
    live.apply(Measurement(T0, "deye", m.POWER_AC, 600, Unit.WATT))
    notifier = Recorder()
    rule = SurplusRule(100, policy=Policy())  # sans délai, pour le test
    service = AlertService(
        AlertEngine([rule]),
        notifier,
        live,
        PARIS,
        startup=Notification("Fluzh a démarré", "", Priority.LOW),
        clock=lambda: T0,
        interval_s=0.01,
    )
    task = asyncio.create_task(service.run())
    async with asyncio.timeout(2):
        while len(notifier.sent) < 2:
            await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [n.title for n in notifier.sent] == ["Fluzh a démarré", "Surplus solaire"]


@pytest.mark.spec("ALR-01")
async def test_service_echec_d_envoi_journalise(caplog: pytest.LogCaptureFixture) -> None:
    service = AlertService(
        AlertEngine([]),
        Recorder(fail=True),
        LiveState(),
        PARIS,
        startup=Notification("Fluzh a démarré", ""),
        interval_s=0.01,
    )
    task = asyncio.create_task(service.run())
    await asyncio.sleep(0.05)
    assert not task.done()  # l'application continue
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert "envoi impossible" in caplog.text


def test_service_respecte_les_heures_calmes() -> None:
    live = LiveState()
    live.apply(Measurement(T0, "linky", m.POWER_IMPORT, 0, Unit.VOLT_AMPERE))
    live.apply(Measurement(T0, "deye", m.POWER_AC, 600, Unit.WATT))
    service = AlertService(
        AlertEngine([SurplusRule(100, policy=Policy())]),
        Recorder(),
        live,
        PARIS,
        quiet=QuietHours(time(11), time(13)),  # midi à Paris : heures calmes
    )
    assert service.tick(T0) == []
    assert (
        len(
            AlertService(
                AlertEngine([SurplusRule(100, policy=Policy())]),
                Recorder(),
                live,
                PARIS,
                quiet=None,
            ).tick(T0)
        )
        == 1
    )


@pytest.mark.spec("CSL-04")
def test_alerte_meteo_au_dela_de_3_heures() -> None:
    age = timedelta(hours=2)
    rule = WeatherDownRule(lambda now: age)
    assert not rule.check(ctx()).active
    age = timedelta(hours=4, minutes=10)
    check = rule.check(ctx())
    assert check.active
    assert check.title == "Météo indisponible"
    assert "depuis 4 h" in check.message

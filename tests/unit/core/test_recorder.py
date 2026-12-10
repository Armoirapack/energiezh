"""Enregistreur : agrégation minute, relevés d'index, robustesse."""

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from fluzh.core.recorder import REJECTS_BEFORE_RESET, Recorder
from fluzh.domain import metrics as m
from fluzh.domain.events import SourceState, SourceStatus
from fluzh.domain.measurement import Measurement, Unit
from fluzh.ports.store import Reading, Sample, SamplePoint

T0 = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


class FakeStore:
    def __init__(self) -> None:
        self.samples_written: list[Sample] = []
        self.readings_written: list[Reading] = []
        self.fail = False
        self.purged: list[datetime] = []

    def write(self, samples: Sequence[Sample], readings: Sequence[Reading]) -> None:
        if self.fail:
            raise OSError("disque plein")
        self.samples_written += samples
        self.readings_written += readings

    def reading_at_or_before(self, source: str, metric: str, ts: datetime) -> Reading | None:
        return None

    def first_reading_between(
        self, source: str, metric: str, start: datetime, end: datetime
    ) -> Reading | None:
        return None

    def samples(
        self, source: str, metric: str, start: datetime, end: datetime, step_s: int
    ) -> list[SamplePoint]:
        return []

    def purge_samples_before(self, ts: datetime) -> int:
        self.purged.append(ts)
        return 3

    def energy_while_positive(
        self, source: str, metric: str, cs: str, cm: str, start: datetime, end: datetime
    ) -> float | None:
        return None


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def power(seconds: float, value: float) -> Measurement:
    return Measurement(at(seconds), "linky", m.POWER_IMPORT, value, Unit.VOLT_AMPERE)


def index(seconds: float, value: float, unit: Unit = Unit.WATT_HOUR) -> Measurement:
    return Measurement(at(seconds), "linky", m.ENERGY_IMPORT_TOTAL, value, unit)


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def recorder(store: FakeStore) -> Recorder:
    return Recorder(store, clock=lambda: at(3600))


@pytest.mark.spec("HIS-01")
def test_agregation_par_minute(recorder: Recorder, store: FakeStore) -> None:
    for s, v in [(1, 100), (20, 300), (59, 200), (61, 50)]:
        recorder.on_event(power(s, v))
    recorder.on_event(SourceStatus(at(2), "linky", SourceState.OK, ""))  # ignoré
    recorder.tick(at(65))
    recorder.flush(at(65))
    assert store.samples_written == [
        Sample(T0, "linky", m.POWER_IMPORT, 200.0, 100.0, 300.0, 3, "VA")
    ]
    recorder.tick(at(125))  # la minute suivante, terminée à son tour
    recorder.flush(at(125))
    assert store.samples_written[-1].ts == at(60)
    assert store.samples_written[-1].count == 1


@pytest.mark.spec("HIS-02")
def test_index_releve_au_quart_d_heure(recorder: Recorder, store: FakeStore) -> None:
    recorder.on_event(index(10, 1000))
    recorder.tick(at(60))  # premier passage : relevé
    recorder.on_event(index(70, 1010))
    recorder.tick(at(120))  # même quart d'heure : pas de relevé
    recorder.on_event(index(890, 1050))
    recorder.tick(at(900))  # nouveau quart d'heure : dernière valeur
    recorder.flush(at(900))
    assert [r.value for r in store.readings_written] == [1000, 1050]
    assert store.readings_written[-1].ts == at(890)
    assert store.samples_written == []  # les index ne sont pas des courbes


@pytest.mark.spec("HIS-03")
@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        (999, False),  # diminue
        (1000, True),
        (1000 + 36_000 * 1 + 100, True),  # 36 kW pendant 1 h + tolérance
        (1000 + 36_000 * 1 + 101, False),  # trop rapide
    ],
)
def test_index_plausible(recorder: Recorder, value: float, accepted: bool) -> None:
    recorder.on_event(index(0, 1000))
    recorder.on_event(index(3600, value))
    assert recorder.rejected_indexes == (0 if accepted else 1)


@pytest.mark.spec("HIS-03")
def test_index_en_kwh(recorder: Recorder) -> None:
    deye = Measurement(at(0), "deye", m.ENERGY_TOTAL, 100.0, Unit.KILOWATT_HOUR)
    recorder.on_event(deye)
    recorder.on_event(Measurement(at(3600), "deye", m.ENERGY_TOTAL, 101.5, Unit.KILOWATT_HOUR))
    recorder.on_event(Measurement(at(3601), "deye", m.ENERGY_TOTAL, 140.0, Unit.KILOWATT_HOUR))
    assert recorder.rejected_indexes == 1


@pytest.mark.spec("HIS-03")
def test_nouvelle_reference_apres_rejets(
    recorder: Recorder, store: FakeStore, caplog: pytest.LogCaptureFixture
) -> None:
    recorder.on_event(index(0, 50_000))
    for i in range(REJECTS_BEFORE_RESET - 1):
        recorder.on_event(index(i + 1, 10))  # compteur remplacé
    recorder.on_event(index(100, 12))
    assert recorder.rejected_indexes == REJECTS_BEFORE_RESET
    assert "nouvelle référence" in caplog.text
    recorder.on_event(index(200, 13))  # la nouvelle référence est acceptée
    assert recorder.rejected_indexes == REJECTS_BEFORE_RESET
    recorder.tick(at(300))
    recorder.flush(at(300))
    assert store.readings_written[-1].value == 13


@pytest.mark.spec("HIS-04")
def test_fermeture_ecrit_tout(recorder: Recorder, store: FakeStore) -> None:
    recorder.on_event(power(3590, 100))
    recorder.on_event(index(3590, 1000))
    recorder.close()  # minute en cours et dernier index, écrits malgré tout
    assert [s.avg for s in store.samples_written] == [100]
    assert [r.value for r in store.readings_written] == [1000]


@pytest.mark.spec("HIS-06")
def test_echec_d_ecriture_garde_les_donnees(
    recorder: Recorder, store: FakeStore, caplog: pytest.LogCaptureFixture
) -> None:
    recorder.on_event(power(0, 100))
    recorder.tick(at(60))
    store.fail = True
    with caplog.at_level(logging.ERROR):
        recorder.flush(at(60))
    assert "écriture impossible" in caplog.text
    store.fail = False
    recorder.on_event(power(60, 200))
    recorder.tick(at(120))
    recorder.flush(at(120))
    assert [s.avg for s in store.samples_written] == [100, 200]


@pytest.mark.spec("HIS-06")
def test_donnees_de_plus_de_24h_abandonnees(recorder: Recorder, store: FakeStore) -> None:
    recorder.on_event(power(0, 100))
    recorder.tick(at(60))
    store.fail = True
    recorder.flush(at(60))
    recorder.on_event(power(86_400 + 60, 200))
    recorder.tick(at(86_400 + 120))
    recorder.flush(at(86_400 + 120))  # échoue encore : la minute de la veille est abandonnée
    store.fail = False
    recorder.flush(at(86_400 + 120))
    assert [s.avg for s in store.samples_written] == [200]


@pytest.mark.spec("HIS-05")
def test_purge_une_fois_par_jour(store: FakeStore) -> None:
    recorder = Recorder(store, retention_days=10)
    recorder._purge_if_due(at(0))
    recorder._purge_if_due(at(3600))
    recorder._purge_if_due(at(86_400))
    assert store.purged == [at(0) - timedelta(days=10), at(86_400) - timedelta(days=10)]


@pytest.mark.spec("HIS-04")
async def test_boucle_ecrit_puis_ferme(store: FakeStore, monkeypatch: pytest.MonkeyPatch) -> None:
    times = iter([at(59.9), at(60.4), at(60.4), at(120.4), at(121)])
    recorder = Recorder(store, clock=lambda: next(times))
    recorder.on_event(power(10, 100))
    recorder.on_event(power(61, 200))
    sleeps: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)
        if len(sleeps) > 1:
            await real_sleep(3600)  # attend l'annulation

    monkeypatch.setattr("fluzh.core.recorder.asyncio.sleep", fake_sleep)
    task = asyncio.create_task(recorder.run())
    while len(sleeps) < 2:
        await real_sleep(0.01)
    assert [s.avg for s in store.samples_written] == [100]
    assert store.purged  # purge du jour
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [s.avg for s in store.samples_written] == [100, 200]
    assert sleeps[0] == pytest.approx(0.6)

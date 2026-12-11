import json
from datetime import timedelta
from pathlib import Path

import pytest

from fluzh.adapters.deye.source import DeyeSource
from fluzh.adapters.notify.webpush import VapidKeys, WebPushNotifier
from fluzh.adapters.tic.serial_source import TicSerialSource
from fluzh.adapters.tic.simulator import TicSimulatorSource
from fluzh.adapters.velux.homekit import HomeKitCovers
from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.bootstrap import (
    ENV_DATA_DIR,
    backup_dir,
    build_advisor,
    build_alerts,
    build_cover_driver,
    build_push,
    build_runtime,
    build_settings,
    build_sources,
    pairing_file,
    storage_path,
    vapid_dir,
)
from fluzh.core.alerts import AlertService
from fluzh.core.bus import EventBus
from fluzh.core.config import (
    AppConfig,
    DeyeConfig,
    LinkyConfig,
    LocationConfig,
    NotificationsConfig,
    StorageConfig,
    VeluxConfig,
    WebPushConfig,
)
from fluzh.core.covers import CoverService
from fluzh.core.live import LiveState
from tests.conftest import NOW
from tests.unit.core.test_nowcast import Clock, FakePiaf

DEYE = DeyeConfig(host="192.0.2.10", logger_serial=1234567890, poll_interval_s=120)


def test_aucune_source_par_defaut() -> None:
    assert build_sources(AppConfig()) == []


def test_simulateur_et_deye() -> None:
    sources = build_sources(AppConfig(linky=LinkyConfig(), deye=DEYE))
    assert [type(s) for s in sources] == [TicSimulatorSource, DeyeSource]
    assert [s.name for s in sources] == ["linky", "deye"]


def test_linky_serie() -> None:
    sources = build_sources(AppConfig(linky=LinkyConfig(source="serial")))
    assert isinstance(sources[0], TicSerialSource)


def test_peremption_deye_adaptee_a_l_intervalle() -> None:
    runtime, _ = build_runtime(AppConfig(deye=DEYE, storage=StorageConfig(enabled=False)))
    assert runtime.live.max_age["deye"] == timedelta(seconds=360)
    assert runtime.live.max_age["linky"] == timedelta(minutes=2)


def test_historique_active_par_defaut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_DATA_DIR, str(tmp_path))
    config = AppConfig()
    assert storage_path(config) == tmp_path / "fluzh.sqlite"
    runtime, history = build_runtime(config)
    assert history is not None
    assert [s.name for s in runtime.services] == ["historique", "sauvegarde"]
    assert (tmp_path / "fluzh.sqlite").exists()
    assert backup_dir(config) == tmp_path / "backups"


def test_chemin_explicite(tmp_path: Path) -> None:
    config = AppConfig(storage=StorageConfig(path=tmp_path / "x.sqlite"))
    assert storage_path(config) == tmp_path / "x.sqlite"
    assert backup_dir(config) == tmp_path / "backups"
    other = AppConfig(storage=StorageConfig(backup_dir=tmp_path / "ailleurs"))
    assert backup_dir(other) == tmp_path / "ailleurs"


def test_sauvegarde_desactivable(tmp_path: Path) -> None:
    config = AppConfig(storage=StorageConfig(path=tmp_path / "x.sqlite", backup_enabled=False))
    runtime, _ = build_runtime(config)
    assert [s.name for s in runtime.services] == ["historique"]


def test_historique_desactive() -> None:
    runtime, history = build_runtime(AppConfig(storage=StorageConfig(enabled=False)))
    assert history is None
    assert list(runtime.services) == []


WEBPUSH = WebPushConfig(contact="mailto:admin@example.org")


def push_config(tmp_path: Path, **kwargs: object) -> AppConfig:
    """Configuration avec notifications web et clés créées."""
    config = AppConfig(
        storage=StorageConfig(path=tmp_path / "x.sqlite"),
        notifications=NotificationsConfig(webpush=WEBPUSH, startup=False),
        **kwargs,
    )
    VapidKeys.create(vapid_dir(config))
    return config


def test_alertes_selon_la_configuration(tmp_path: Path) -> None:
    config = push_config(tmp_path, linky=LinkyConfig(), deye=DEYE)
    push = build_push(config)
    assert isinstance(push, WebPushNotifier)
    runtime, _ = build_runtime(config, push)
    assert [s.name for s in runtime.services] == ["historique", "sauvegarde", "alertes"]
    service = runtime.services[-1]
    assert isinstance(service, AlertService)
    keys = [r.key for r in service._engine.rules]
    assert keys == ["surplus", "linky_muet", "onduleur_muet", "sauvegarde"]
    assert service._startup is None


class _NullNotifier:
    def send(self, notification: object) -> None:
        pass


@pytest.mark.spec("ALR-08")
def test_notification_de_demarrage() -> None:
    config = AppConfig(
        storage=StorageConfig(enabled=False),
        notifications=NotificationsConfig(webpush=WEBPUSH),
    )
    service = build_alerts(config, LiveState(), _NullNotifier())
    assert service._startup is not None
    assert service._startup.title.startswith("Fluzh ")
    assert service._engine.rules == []


@pytest.mark.spec("WPN-11")
def test_sans_notifications_pas_d_alertes(tmp_path: Path) -> None:
    storage = StorageConfig(path=tmp_path / "x.sqlite")
    assert build_push(AppConfig(storage=storage)) is None
    runtime, _ = build_runtime(AppConfig(storage=storage))
    assert "alertes" not in [s.name for s in runtime.services]


@pytest.mark.spec("WPN-06")
def test_sans_cles_ou_sans_historique_pas_de_notifications(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config = AppConfig(
        storage=StorageConfig(path=tmp_path / "x.sqlite"),
        notifications=NotificationsConfig(webpush=WEBPUSH),
    )
    assert build_push(config) is None
    assert "fluzh push-keys" in caplog.text
    assert not (tmp_path / "vapid").exists()  # jamais recréées toutes seules
    no_storage = AppConfig(
        storage=StorageConfig(enabled=False), notifications=NotificationsConfig(webpush=WEBPUSH)
    )
    assert build_push(no_storage) is None


# --- Volets (spec 007) ---------------------------------------------------------


@pytest.mark.spec("VLX-09")
def test_sans_section_velux_pas_de_volets(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    assert build_cover_driver(AppConfig()) is None
    assert "pas de section velux" in caplog.text
    runtime, _ = build_runtime(AppConfig(storage=StorageConfig(enabled=False)))
    assert runtime.covers is None


@pytest.mark.spec("VLX-07")
def test_volets_simules() -> None:
    config = AppConfig(velux=VeluxConfig(mode="simulator", volets={"SIM-1": "Bureau"}))
    driver = build_cover_driver(config)
    assert isinstance(driver, SimulatedCovers)
    runtime, _ = build_runtime(
        config.model_copy(update={"storage": StorageConfig(enabled=False)}), covers=driver
    )
    assert runtime.covers is not None
    assert runtime.covers in runtime.services
    assert runtime.covers.covers()[0].name == "Bureau"


@pytest.mark.spec("VLX-08")
@pytest.mark.spec("VLX-09")
def test_appairage_homekit(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    config = AppConfig(storage=StorageConfig(path=tmp_path / "fluzh.sqlite"), velux=VeluxConfig())
    f = pairing_file(config)
    assert f == tmp_path / "velux" / "pairing.json"
    assert build_cover_driver(config) is None
    assert "fluzh velux-pair" in caplog.text
    f.parent.mkdir()
    f.write_text("pas du json")
    assert build_cover_driver(config) is None
    assert "illisible" in caplog.text
    f.write_text(json.dumps({"velux": {"iOSDeviceLTSK": "k", "AccessoryPairingID": "h"}}))
    assert isinstance(build_cover_driver(config), HomeKitCovers)
    explicit = AppConfig(velux=VeluxConfig(pairing_file=tmp_path / "autre.json"))
    assert pairing_file(explicit) == tmp_path / "autre.json"


# --- Réglages (spec 008) ---------------------------------------------------------


@pytest.mark.spec("REG-06")
def test_alertes_suivent_les_reglages_a_chaud(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from fluzh.core.alerts import SurplusRule

    config = AppConfig(storage=StorageConfig(path=tmp_path / "f.sqlite"), linky=LinkyConfig())
    settings = build_settings(config)
    service = build_alerts(config, LiveState(), _NullNotifier(), settings)
    rule = next(r for r in service._engine.rules if isinstance(r, SurplusRule))
    assert rule.min_w_source is not None
    assert rule.min_w_source() == 100
    settings.update(
        {
            "alertes.surplus_min": 300,
            "alertes.calme_debut": "12:00",
            "alertes.calme_fin": "13:00",
            "alertes.demarrage": False,
        },
        "a",
    )
    assert rule.min_w_source() == 300
    assert service._startup_enabled() is False
    quiet = service._quiet() if callable(service._quiet) else None
    assert quiet is not None
    assert datetime(2026, 12, 10, 11, 30, tzinfo=UTC).astimezone(config.tz).time() in quiet


@pytest.mark.spec("REG-02")
def test_reglages_en_memoire_sans_stockage(caplog: pytest.LogCaptureFixture) -> None:
    settings = build_settings(AppConfig(storage=StorageConfig(enabled=False)))
    settings.update({"climat.chaleur_seuil": 30}, "a")
    assert settings.get("climat.chaleur_seuil") == 30.0
    assert "non conservés" in caplog.text


@pytest.mark.spec("REG-07")
def test_noms_des_volets_selon_les_reglages() -> None:
    config = AppConfig(
        storage=StorageConfig(enabled=False),
        velux=VeluxConfig(mode="simulator", volets={"SIM-1": "Bureau"}),
    )
    settings = build_settings(config)
    runtime, _ = build_runtime(config, covers=build_cover_driver(config), settings=settings)
    assert runtime.covers is not None
    assert runtime.covers.covers()[0].name == "Bureau"
    settings.update_cover("SIM-1", {"name": "Chambre d'amis"}, "a", "Bureau")
    assert runtime.covers.covers()[0].name == "Chambre d'amis"
    assert runtime.covers.default_name("SIM-1") == "Bureau"


@pytest.mark.spec("CSL-14")
def test_mode_conseil_selon_les_coordonnees(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    velux = VeluxConfig(mode="simulator", volets={"SIM-1": "Bureau"})
    config = AppConfig(storage=StorageConfig(enabled=False), velux=velux)
    settings = build_settings(config)
    runtime, _ = build_runtime(config, covers=build_cover_driver(config), settings=settings)
    assert runtime.advisor is None
    assert "Mode conseil des volets désactivé" in caplog.text
    assert runtime.covers is not None  # le pilotage manuel continue

    located = AppConfig(
        storage=StorageConfig(path=tmp_path / "fluzh.sqlite"),
        velux=velux,
        location=LocationConfig(latitude=48.85, longitude=2.35),
    )
    settings = build_settings(located)
    runtime, _ = build_runtime(located, covers=build_cover_driver(located), settings=settings)
    assert runtime.advisor is not None
    assert runtime.advisor._production is None  # pas d'onduleur : la prévision seule
    with_deye = located.model_copy(update={"deye": DEYE})
    runtime_deye, _ = build_runtime(
        with_deye, covers=build_cover_driver(with_deye), settings=build_settings(with_deye)
    )
    assert runtime_deye.advisor is not None
    assert runtime_deye.advisor._production == "deye"
    names = [s.name for s in runtime.services]
    assert {"meteo", "calendrier", "conseil"} <= set(names)
    # Sans stockage : journal en mémoire, avec un message.
    memory = located.model_copy(update={"storage": StorageConfig(enabled=False)})
    runtime, _ = build_runtime(memory, covers=build_cover_driver(memory), settings=settings)
    assert runtime.advisor is not None
    assert "Journal des volets non conservé" in caplog.text


@pytest.mark.spec("CSL-04")
def test_alerte_meteo_avec_le_mode_conseil(tmp_path: Path) -> None:
    config = push_config(
        tmp_path,
        velux=VeluxConfig(mode="simulator"),
        location=LocationConfig(latitude=48.85, longitude=2.35),
    )
    settings = build_settings(config)
    runtime, _ = build_runtime(
        config, build_push(config), covers=build_cover_driver(config), settings=settings
    )
    alerts = next(s for s in runtime.services if isinstance(s, AlertService))
    assert [r.key for r in alerts._engine.rules] == ["sauvegarde", "meteo"]


@pytest.mark.spec("PRD-09")
def test_previsions_selon_les_coordonnees(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    config = AppConfig(storage=StorageConfig(path=tmp_path / "fluzh.sqlite"))
    runtime, _ = build_runtime(config, settings=build_settings(config))
    assert runtime.forecast is None
    assert "Prévisions de production désactivées" in caplog.text
    located = config.model_copy(update={"location": LocationConfig(latitude=48.85, longitude=2.35)})
    runtime, history = build_runtime(located, settings=build_settings(located))
    assert runtime.forecast is not None
    assert runtime.forecast._history is history
    assert "previsions" in [s.name for s in runtime.services]


@pytest.mark.spec("PLU-01")
def test_pluie_dans_l_heure_selon_la_cle(tmp_path: Path) -> None:

    config = AppConfig(
        storage=StorageConfig(path=tmp_path / "fluzh.sqlite"),
        velux=VeluxConfig(mode="simulator"),
        location=LocationConfig(latitude=48.85, longitude=2.35),
    )
    settings = build_settings(config)
    covers = CoverService(build_cover_driver(config), EventBus())  # type: ignore[arg-type]
    advisor = build_advisor(config, covers, settings)
    assert advisor is not None
    assert advisor.rain is None
    piaf = FakePiaf(Clock(NOW))
    advisor = build_advisor(config, covers, settings, rain=piaf)
    assert advisor is not None
    assert advisor.rain is not None

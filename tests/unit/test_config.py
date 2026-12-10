from datetime import time
from pathlib import Path

import pytest

from fluzh.core.config import AppConfig, ConfigError, load_config


@pytest.mark.spec("SOC-02")
def test_sans_fichier_renvoie_les_valeurs_par_defaut() -> None:
    assert load_config(None) == AppConfig()


@pytest.mark.spec("SOC-02")
def test_fichier_vide_renvoie_les_valeurs_par_defaut(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("", encoding="utf-8")
    assert load_config(f) == AppConfig()


@pytest.mark.spec("SOC-02")
def test_fichier_valide(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("log_level: DEBUG\nweb:\n  host: 0.0.0.0\n  port: 8080\n", encoding="utf-8")
    cfg = load_config(f)
    assert cfg.log_level == "DEBUG"
    assert cfg.web.host == "0.0.0.0"
    assert cfg.web.port == 8080


@pytest.mark.spec("SOC-02")
@pytest.mark.parametrize(
    ("contenu", "message"),
    [
        ("web:\n  prot: 80\n", "invalide"),  # faute de frappe -> clé inconnue
        ("web:\n  port: 0\n", "invalide"),
        ("log_level: BAVARD\n", "invalide"),
        ("- une\n- liste\n", "dictionnaire"),
        ("web: [\n", "YAML invalide"),
        ("timezone: Europe/Quimper\n", "invalide"),
        ("storage:\n  sample_retention_days: 0\n", "invalide"),
        ("notifications:\n  ntfy:\n    topic: fluzh-abc\n", "invalide"),  # ntfy retiré (WPN-10)
    ],
)
def test_fichier_incorrect(tmp_path: Path, contenu: str, message: str) -> None:
    f = tmp_path / "c.yaml"
    f.write_text(contenu, encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_config(f)


@pytest.mark.spec("SOC-02")
def test_fichier_introuvable(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="introuvable"):
        load_config(tmp_path / "absent.yaml")


@pytest.mark.spec("DEY-03")
def test_intervalle_deye_minimum_30_s(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("deye:\n  host: x\n  logger_serial: 1\n  poll_interval_s: 10\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="poll_interval_s"):
        load_config(f)


def test_sources_configurees(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text(
        "linky:\n  source: serial\n  serial_port: COM3\n"
        "deye:\n  host: 192.0.2.1\n  logger_serial: 1234567890\n",
        encoding="utf-8",
    )
    cfg = load_config(f)
    assert cfg.linky is not None
    assert cfg.linky.serial_port == "COM3"
    assert cfg.deye is not None
    assert cfg.deye.poll_interval_s == 60


def test_la_configuration_d_exemple_est_valide() -> None:
    example = Path(__file__).parents[2] / "deploy" / "fluzh.example.yaml"
    cfg = load_config(example)
    assert cfg.linky is not None
    assert cfg.deye is not None


def test_historique_et_fuseau(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text(
        "timezone: Europe/London\nstorage:\n  path: /tmp/h.sqlite\n  sample_retention_days: 30\n",
        encoding="utf-8",
    )
    cfg = load_config(f)
    assert cfg.tz.key == "Europe/London"
    assert cfg.storage.path == Path("/tmp/h.sqlite")
    assert cfg.storage.sample_retention_days == 30
    assert AppConfig().tz.key == "Europe/Paris"


@pytest.mark.spec("ALR-03")
def test_heures_calmes_avec_ou_sans_guillemets(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    # 21:30 sans guillemets : le YAML lit 21 * 60 + 30 = 1290
    f.write_text('notifications:\n  quiet_start: 21:30\n  quiet_end: "06:45"\n', encoding="utf-8")
    cfg = load_config(f).notifications
    assert (cfg.quiet_start, cfg.quiet_end) == (time(21, 30), time(6, 45))
    assert cfg.webpush is None


@pytest.mark.spec("VLX-03")
def test_section_velux(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("velux:\n  volets:\n    'S-2': Bureau\n    'S-1': Chambre\n", encoding="utf-8")
    vc = load_config(f).velux
    assert vc is not None
    assert vc.mode == "homekit"
    assert vc.pairing_file is None
    assert list(vc.volets.items()) == [("S-2", "Bureau"), ("S-1", "Chambre")]  # ordre gardé
    f.write_text("velux:\n  mode: cloud\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(f)


@pytest.mark.spec("CSL-14")
def test_coordonnees_de_la_maison(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("location:\n  latitude: 48.85\n  longitude: 2.35\n", encoding="utf-8")
    loc = load_config(f).location
    assert loc is not None
    assert (loc.latitude, loc.longitude) == (48.85, 2.35)
    assert load_config(None).location is None
    f.write_text("location:\n  latitude: 98\n  longitude: 2\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="latitude"):
        load_config(f)

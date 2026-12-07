from pathlib import Path

import pytest

from energiezh.core.config import AppConfig, ConfigError, load_config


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
